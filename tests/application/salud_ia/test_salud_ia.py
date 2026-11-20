"""Detección y aviso de que Gemini dejó de responder (facturación, cuota, clave). Sin red."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors

from asistente.application.llm import LLMReply, Message, ProveedorNoDisponible
from asistente.application.salud_ia import (
    CLAVE,
    CUOTA,
    DESCONOCIDO,
    FACTURACION,
    MODELO,
    NO_DISPONIBLE,
    LLMVigilado,
    SaludIA,
    clasificar,
)
from asistente.config import Settings
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.http import create_app
from asistente.meta_container import MetaRuntime

# El error real que dejó al bot sin responder desde el 08/11/2026.
_ERROR_FACTURACION = errors.ClientError(
    403,
    {"error": {"code": 403, "status": "PERMISSION_DENIED",
               "message": "Your billing account has an outstanding balance. Make a payment at "
                          "https://aistudio.google.com/billing to restore service."}},
)


@pytest.mark.parametrize(
    ("error", "tipo"),
    [
        (_ERROR_FACTURACION, FACTURACION),
        (errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota"}}), CUOTA),
        (errors.ClientError(400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}}), CLAVE),
        (errors.ClientError(403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "denied"}}), CLAVE),
        (errors.ClientError(404, {"error": {"code": 404, "message": "models/x is not found"}}), MODELO),
        (errors.ServerError(503, {"error": {"code": 503, "message": "overloaded"}}), NO_DISPONIBLE),
        (ProveedorNoDisponible("Gemini 429"), CUOTA),  # así traduce GeminiClient los 429 tras los reintentos
        (ProveedorNoDisponible("ReadTimeout"), NO_DISPONIBLE),
        (ValueError("algo raro"), DESCONOCIDO),
    ],
)
def test_clasifica_el_error_del_proveedor(error, tipo):
    assert clasificar(error) == tipo


def test_clasifica_mirando_la_causa_encadenada():
    try:
        try:
            raise _ERROR_FACTURACION
        except errors.ClientError as causa:
            raise RuntimeError("envuelto") from causa
    except RuntimeError as envuelto:
        assert clasificar(envuelto) == FACTURACION


class _Reloj:
    def __init__(self):
        self.ahora = datetime(2026, 11, 8, 11, 0, tzinfo=UTC)

    def __call__(self):
        return self.ahora

    def avanzar(self, **kw):
        self.ahora += timedelta(**kw)


def _salud(reloj=None, **kw):
    avisos: list[str] = []

    async def avisar(texto):
        avisos.append(texto)

    return SaludIA(avisar=avisar, reloj=reloj or _Reloj(), **kw), avisos


async def _soltar():
    """Deja correr las tareas de aviso, que se lanzan aparte de la respuesta a la persona."""
    for _ in range(3):
        await asyncio.sleep(0)


async def test_sin_llamadas_el_estado_es_desconocido():
    salud, avisos = _salud()
    assert salud.estado().ok is None and not avisos


async def test_facturacion_avisa_desde_el_primer_fallo_con_el_motivo():
    salud, avisos = _salud()
    await salud.fallo(_ERROR_FACTURACION)
    await _soltar()
    assert salud.estado().ok is False and salud.estado().tipo == FACTURACION
    assert len(avisos) == 1
    assert "aistudio.google.com/billing" in avisos[0]
    assert "outstanding" not in avisos[0]  # nunca el texto crudo del proveedor


async def test_un_fallo_transitorio_aislado_no_avisa_pero_tres_seguidos_si():
    salud, avisos = _salud()
    await salud.fallo(ProveedorNoDisponible("Gemini 503"))
    await salud.fallo(ProveedorNoDisponible("Gemini 503"))
    await _soltar()
    assert not avisos
    await salud.fallo(ProveedorNoDisponible("Gemini 503"))
    await _soltar()
    assert len(avisos) == 1


async def test_un_exito_corta_la_racha_antes_del_umbral():
    salud, avisos = _salud()
    for _ in range(2):
        await salud.fallo(ProveedorNoDisponible("Gemini 503"))
    await salud.exito()
    await salud.fallo(ProveedorNoDisponible("Gemini 503"))
    await _soltar()
    assert not avisos and salud.estado().fallos_seguidos == 1


async def test_no_repite_el_aviso_en_cada_fallo_pero_recuerda_pasado_el_plazo():
    reloj = _Reloj()
    salud, avisos = _salud(reloj, recordatorio=timedelta(hours=6))
    for _ in range(5):
        await salud.fallo(_ERROR_FACTURACION)
    await _soltar()
    assert len(avisos) == 1
    reloj.avanzar(hours=6, minutes=1)
    await salud.fallo(_ERROR_FACTURACION)
    await _soltar()
    assert len(avisos) == 2 and "Sigue caído" in avisos[1]


async def test_si_cambia_el_motivo_se_vuelve_a_avisar():
    salud, avisos = _salud()
    await salud.fallo(_ERROR_FACTURACION)
    await salud.fallo(errors.ClientError(400, {"error": {"code": 400, "message": "API key not valid"}}))
    await _soltar()
    assert len(avisos) == 2


async def test_al_recuperarse_avisa_una_sola_vez():
    reloj = _Reloj()
    salud, avisos = _salud(reloj)
    await salud.fallo(_ERROR_FACTURACION)
    reloj.avanzar(hours=2)
    await salud.exito()
    await salud.exito()
    await _soltar()
    assert len(avisos) == 2 and avisos[1].startswith("✅")
    assert salud.estado().ok is True and salud.estado().fallos_seguidos == 0


async def test_recuperarse_sin_haber_avisado_no_manda_nada():
    salud, avisos = _salud()
    await salud.fallo(ProveedorNoDisponible("Gemini 503"))
    await salud.exito()
    await _soltar()
    assert not avisos


async def test_un_aviso_que_falla_no_rompe_al_bot():
    async def roto(texto):
        raise RuntimeError("telegram caído")

    salud = SaludIA(avisar=roto)
    await salud.fallo(_ERROR_FACTURACION)
    await _soltar()
    assert salud.estado().ok is False


async def test_sin_canal_configurado_solo_registra_el_estado():
    salud = SaludIA(avisar=None)
    await salud.fallo(_ERROR_FACTURACION)
    assert salud.estado().tipo == FACTURACION


class _LLM:
    def __init__(self, *resultados):
        self._resultados = list(resultados)

    async def generate(self, history, system_prompt, tools, forzar_herramienta=None, obligar_herramienta=False):
        r = self._resultados.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


async def test_el_decorador_registra_sin_alterar_el_resultado_ni_la_excepcion():
    salud, _ = _salud()
    llm = LLMVigilado(_LLM(_ERROR_FACTURACION, LLMReply(text="ok")), salud)
    mensajes = [Message(role="user", text="x")]
    with pytest.raises(errors.ClientError):
        await llm.generate(mensajes, "s", [])
    assert salud.estado().ok is False
    assert (await llm.generate(mensajes, "s", [])).text == "ok"
    assert salud.estado().ok is True


def _runtime(salud):
    async def noop(*_):
        pass

    store = MetaEventStore("sqlite+aiosqlite:///:memory:")
    consumidor = SimpleNamespace(activo=lambda: True, iniciar=lambda: None, close=noop)
    app_chat = SimpleNamespace(start=noop, close=noop, salud=salud)
    return MetaRuntime(app_chat, store, {}, {}, consumidor)


async def _consultar(salud, ruta):
    app = create_app(Settings(_env_file=None), _runtime(salud))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://prueba") as http:
            return await http.get(ruta)


async def test_endpoint_responde_200_sin_datos_y_200_si_gemini_anda():
    salud, _ = _salud()
    r = await _consultar(salud, "/estado-ia")
    assert r.status_code == 200 and r.json() == {"status": "sin_datos"}
    await salud.exito()
    r = await _consultar(salud, "/estado-ia")
    assert r.status_code == 200 and r.json()["status"] == "ok"


async def test_endpoint_responde_503_si_gemini_falla_y_no_revela_el_motivo():
    salud, _ = _salud()
    await salud.fallo(_ERROR_FACTURACION)
    r = await _consultar(salud, "/estado-ia")
    assert r.status_code == 503
    cuerpo = r.json()
    assert cuerpo["status"] == "degradado" and "fallando_desde" in cuerpo
    assert "billing" not in r.text.lower() and "facturacion" not in r.text.lower()


async def test_ready_sigue_en_200_pero_informa_el_estado_de_la_ia():
    salud, _ = _salud()
    await salud.fallo(_ERROR_FACTURACION)
    r = await _consultar(salud, "/ready")
    assert r.status_code == 200 and r.json()["ia"] == "degradado"


async def test_con_telegram_configurado_el_aviso_de_caida_llega_al_chat(tmp_path, monkeypatch):
    from asistente import meta_container
    from asistente.infrastructure.telegram import client as telegram

    enviados = []

    async def enviar(self, texto):
        enviados.append((self.chat_id, texto))
        return True, ""

    monkeypatch.setattr(telegram.TelegramClient, "enviar", enviar)

    async def noop():
        pass

    salud = SaludIA()
    monkeypatch.setattr(
        meta_container, "build_application",
        lambda settings: SimpleNamespace(agent=SimpleNamespace(), start=noop, close=noop, salud=salud, store=None, api=None),
    )
    runtime = meta_container.build_meta_runtime(Settings(
        _env_file=None, database_url=f"sqlite+aiosqlite:///{tmp_path / 'salud.db'}", gemini_api_key="ficticia",
        meta_messenger_enabled=True, meta_graph_api_version="v26.0", meta_messenger_page_id="123",
        meta_messenger_app_secret="secreto-ficticio", meta_verify_token="verify-ficticio",
        telegram_bot_token="123:ficticio", telegram_chat_id="-100999",
    ))
    try:
        await salud.fallo(_ERROR_FACTURACION)
        await _soltar()
        assert len(enviados) == 1 and enviados[0][0] == "-100999"
        assert "billing" in enviados[0][1]
    finally:
        await runtime.close()


async def test_sin_telegram_no_hay_canal_y_el_bot_sigue(tmp_path, monkeypatch):
    from asistente import meta_container

    async def noop():
        pass

    salud = SaludIA()
    monkeypatch.setattr(
        meta_container, "build_application",
        lambda settings: SimpleNamespace(agent=SimpleNamespace(), start=noop, close=noop, salud=salud, store=None, api=None),
    )
    runtime = meta_container.build_meta_runtime(Settings(
        _env_file=None, database_url=f"sqlite+aiosqlite:///{tmp_path / 'sin.db'}", gemini_api_key="ficticia",
        meta_messenger_enabled=True, meta_graph_api_version="v26.0", meta_messenger_page_id="123",
        meta_messenger_app_secret="secreto-ficticio", meta_verify_token="verify-ficticio",
    ))
    try:
        assert salud.avisar is None
        await salud.fallo(_ERROR_FACTURACION)  # no debe lanzar
        assert salud.estado().ok is False
    finally:
        await runtime.close()
