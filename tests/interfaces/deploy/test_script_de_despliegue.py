"""Pruebas del script de despliegue en una instalación temporal, sin red ni Docker."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
ENV_ANTERIOR = "RELEASE_ID=anterior\nGEMINI_API_KEY=clave-de-prueba\n"


def test_compose_cuando_se_arma_solo_confia_en_los_rangos_de_proxy_previstos():
    compose = (DEPLOY / "compose.production.yml").read_text(encoding="utf-8")
    linea = next(linea for linea in compose.splitlines() if '"--forwarded-allow-ips"' in linea)
    comando = json.loads(linea.partition(": ")[2])
    assert comando[comando.index("--forwarded-allow-ips") + 1] == "172.16.0.0/12,192.168.0.0/16,127.0.0.1"


@pytest.fixture
def instalacion(tmp_path, monkeypatch):
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Se necesita Bash para ejecutar deploy.sh")
    (tmp_path / "releases" / "nueva").mkdir(parents=True)
    (tmp_path / ".env").write_text(ENV_ANTERIOR, newline="\n")
    (tmp_path / "current").write_text("anterior", newline="\n")
    # current se representa con un archivo para poder probar también en Windows sin privilegios de symlink.
    dobles = r"""
readlink() { cat "$1"; }
ln() { printf '%s' "$2" > "$3"; }
flock() { return 0; }
sleep() { return 0; }
curl() {
    case "${!#}" in
        */ready) printf '{"detail":"Integración desactivada."}\n503' ;;
    esac
}
docker() {
    if [ "$1" = inspect ]; then
        [ -f ready-rechazado ] || echo healthy
        return 0
    fi
    if [ -f .env.lock ]; then echo ocupado; else echo libre; fi >> actividad
    case "$6" in
        up) [ -z "${RELEASE_ID+x}" ] || { echo "RELEASE_ID=$RELEASE_ID" >&2; return 1; } ;;
        exec) "$DEPLOY_PYTHON" -c "${!#}" || { : > ready-rechazado; return 1; } ;;
        *) return 1 ;;
    esac
}
"""
    monkeypatch.setenv("DEPLOY_PYTHON", Path(sys.executable).as_posix())
    monkeypatch.delenv("META_INSTAGRAM_ENABLED", raising=False)
    monkeypatch.delenv("META_MESSENGER_ENABLED", raising=False)
    script = (DEPLOY / "deploy.sh").read_text(encoding="utf-8")
    entrada = "cd /srv/apps/flacso-asistente-ia"
    assert entrada in script
    script = script.replace(entrada, dobles, 1)
    (tmp_path / "deploy.sh").write_text(script, encoding="utf-8", newline="\n")

    def ejecutar(release="nueva"):
        return subprocess.run([bash, "deploy.sh", release], cwd=tmp_path, capture_output=True, timeout=30)

    return ejecutar


def test_deploy_cuando_asistente_config_tiene_el_candado_lo_rechaza(instalacion, tmp_path):
    candado = tmp_path / ".env.lock"
    descriptor = os.open(candado, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    assert instalacion().returncode != 0
    assert candado.exists()
    assert (tmp_path / ".env").read_text() == ENV_ANTERIOR
    assert (tmp_path / "current").read_text() == "anterior"
    assert not (tmp_path / "actividad").exists()
    assert not list(tmp_path.glob(".env.bak-*"))


@pytest.mark.parametrize("release", ["faltante", ".", ".."])
def test_deploy_cuando_la_release_es_invalida_la_rechaza_sin_tocar_la_instalacion(instalacion, tmp_path, release):
    assert instalacion(release).returncode != 0
    assert (tmp_path / ".env").read_text() == ENV_ANTERIOR
    assert (tmp_path / "current").read_text() == "anterior"
    assert not (tmp_path / "actividad").exists()
    assert not (tmp_path / ".env.lock").exists()
    assert not list(tmp_path.glob(".env.bak-*"))


@pytest.mark.parametrize("banderas", [None, "false"], ids=["omitidas", "desactivadas"])
def test_deploy_cuando_esta_sano_con_meta_desactivado_borra_el_respaldo(instalacion, tmp_path, monkeypatch, banderas):
    if banderas:
        monkeypatch.setenv("META_INSTAGRAM_ENABLED", banderas)
        monkeypatch.setenv("META_MESSENGER_ENABLED", banderas)
    resultado = instalacion()
    assert resultado.returncode == 0, resultado.stderr.decode(errors="replace")
    assert (tmp_path / ".env").read_text() == ENV_ANTERIOR.replace("anterior", "nueva")
    assert (tmp_path / "current").read_text().endswith("/releases/nueva")
    assert (tmp_path / "actividad").read_text() == "ocupado\nocupado\n"
    assert not list(tmp_path.glob(".env.bak-*"))
    assert not (tmp_path / ".env.lock").exists()


def test_deploy_cuando_meta_esta_activo_mantiene_el_candado_hasta_terminar_el_rollback(instalacion, tmp_path, monkeypatch):
    monkeypatch.setenv("META_MESSENGER_ENABLED", "true")
    assert instalacion().returncode != 0
    assert (tmp_path / ".env").read_text() == ENV_ANTERIOR
    assert (tmp_path / "current").read_text() == "anterior"
    assert (tmp_path / "actividad").read_text() == "ocupado\nocupado\nocupado\n"
    assert not (tmp_path / ".env.lock").exists()


def test_deploy_cuando_el_entorno_exporta_release_id_lo_descarta(instalacion, tmp_path, monkeypatch):
    monkeypatch.setenv("RELEASE_ID", "nueva")
    monkeypatch.setenv("META_MESSENGER_ENABLED", "true")
    resultado = instalacion()
    assert resultado.returncode != 0
    assert b"RELEASE_ID=" not in resultado.stderr
    assert (tmp_path / ".env").read_text() == ENV_ANTERIOR
    assert (tmp_path / "current").read_text() == "anterior"
    assert (tmp_path / "actividad").read_text() == "ocupado\nocupado\nocupado\n"
