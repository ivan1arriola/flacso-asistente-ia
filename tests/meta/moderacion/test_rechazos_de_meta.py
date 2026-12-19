"""Cuando Meta rechaza un pedido: motivo entendible, rastro en la base, un solo aviso y nada que se caiga."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from asistente.infrastructure.meta import errores
from asistente.infrastructure.meta.errores import codigo_de, explicar, tipo_de
from asistente.infrastructure.meta.models import ResultadoEnvio
from asistente.interfaces.meta.moderacion import _motivo
from asistente.interfaces.meta.rechazos import VigiaRechazos
from asistente.interfaces.meta.telegram import TEXTO_FALLO, DespachadorTelegram
from dobles_comentarios import GENERO, ClienteFalso, _armar, _comentario, _correr
from dobles_moderacion import CHAT, TelegramFalso

SIN_PERMISO = ResultadoEnvio("rechazada", codigo="http_403:200")


@pytest.mark.parametrize("http,error,codigo,tipo", [
    (403, {"code": 200}, "http_403:200", errores.PERMISO),
    (403, {"code": 200, "error_subcode": 99}, "http_403:200", errores.PERMISO),
    (403, {"code": 10}, "http_403:10", errores.PERMISO),
    (400, {"code": 10, "error_subcode": 2018278}, "http_400:2018278", errores.PLAZO),
    (401, {"code": 190, "error_subcode": 463}, "http_401:190", errores.TOKEN),
    (400, {"code": 190}, "http_400:190", errores.TOKEN),
    (429, {"code": 4}, "http_429:4", errores.LIMITE),
    (400, {"code": 100, "error_subcode": 33}, "http_400:33", ""),
    (400, "texto", "http_400", ""),
    (500, {"code": 1}, "http_500:1", errores.SIN_RESPUESTA),
])
def test_el_codigo_y_el_tipo_de_cada_rechazo(http, error, codigo, tipo):
    obtenido = codigo_de(httpx.Response(http, json={"error": error}))
    assert (obtenido, tipo_de(obtenido)) == (codigo, tipo)


def test_un_codigo_desconocido_no_inventa_una_explicacion():
    assert explicar("rechazada") == "" and tipo_de("timeout") == errores.SIN_RESPUESTA


@pytest.mark.parametrize("codigo", ["http_403:200", "http_401:190", "http_429:4", "http_400:2018278", "error_transporte"])
def test_el_mensaje_entero_entra_en_la_ventana_de_telegram(codigo):
    texto = f"Instagram no lo pudo eliminar {_motivo(ResultadoEnvio('rechazada', codigo=codigo))} Sigue pendiente."
    assert len(texto) <= 190 and explicar(codigo) in texto


def _vigia(respuesta=(True, "")):
    avisos, reloj = [], SimpleNamespace(ahora=datetime(2026, 12, 19, tzinfo=UTC))

    async def avisar(texto):
        avisos.append(texto)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    return VigiaRechazos(avisar, lambda: reloj.ahora), avisos, reloj


async def test_avisa_una_vez_por_red_y_lo_repite_al_dia_siguiente():
    vigia, avisos, reloj = _vigia()
    for canal in ("messenger", "messenger", "instagram"):
        await vigia.registrar(canal, "una respuesta a un comentario", SIN_PERMISO)
    assert len(avisos) == 2 and "Facebook" in avisos[0] and "http_403:200" in avisos[0] and "permiso" in avisos[0]
    reloj.ahora += timedelta(hours=25)
    await vigia.registrar("messenger", "un mensaje directo", SIN_PERMISO)
    assert len(avisos) == 3


async def test_no_avisa_por_exitos_ni_por_fallas_de_una_sola_persona():
    vigia, avisos, _ = _vigia()
    for r in (ResultadoEnvio("enviada"), ResultadoEnvio("rechazada", codigo="http_400:2018278"), ResultadoEnvio("incierta", codigo="timeout")):
        await vigia.registrar("messenger", "un mensaje directo", r)
    assert avisos == []


@pytest.mark.parametrize("respuesta", [(False, "timeout"), RuntimeError("secreto")])
async def test_si_telegram_falla_no_lanza_y_lo_vuelve_a_intentar(respuesta, caplog):
    vigia, avisos, _ = _vigia(respuesta)
    for _ in range(2):
        await vigia.registrar("messenger", "un mensaje directo", SIN_PERMISO)
    assert len(avisos) == 2 and "No se pudo avisar" in caplog.text and "secreto" not in caplog.text


async def test_un_comentario_rechazado_guarda_el_codigo_avisa_y_se_cuenta(tmp_path):
    class SinPermiso(ClienteFalso):
        async def responder_privado(self, comentario_id, texto):
            return SIN_PERMISO

    consumidor, store, sesiones = await _armar(tmp_path, SinPermiso(), GENERO)
    consumidor.vigia, avisos, _ = _vigia()
    try:
        comentario = _comentario("c1", "Género")
        await store.guardar([comentario])
        await _correr(consumidor)
        assert await store.revisiones() == [{"comentario_id": "c1", "codigo": "privado_rejected:http_403:200"}]
        assert len(avisos) == 1
        desde = comentario.occurred_at
        assert await store.rechazadas(desde - timedelta(days=1)) == {comentario.channel: 1}
        assert await store.rechazadas(desde + timedelta(days=1)) == {}
    finally:
        await store.close()
        await sesiones.close()


class _Rotas:
    async def desde_telegram(self, actualizacion):
        raise RuntimeError("secreto")

    async def contar_pendientes(self):
        raise RuntimeError("secreto")


def _despachador():
    telegram = TelegramFalso()
    telegram.textos = []

    async def enviar(texto):
        telegram.textos.append(texto)
        return True, ""

    telegram.enviar = enviar
    return DespachadorTelegram(telegram, frozenset({"7"}), _Rotas(), None), telegram


async def test_si_algo_se_cae_el_boton_y_el_comando_contestan_igual(caplog):
    despachador, telegram = _despachador()
    comun = {"from": {"id": 7}}
    await despachador.desde_telegram({"callback_query": {**comun, "id": "cb", "data": "m:h:c1", "message": {"chat": {"id": CHAT}}}})
    await despachador.desde_telegram({"message": {**comun, "chat": {"id": CHAT}, "text": "/pendientes"}})
    assert telegram.respuestas == [("cb", TEXTO_FALLO)] and telegram.alertas == [True] and telegram.textos == [TEXTO_FALLO]
    assert "RuntimeError" in caplog.text and "secreto" not in caplog.text


async def test_un_error_con_un_mensaje_de_otro_chat_no_contesta():
    despachador, telegram = _despachador()

    async def roto(mensaje):
        raise RuntimeError

    despachador._mensaje = roto
    await despachador.desde_telegram({"message": {"chat": {"id": "otro"}, "text": "/pendientes"}})
    assert telegram.textos == [] and telegram.respuestas == []
