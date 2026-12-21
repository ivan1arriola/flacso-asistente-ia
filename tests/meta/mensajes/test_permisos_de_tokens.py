"""Evaluador de permisos de los tokens de Meta: qué falta, si vence, y cómo se ve en /estado."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from asistente.infrastructure.meta.client import MetaClient
from asistente.infrastructure.meta.models import MetaCuenta
from asistente.infrastructure.meta.permisos import REQUERIDOS, Permisos, de_debug_token, faltantes, resumen
from asistente.interfaces.meta.estado import _permisos

AHORA = datetime(2026, 12, 21, 20, 0, tzinfo=UTC)
TODOS = frozenset(REQUERIDOS["messenger"])


def _cliente(respuesta, canal="messenger"):
    pedidos = []

    def manejador(request):
        pedidos.append(request)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    cliente = MetaClient(MetaCuenta(canal, "1", "tok-secreto", "sec", "", "v26.0"),
                         httpx.AsyncClient(transport=httpx.MockTransport(manejador)))
    return cliente, pedidos


async def test_consulta_debug_token_del_propio_token_y_lee_permisos_y_vencimiento():
    vence = int((AHORA + timedelta(days=60)).timestamp())
    cliente, pedidos = _cliente(httpx.Response(200, json={"data": {
        "is_valid": True, "scopes": ["pages_messaging", "pages_show_list"], "expires_at": vence}}))
    permisos = await cliente.permisos()
    assert permisos.valido and permisos.concedidos == {"pages_messaging", "pages_show_list"}
    assert permisos.vence == datetime.fromtimestamp(vence, UTC)
    (pedido,) = pedidos
    assert pedido.url.path.endswith("/debug_token") and pedido.url.params["input_token"] == "tok-secreto"


@pytest.mark.parametrize("respuesta,codigo", [
    (httpx.Response(400, json={}), "http_400"), (httpx.ReadTimeout("x"), "timeout"),
    (httpx.ConnectError("x"), "error_transporte"), (httpx.Response(200, text="no es json"), "respuesta_invalida"),
])
async def test_si_meta_no_responde_devuelve_un_codigo(respuesta, codigo):
    cliente, _ = _cliente(respuesta)
    assert (await cliente.permisos()).codigo.startswith(codigo)


async def test_instagram_no_se_consulta():
    cliente, pedidos = _cliente(httpx.Response(200, json={}), canal="instagram")
    assert await cliente.permisos() is None and pedidos == []


def test_lectura_tolerante_de_respuestas_raras():
    assert de_debug_token({}) == Permisos()
    assert de_debug_token({"data": {"is_valid": True, "scopes": ["a", 3], "expires_at": 0}}) == Permisos(True, frozenset({"a"}))


def test_falta_pages_manage_engagement_dice_para_que_sirve():
    texto = resumen("messenger", "Facebook", Permisos(True, TODOS - {"pages_manage_engagement"}), AHORA)
    assert texto.startswith("❌ Facebook: al token le faltan permisos")
    assert "pages_manage_engagement (responder, ocultar y eliminar comentarios)" in texto
    assert "tok-secreto" not in texto


def test_completo_que_no_vence_y_que_vence_pronto():
    assert resumen("messenger", "Facebook", Permisos(True, TODOS), AHORA) == "✅ Facebook: el token tiene todos los permisos"
    pronto = resumen("messenger", "Facebook", Permisos(True, TODOS, AHORA + timedelta(days=2)), AHORA)
    assert pronto.splitlines()[1].startswith("⚠️ Facebook: el token vence el 23/12")
    lejos = resumen("messenger", "Facebook", Permisos(True, TODOS, AHORA + timedelta(days=30)), AHORA)
    assert "vence" not in lejos


def test_token_invalido_sin_consulta_y_canal_sin_verificacion():
    assert resumen("messenger", "Facebook", Permisos(False), AHORA).startswith("❌ Facebook: el token no es válido")
    assert "no se pudieron consultar" in resumen("messenger", "Facebook", Permisos(codigo="http_400"), AHORA)
    assert "sin verificar" in resumen("instagram", "Instagram", None, AHORA)
    assert faltantes("instagram", Permisos(True)) == {}


async def test_el_estado_suma_una_linea_por_canal_que_se_puede_verificar():
    async def facebook():
        return Permisos(True, TODOS - {"pages_messaging"})

    async def instagram():
        return None

    async def roto():
        raise RuntimeError("x")

    canales = [("messenger", SimpleNamespace(permisos=facebook)), ("instagram", SimpleNamespace(permisos=instagram)),
               ("otro", SimpleNamespace(permisos=roto)), ("viejo", SimpleNamespace())]
    (linea,) = await _permisos(canales)
    assert "pages_messaging (responder mensajes privados)" in linea
