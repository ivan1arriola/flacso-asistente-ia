"""El núcleo del chat no sabe en qué medio corre: conversación opaca, sin canal ni atribución."""

import dataclasses
import hashlib
import json
from pathlib import Path

import httpx
from helpers import (
    DATOS,
    RegistroFalso,
    ScriptLLM,
    armar,
    elegir,
    interpretar,
)

from asistente.application.messages import IncomingMessage
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion, Respuesta
from asistente.application.use_cases.consultas import RegistrarConsultaInformacion
from asistente.domain.consulta_informacion import (
    ConsultaInformacion,
    DatosContacto,
    EtapaInformacion,
    NivelAcademico,
    ProcesoInformacion,
    enlace_de_carta,
)
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.atribucion import contexto_origen, obtener_origen
from asistente.infrastructure.wordpress.consultas import WordPressRegistroConsultas
from asistente.interfaces.atribucion import atribuir_respuesta, carta_con_utm

SRC = Path(__file__).resolve().parents[1] / "src" / "asistente"
OFERTA_ABIERTA = Foco(
    Categoria.OFERTA, 17, "Maestría en Género", "https://flacso.edu.uy/formacion/maestrias/genero/", True
)
CARTA = "https://flacso.edu.uy/formacion/maestrias/genero/carta"
DATOS_OK = DatosContacto(
    "Lucía", "Pérez", "lucia@example.org", "Chile", "Psicóloga", NivelAcademico.UNIVERSITARIO
)


def _msg(texto, conversacion="conv-opaca-1", usuario="persona-9"):
    return IncomingMessage(conversation_id=conversacion, user_id=usuario, text=texto)


# --- Contrato del mensaje -------------------------------------------------------------------


def test_el_mensaje_no_tiene_canal_y_su_clave_es_la_conversacion_opaca():
    mensaje = _msg("hola", conversacion="cualquier-cosa:123")
    assert mensaje.session_key == "cualquier-cosa:123"
    assert "channel" not in {f.name for f in dataclasses.fields(IncomingMessage)}


async def test_el_nucleo_funciona_con_una_conversacion_opaca_sin_canal():
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **DATOS), interpretar("confirmar"))
    agente, store, registro = armar(llm)
    await store.save("x-77", Sesion(estado=EstadoConversacion(foco=OFERTA_ABIERTA)))
    await agente.responder(_msg("precio?", conversacion="x-77"))
    await agente.responder(_msg("Soy Lucía Pérez, Lucia@Example.org, de Chile, psicóloga, título", "x-77"))
    r = await agente.responder(_msg("sí", conversacion="x-77"))
    (consulta,) = registro.consultas
    assert consulta.conversacion_id == "x-77"
    assert not hasattr(consulta, "canal")
    assert CARTA in r.texto and "utm_" not in r.texto
    assert [(o.titulo, o.url) for o in r.opciones] == [("Ver carta", CARTA)]


async def _confirmar_con(entrada):
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **DATOS), interpretar("confirmar"))
    agente, store, registro = armar(llm)
    await store.save("op-1", Sesion(estado=EstadoConversacion(foco=OFERTA_ABIERTA)))
    await agente.responder(_msg("precio?", conversacion="op-1"))
    r = await agente.responder(_msg("Soy Lucía Pérez, Lucia@Example.org, de Chile, psicóloga, título", "op-1"))
    texto = entrada(r.opciones)
    return await agente.responder(_msg(texto, conversacion="op-1")), registro


async def test_elegir_una_opcion_equivale_a_escribir_su_texto_sin_canal():
    por_numero, reg_1 = await _confirmar_con(lambda opciones: "1")
    por_texto, reg_2 = await _confirmar_con(lambda opciones: opciones[0].texto_al_elegir)
    assert por_numero == por_texto
    assert len(reg_1.consultas) == len(reg_2.consultas) == 1


# --- Identidad del evento (compatibilidad con lo ya registrado) ----------------------------


async def test_el_event_id_es_identico_al_formato_anterior():
    registro = RegistroFalso()
    proceso = ProcesoInformacion(
        EtapaInformacion.CONFIRMANDO, DATOS_OK, OFERTA_ABIERTA, id_proceso="abc123"
    )
    await RegistrarConsultaInformacion(registro).ejecutar(proceso, "consola:local", "local")
    anterior = ":".join(["consola", "local", "oferta", "17", "lucia@example.org", "abc123"])
    esperado = "metabot-" + hashlib.sha256(anterior.encode()).hexdigest()
    assert OFERTA_ABIERTA.categoria.value == "oferta"
    assert registro.consultas[0].event_id == esperado
    assert registro.consultas[0].conversacion_id == "consola:local"


