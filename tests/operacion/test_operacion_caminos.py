"""Caminos de `operacion/` que no cubre test_operacion_config. Todo en carpetas temporales, sin red."""

import subprocess
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from asistente.operacion import cli
from asistente.operacion.aplicar import ErrorServicio, ErrorSonda
from asistente.operacion.archivo_env import ArchivoEnv, escribir_atomico
from asistente.operacion.cli import EntornoReal, _servicio, main


def _real(espera=60.0) -> EntornoReal:
    return EntornoReal(Path("."), "meta", "meta", "http://127.0.0.1:8000/", espera)


def _correr(env: Path, *argv, entrada="", clave="", obtener=None):
    salida: list[str] = []
    codigo = main(
        ["--env", str(env), *argv], salida=salida.append, pedir_clave=lambda _: clave,
        leer_entrada=lambda: entrada,
        obtener=obtener or (lambda url, timeout: httpx.Response(200, json={"status": "ok"})),
    )
    return codigo, "\n".join(salida)


# --- archivo_env -------------------------------------------------------------------------------


def test_valor_cuando_viene_entre_comillas_las_quita(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_text("GEMINI_MODEL=\"gemini-3.5-flash\"\nGEMINI_FALLBACK_MODEL='otro'\n")
    valores = ArchivoEnv.leer(ruta).valores()
    assert (valores["GEMINI_MODEL"], valores["GEMINI_FALLBACK_MODEL"]) == ("gemini-3.5-flash", "otro")


def test_escribir_atomico_cuando_falla_el_reemplazo_borra_el_temporal_y_propaga(tmp_path, monkeypatch):
    def falla(origen, destino):
        raise OSError("disco lleno")

    monkeypatch.setattr("asistente.operacion.archivo_env.os.replace", falla)
    with pytest.raises(OSError, match="disco lleno"):
        escribir_atomico(tmp_path / ".env", "x")
    assert list(tmp_path.iterdir()) == []


# --- EntornoReal -------------------------------------------------------------------------------


class _GeminiFalso:
    resultado: Exception | None = None
    cerrado = False

    def __init__(self, clave, modelo, nivel):
        self.modelo = modelo

    async def generate(self, *a, **k):
        if self.resultado:
            raise self.resultado

    async def close(self):
        type(self).cerrado = True


def test_sonda_gemini_cuando_responde_cierra_el_cliente(monkeypatch):
    monkeypatch.setattr("asistente.infrastructure.gemini.client.GeminiClient", _GeminiFalso)
    _GeminiFalso.resultado, _GeminiFalso.cerrado = None, False
    _real().sonda_gemini("clave", "m", "low")
    assert _GeminiFalso.cerrado


class _ConCodigo(Exception):
    code = 403


@pytest.mark.parametrize(
    ("error", "esperado"),
    [(_ConCodigo("clave-secreta"), "m: HTTP 403"), (ValueError("clave-secreta"), "m: ValueError")],
)
def test_sonda_gemini_cuando_falla_informa_solo_codigo_o_tipo(monkeypatch, error, esperado):
    monkeypatch.setattr("asistente.infrastructure.gemini.client.GeminiClient", _GeminiFalso)
    _GeminiFalso.resultado = error
    with pytest.raises(ErrorSonda) as info:
        _real().sonda_gemini("clave", "m", "low")
    assert str(info.value) == esperado


def _subprocess(monkeypatch, *, resultado=None, error=None):
    def run(orden, **kw):
        if error:
            raise error
        return resultado

    monkeypatch.setattr(cli.subprocess, "run", run)


def test_recrear_cuando_docker_sale_bien_no_lanza(monkeypatch):
    _subprocess(monkeypatch, resultado=subprocess.CompletedProcess([], 0))
    _real().recrear()


@pytest.mark.parametrize(
    ("error", "resultado", "mensaje"),
    [
        (FileNotFoundError(), None, "no se encontró el comando docker"),
        (subprocess.TimeoutExpired("docker", 1), None, "tardó demasiado"),
        (None, subprocess.CompletedProcess([], 2), "código 2"),
    ],
)
def test_recrear_cuando_docker_falla_lanza_error_de_servicio(monkeypatch, error, resultado, mensaje):
    _subprocess(monkeypatch, resultado=resultado, error=error)
    with pytest.raises(ErrorServicio, match=mensaje):
        _real().recrear()


def _reloj(monkeypatch):
    t = [0.0]
    monkeypatch.setattr(cli.time, "monotonic", lambda: t[0])
    monkeypatch.setattr(cli.time, "sleep", lambda s: t.__setitem__(0, t[0] + s))


def test_esta_sano_cuando_el_servicio_responde_ok_es_verdadero(monkeypatch):
    _reloj(monkeypatch)
    monkeypatch.setattr(cli.httpx, "get", lambda url, timeout: httpx.Response(200, json={"status": "ok"}))
    assert _real().esta_sano() is True


def test_esta_sano_cuando_falla_la_red_o_el_cuerpo_no_es_json_reintenta_hasta_agotar_la_espera(monkeypatch):
    _reloj(monkeypatch)
    respuestas = iter([httpx.ConnectError("x"), httpx.Response(200, content=b"no json"), httpx.Response(503)])

    def get(url, timeout):
        r = next(respuestas, httpx.Response(503))
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(cli.httpx, "get", get)
    assert _real(espera=6).esta_sano() is False


def test_ahora_y_usuario_devuelven_fecha_y_nombre_del_sistema():
    assert isinstance(_real().ahora(), datetime)
    assert _real().usuario()


# --- _servicio y status ------------------------------------------------------------------------


def test_servicio_cuando_ready_lista_dice_lista():
    obtener = lambda url, timeout: httpx.Response(200, json={})  # noqa: E731
    assert _servicio("http://x/", obtener) == ["  /health: ok", "  /ready: lista"]


def test_servicio_cuando_health_no_es_200_muestra_el_codigo():
    obtener = lambda url, timeout: httpx.Response(500, json={})  # noqa: E731
    assert _servicio("http://x", obtener)[0] == "  /health: 500"


def test_servicio_cuando_ready_no_responde_devuelve_solo_health():
    def obtener(url, timeout):
        if url.endswith("/ready"):
            raise httpx.ConnectError("x")
        return httpx.Response(200)

    assert _servicio("http://x", obtener) == ["  /health: ok"]


def test_servicio_cuando_ready_falla_sin_json_muestra_solo_el_codigo():
    def obtener(url, timeout):
        return httpx.Response(200) if url.endswith("/health") else httpx.Response(503, content=b"no json")

    assert _servicio("http://x", obtener)[-1] == "  /ready: 503"


def test_servicio_cuando_ready_falla_por_otro_motivo_no_dice_esperado():
    def obtener(url, timeout):
        return httpx.Response(200) if url.endswith("/health") else httpx.Response(503, json={"detail": "base caída"})

    assert _servicio("http://x", obtener)[-1] == "  /ready: 503 base caída"


def test_status_cuando_el_archivo_tiene_valores_invalidos_los_nombra(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_text("RATE_LIMIT_ENABLED=quizás\n", encoding="utf-8")
    texto = _correr(ruta, "status")[1]
    assert "valores inválidos en: RATE_LIMIT_ENABLED" in texto


def test_status_con_token_base_y_pendientes_los_resume_sin_secretos(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_text(
        "GEMINI_API_KEY=clave-larga-12345678\nFLACSO_INQUIRIES_TOKEN=" + "t" * 32 + "\n"
        "DATABASE_URL=sqlite+aiosqlite:///x.db\n"
    )
    _correr(ruta, "set", "--modelo", "gemini-3.5-flash")
    texto = _correr(ruta, "status")[1]
    assert "registro real activo" in texto
    assert "configurada (sqlite+aiosqlite)" in texto
    assert "Cambios pendientes: 1 (huella " in texto
    assert "t" * 32 not in texto


def test_status_cuando_el_pendiente_esta_corrupto_lo_avisa(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_text("GEMINI_API_KEY=clave-larga-12345678\n")
    from asistente.operacion.pendiente import Pendiente

    Pendiente(ruta).ruta.write_text("META_SEND_ENABLED=true\n")
    assert "Cambios pendientes inválidos" in _correr(ruta, "status")[1]


class _Salida:
    def __init__(self, falla):
        self.falla, self.llamadas = falla, 0

    def reconfigure(self, **kw):
        self.llamadas += 1
        if self.falla:
            raise ValueError("no se puede")


def test_main_cuando_reconfigurar_la_salida_falla_sigue_igual(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, "stdout", _Salida(falla=True))
    assert _correr(tmp_path / ".env", "show")[0] == 0


def test_main_cuando_la_salida_no_se_puede_reconfigurar_sigue_igual(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, "stdout", object())
    assert _correr(tmp_path / ".env", "show")[0] == 0


# --- set ---------------------------------------------------------------------------------------


def test_set_con_clave_y_con_clave_stdin_a_la_vez_se_rechaza(tmp_path):
    codigo, texto = _correr(tmp_path / ".env", "set", "--clave", "--clave-stdin")
    assert (codigo, texto) == (1, "Error: Usá --clave o --clave-stdin, no las dos.")


def test_set_con_respaldo_y_sin_respaldo_a_la_vez_se_rechaza(tmp_path):
    codigo, texto = _correr(tmp_path / ".env", "set", "--respaldo", "x", "--sin-respaldo")
    assert (codigo, texto) == (1, "Error: Usá --respaldo o --sin-respaldo, no los dos.")


def test_set_con_respaldo_y_razonamiento_prepara_ambos(tmp_path):
    ruta = tmp_path / ".env"
    ruta.write_text("GEMINI_API_KEY=clave-larga-12345678\n")
    codigo, _ = _correr(ruta, "set", "--respaldo", "gemini-3.5-flash", "--razonamiento", "low")
    assert codigo == 0
    texto = _correr(ruta, "show")[1]
    assert "GEMINI_FALLBACK_MODEL" in texto and "GEMINI_THINKING_LEVEL" in texto


class _Salida:
    def __init__(self, falla):
        self.falla, self.llamadas = falla, 0

    def reconfigure(self, **kw):
        self.llamadas += 1
        if self.falla:
            raise ValueError("no se puede")


def test_main_cuando_reconfigurar_la_salida_falla_sigue_igual(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, "stdout", _Salida(falla=True))
    assert _correr(tmp_path / ".env", "show")[0] == 0


def test_main_cuando_la_salida_no_se_puede_reconfigurar_sigue_igual(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.sys, "stdout", object())
    assert _correr(tmp_path / ".env", "show")[0] == 0
