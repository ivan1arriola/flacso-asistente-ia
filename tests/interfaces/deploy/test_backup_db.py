"""Verifica que solo se publiquen respaldos completos y que se puedan restaurar."""

import gzip
import os
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"


@pytest.fixture
def respaldo(tmp_path):
    sh = shutil.which("sh")
    if sh is None:
        pytest.skip("Se necesita sh para ejecutar backup-db.sh")
    (tmp_path / "deploy").mkdir()
    for archivo in ("backup-db.sh", "compose.production.yml"):
        shutil.copyfile(DEPLOY / archivo, tmp_path / "deploy" / archivo)

    def ejecutar(*argumentos, env=None):
        return subprocess.run(
            [sh, *argumentos], cwd=tmp_path, env=env, capture_output=True, timeout=60,
        )

    return ejecutar


def _preparar_respaldo_previo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Crea un respaldo previo antiguo y configura el entorno de destino."""
    destino = tmp_path / "backups" / "db"
    destino.mkdir(parents=True)
    anterior = destino / "asistente-20000101T000000Z.sql.gz"
    anterior.write_bytes(gzip.compress(b"respaldo anterior"))
    os.utime(anterior, (946684800, 946684800))
    monkeypatch.setenv("BACKUP_DIR", "backups/db")
    monkeypatch.setenv("BACKUP_DIAS", "14")
    return destino, anterior


@pytest.mark.parametrize(
    "comando", ['echo "SQL incompleto"; return 1', "return 0"], ids=["parcial", "vacio"],
)
def test_backup_fallido_no_publica_ni_rota_respaldos(respaldo, tmp_path, monkeypatch, comando):
    destino, anterior = _preparar_respaldo_previo(tmp_path, monkeypatch)

    resultado = respaldo("-c", f"docker() {{ {comando}; }}; . deploy/backup-db.sh")

    assert resultado.returncode != 0
    assert list(destino.iterdir()) == [anterior]
    assert gzip.decompress(anterior.read_bytes()) == b"respaldo anterior"


@pytest.mark.parametrize(
    "dobles",
    [
        'docker() { echo "SELECT 1;"; }; gzip() { echo "parcial"; return 1; }',
        'docker() { echo "SELECT 1;"; }; gzip() { if [ "$1" = "-t" ]; then return 1; fi; command gzip "$@"; }',
        'docker() { echo "SELECT 1;"; }; mv() { return 1; }',
    ],
    ids=["compresion", "integridad", "publicacion"],
)
def test_backup_fallido_por_etapa_no_publica_ni_rota_respaldos(
    respaldo, tmp_path, monkeypatch, dobles,
):
    """Verifica que un fallo al comprimir, verificar o publicar no corrompa ni rote respaldos."""
    destino, anterior = _preparar_respaldo_previo(tmp_path, monkeypatch)

    resultado = respaldo("-c", f"{dobles}; . deploy/backup-db.sh")

    assert resultado.returncode != 0
    assert list(destino.iterdir()) == [anterior]
    assert gzip.decompress(anterior.read_bytes()) == b"respaldo anterior"


@pytest.mark.skipif(os.getenv("BACKUP_TEST_POSTGRES") != "1", reason="Requiere Docker y PostgreSQL 17")
def test_backup_se_restaura_en_postgresql_17(respaldo, tmp_path):
    proyecto = f"asistente-restore-{uuid4().hex}"
    entorno = dict(
        os.environ,
        COMPOSE_PROJECT_NAME=proyecto,
        POSTGRES_PASSWORD="solo-prueba-local",
        RELEASE_ID="prueba",
        BACKUP_DIR="backups/db",
        BACKUP_DIAS="14",
    )
    (tmp_path / ".env").write_text(
        "POSTGRES_PASSWORD=solo-prueba-local\nRELEASE_ID=prueba\n", encoding="utf-8",
    )
    compose = [
        "docker", "compose", "--env-file", ".env", "-f", "deploy/compose.production.yml",
    ]

    def docker(*argumentos, datos=None):
        resultado = subprocess.run(
            [*compose, *argumentos], cwd=tmp_path, env=entorno, input=datos,
            capture_output=True, timeout=180,
        )
        assert resultado.returncode == 0, resultado.stderr.decode(errors="replace")
        return resultado.stdout

    def psql(base, *argumentos, datos=None):
        return docker(
            "exec", "-T", "db", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
            "-U", "asistente", "-d", base, *argumentos, datos=datos,
        ).strip()

    try:
        docker("up", "-d", "--wait", "--wait-timeout", "90", "db")
        version = int(psql("asistente", "-c", "SHOW server_version_num"))
        assert version // 10000 == 17
        psql("asistente", "-c", "CREATE TABLE programas (nombre text PRIMARY KEY)")
        psql("asistente", "-c", "INSERT INTO programas VALUES ('Curso de prueba')")
        psql("asistente", "-c", "CREATE DATABASE respaldo_prueba")

        resultado = respaldo("deploy/backup-db.sh", env=entorno)

        assert resultado.returncode == 0, resultado.stderr.decode(errors="replace")
        (archivo,) = (tmp_path / "backups" / "db").glob("asistente-*.sql.gz")
        psql("respaldo_prueba", datos=gzip.decompress(archivo.read_bytes()))
        assert psql("respaldo_prueba", "-c", "SELECT nombre FROM programas") == b"Curso de prueba"
    finally:
        docker("down", "--volumes")