# --- UTM: solo en el adaptador -------------------------------------------------------------


def test_el_dominio_devuelve_la_carta_sin_utm_y_conserva_los_parametros():
    assert enlace_de_carta(OFERTA_ABIERTA) == CARTA
    con_query = dataclasses.replace(OFERTA_ABIERTA, url="https://x.org/p/?lang=es")
    assert enlace_de_carta(con_query) == "https://x.org/p/carta?lang=es"


def test_solo_las_ofertas_abiertas_tienen_carta():
    cerrada = dataclasses.replace(OFERTA_ABIERTA, inscripcion_abierta=False)
    seminario = dataclasses.replace(OFERTA_ABIERTA, categoria=Categoria.SEMINARIO)
    assert enlace_de_carta(cerrada) == "" and enlace_de_carta(seminario) == ""


def test_atribuir_respuesta_solo_toca_los_botones_de_carta():
    otro = "https://flacso.edu.uy/evento/1/"
    respuesta = Respuesta(
        f"Carta del programa: {CARTA}\nEvento: {otro}",
        (Opcion("Ver carta", url=CARTA), Opcion("Ver evento", url=otro), Opcion("Sí", "sí")),
    )
    atribuida = atribuir_respuesta(respuesta, "instagram")
    esperada = carta_con_utm(CARTA, "instagram")
    assert esperada.startswith(CARTA + "?utm_source=instagram&utm_medium=dm&utm_campaign=asistente_ia")
    assert atribuida.texto == respuesta.texto and "utm_" not in atribuida.texto  # el texto queda limpio
    assert atribuida.opciones[0].url == esperada
    assert atribuida.opciones[1:] == respuesta.opciones[1:]
    assert respuesta.opciones[0].url == CARTA  # el original no se muta


def test_atribuir_respuesta_sin_carta_devuelve_lo_mismo():
    respuesta = Respuesta("hola", (Opcion("Sí", "sí"),))
    assert atribuir_respuesta(respuesta, "consola") == respuesta


def test_la_carta_con_utm_conserva_parametros_existentes():
    assert carta_con_utm("https://x.org/p/carta?lang=es", "instagram").startswith(
        "https://x.org/p/carta?lang=es&utm_source=instagram&utm_medium=dm"
    )


def test_application_y_domain_no_nombran_medios_ni_utm():
    prohibidas = ("instagram", "messenger", "consola", "utm_", "channel")
    for carpeta in ("application", "domain"):
        for archivo in (SRC / carpeta).rglob("*.py"):
            texto = archivo.read_text(encoding="utf-8").lower()
            for palabra in prohibidas:
                assert palabra not in texto, f"{archivo.name} nombra «{palabra}»"
            assert "asistente.interfaces" not in texto and "asistente.infrastructure" not in texto
    antiguo = SRC / "application" / "presentacion.py"
    assert not antiguo.exists()


# --- Origen externo en el adaptador de WordPress -------------------------------------------


def _consulta(conversacion="consola:local"):
    return ConsultaInformacion("metabot-" + "a" * 64, conversacion, OFERTA_ABIERTA, DATOS_OK, "m")


async def _canal_enviado(origen=None):
    vistos = []

    def handler(request: httpx.Request) -> httpx.Response:
        vistos.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True})

    http = httpx.AsyncClient(base_url="https://x.test", transport=httpx.MockTransport(handler))
    registro = WordPressRegistroConsultas("https://x.test", "t" * 40, http)
    if origen is None:
        await registro.registrar(_consulta("meta-opaco-1"))
    else:
        with contexto_origen(origen):
            await registro.registrar(_consulta("meta-opaco-1"))
    return vistos[0]["channel"]


def test_el_origen_por_defecto_es_consola_y_el_contexto_se_restaura():
    assert obtener_origen() == "consola"
    with contexto_origen("instagram"):
        assert obtener_origen() == "instagram"
    assert obtener_origen() == "consola"


async def test_wordpress_mapea_channel_desde_el_origen_y_no_desde_la_conversacion():
    assert await _canal_enviado() == "consola"
    assert await _canal_enviado("messenger") == "messenger"
