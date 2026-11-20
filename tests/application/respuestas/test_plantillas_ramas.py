"""Ramas de las plantillas del catálogo: elegir_programa, vínculos, convenios, contacto y modalidad."""

from datetime import date, datetime

import pytest
from helpers import (
    RegistroFalso,
    RepoEventos,
    RepoInstitucional,
    RepoProgramas,
    ScriptLLM,
    convenio,
    convocatoria,
    evento,
    oferta,
    resumen,
    seminario,
)
from pydantic import BaseModel

from asistente.application.respuestas import vistas
from asistente.application.respuestas.base import Catalogo, Contexto, Plantilla, Salida, _limpiar_esquema
from asistente.container import ensamblar_catalogo
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.ports import FuenteNoDisponible
from asistente.domain.programas import Categoria, Foco

HOY = date(2026, 11, 1)
AHORA = datetime(2026, 11, 1, 12, 0)


def _catalogo(programas=None, eventos=None, institucional=None, correo=""):
    catalogo, _ = ensamblar_catalogo(
        programas or RepoProgramas(), eventos or RepoEventos(), institucional or RepoInstitucional(),
        ScriptLLM(), RegistroFalso(), hoy=lambda: HOY, ahora=lambda: AHORA, correo=correo,
    )
    return catalogo


def _ctx(foco=None):
    return Contexto(EstadoConversacion(foco=foco), "consola:u1", "u1", HOY)


MAESTRIAS = [resumen(1, "Maestría en Arte", "maestria"), resumen(2, "Maestría en Danza", "maestria")]


# --- elegir_programa ------------------------------------------------------------------


async def test_elegir_programa_cuando_ningun_titulo_se_resuelve_pregunta_sobre_que_consulta():
    salida = await _catalogo(RepoProgramas(MAESTRIAS)).ejecutar(
        "elegir_programa", {"programas": ["Nada de esto", "Tampoco"]}, _ctx()
    )
    assert salida.texto == vistas.TEXTO_COMENTARIO_ACLARAR
    assert salida.opciones == vistas.MENU_INICIAL


async def test_elegir_programa_con_titulos_del_sitio_ofrece_una_opcion_por_programa_sin_repetir():
    salida = await _catalogo(RepoProgramas(MAESTRIAS)).ejecutar(
        "elegir_programa",
        {"programas": ["Maestría en Arte", "maestría en arte", "Maestría en Danza"]},
        _ctx(),
    )
    assert salida.texto == vistas.TEXTO_ELEGIR_PROGRAMA
    assert [o.titulo for o in salida.opciones] == ["Maestría en Arte", "Maestría en Danza"]


async def test_elegir_programa_cuando_el_titulo_es_ambiguo_solo_vale_el_titulo_exacto():
    programas = RepoProgramas([
        resumen(1, "Maestría en Arte", "maestria"),
        resumen(2, "Maestría en Arte y Sociedad", "maestria"),
    ])
    salida = await _catalogo(programas).ejecutar(
        "elegir_programa", {"programas": ["Maestría en Arte", "Maestría en Arte y Sociedad"]}, _ctx()
    )
    assert [o.titulo for o in salida.opciones] == ["Maestría en Arte", "Maestría en Arte y Sociedad"]


# --- vinculos_publicacion -------------------------------------------------------------


def _vincular(**params):
    return _catalogo(RepoProgramas(MAESTRIAS), RepoEventos([evento("Charla de arte")])).ejecutar(
        "vinculos_publicacion", params, _ctx()
    )


async def test_vinculos_sin_programas_vigentes_muestra_solo_los_eventos():
    salida = await _vincular(eventos=[1])
    assert salida.texto.startswith("Próximos eventos:\n\n- Charla de arte")
    assert [o.titulo for o in salida.opciones] == ["Charla de arte"]


async def test_vinculos_sin_eventos_vigentes_ofrece_los_programas():
    salida = await _vincular(programas=["Maestría en Arte"], eventos=[99])
    assert salida.texto == vistas.TEXTO_ELEGIR_PROGRAMA
    assert [o.titulo for o in salida.opciones] == ["Maestría en Arte"]


async def test_vinculos_con_programas_y_eventos_junta_ambos_en_un_mensaje():
    salida = await _vincular(programas=["Maestría en Arte"], eventos=[1])
    assert salida.texto.startswith(f"{vistas.TEXTO_ELEGIR_PROGRAMA}\n\nPróximos eventos:")
    assert [o.titulo for o in salida.opciones] == ["Maestría en Arte", "Charla de arte"]


# --- convenios ------------------------------------------------------------------------

CIERRE = "Las condiciones y el alcance de cada convenio se confirman con Inscripciones: escriba a Inscripciones."


async def _convenios(convenios, institucion=""):
    return await _catalogo(institucional=RepoInstitucional(convenios=convenios)).ejecutar(
        "convenios", {"institucion": institucion}, _ctx()
    )


async def test_convenios_cuando_no_hay_ninguno_lo_informa():
    assert (await _convenios([])).texto == f"No hay convenios publicados en este momento. {CIERRE}"


async def test_convenios_cuando_la_institucion_no_coincide_informa_cuantos_hay():
    salida = await _convenios([convenio(1, "ANEP")], "Udelar")
    assert salida.texto == (
        f"No encontramos un convenio con «Udelar». Contamos con convenios con 1 instituciones. {CIERRE}"
    )


async def test_convenios_con_coincidencia_muestra_descripcion_y_enlace_si_los_hay():
    salida = await _convenios(
        [convenio(1, "ANEP", "Descuento del 10%.", "https://flacso.edu.uy/anep/"), convenio(2, "ANEP Primaria")],
        "ANEP",
    )
    assert salida.texto == (
        "Existe convenio con:\n\n- ANEP\n  Descuento del 10%.\n  https://flacso.edu.uy/anep/\n\n"
        f"- ANEP Primaria\n\n{CIERRE}"
    )


async def test_convenios_sin_institucion_lista_hasta_diez_y_cuenta_el_resto():
    salida = await _convenios([convenio(i, f"Institución {i:02d}") for i in range(12)])
    assert salida.texto.startswith("Contamos con convenios con 12 instituciones. Algunas de ellas:\n\n- Institución 00")
    assert "- Institución 09\n… y 2 más.\n\nIndíquenos la institución para ver su convenio." in salida.texto


async def test_convenios_sin_institucion_y_pocos_no_agrega_el_resto():
    salida = await _convenios([convenio(1, "ANEP")])
    assert salida.texto == (
        "Contamos con convenios con 1 instituciones. Algunas de ellas:\n\n- ANEP\n\n"
        f"Indíquenos la institución para ver su convenio. {CIERRE}"
    )


# --- contacto -------------------------------------------------------------------------

PROGRAMAS = RepoProgramas([resumen(1, "Maestría X", "maestria")], ofertas=[oferta(1, "Maestría X")])
FOCO = Foco(Categoria.OFERTA, 1, "Maestría X", "https://flacso.edu.uy/1/", True)


async def _contacto(params, foco=None, programas=PROGRAMAS, correo=""):
    return await _catalogo(programas, correo=correo).ejecutar("contacto", params, _ctx(foco))


async def test_contacto_de_un_programa_nombrado_da_el_correo_del_programa():
    salida = await _contacto({"programa": "Maestría X"})
    assert salida.texto == "Para consultas sobre «Maestría X» puede escribir a programa@flacso.edu.uy."


async def test_contacto_sin_nombrar_programa_usa_el_que_se_estaba_consultando():
    salida = await _contacto({}, foco=FOCO)
    assert salida.texto == "Para consultas sobre «Maestría X» puede escribir a programa@flacso.edu.uy."


async def test_contacto_institucional_da_el_correo_general_aunque_haya_programa_en_foco():
    salida = await _contacto({"institucional": True}, foco=FOCO, correo="ins@flacso.edu.uy")
    assert salida.texto == "Puede escribirnos a ins@flacso.edu.uy."


async def test_contacto_de_un_programa_que_no_se_resuelve_da_el_correo_general():
    salida = await _contacto({"programa": "Inexistente"}, correo="ins@flacso.edu.uy")
    assert salida.texto == "Puede escribirnos a ins@flacso.edu.uy."


async def test_contacto_sin_programa_ni_correo_general_dice_que_no_hay_correo():
    salida = await _contacto({})
    assert salida.texto == "No tenemos un correo de contacto disponible en este momento."


async def test_contacto_de_un_seminario_en_foco_sin_correo_propio_cae_al_general():
    programas = RepoProgramas([resumen(5, "Seminario Z", "seminario")], seminarios=[seminario(5, "Seminario Z")])
    foco = Foco(Categoria.SEMINARIO, 5, "Seminario Z", "", True)
    salida = await _contacto({}, foco=foco, programas=programas, correo="ins@flacso.edu.uy")
    assert salida.texto == "Puede escribirnos a ins@flacso.edu.uy."


# --- buscar_programas con modalidad ---------------------------------------------------


async def test_buscar_con_modalidad_cuando_solo_hay_parciales_los_filtra_y_aclara_la_modalidad():
    programas = RepoProgramas(
        [resumen(1, "Maestría en Arte", "maestria")],
        convocatorias=[convocatoria(Categoria.OFERTA, 1, date(2027, 4, 7))],
    )
    salida = await _catalogo(programas).ejecutar(
        "buscar_programas", {"consulta": "arte danza", "modalidad": "virtual"}, _ctx()
    )
    assert salida.texto == (
        "No encontramos propuestas sobre «arte danza» con modalidad virtual en las convocatorias "
        "publicadas. Puede consultar estas propuestas relacionadas. Si lo desea, escriba a Inscripciones."
    )
    assert [o.titulo for o in salida.opciones][:1] == ["Maestría en Arte"]


async def test_buscar_con_modalidad_sin_ninguna_coincidencia_ni_parcial_dice_que_no_hay_propuestas():
    salida = await _catalogo(RepoProgramas(MAESTRIAS)).ejecutar(
        "buscar_programas", {"consulta": "zzz", "modalidad": "virtual"}, _ctx()
    )
    assert salida.texto == (
        "No encontramos propuestas sobre «zzz» con modalidad virtual en las convocatorias publicadas. "
        "Si lo desea, escriba a Inscripciones."
    )


# --- Catalogo y esquemas --------------------------------------------------------------


class _Falla(Plantilla):
    name = "falla"
    description = "x"

    class Params(BaseModel):
        pass

    def __init__(self, error):
        self._error = error

    async def ejecutar(self, params, ctx):
        raise self._error


@pytest.mark.parametrize(
    ("error", "esperado"),
    [(FuenteNoDisponible("caído"), "sin_fuente"), (RuntimeError("boom"), "fallo")],
)
async def test_catalogo_cuando_la_respuesta_falla_devuelve_el_texto_fijo_que_corresponde(error, esperado):
    textos = {k: Salida(k) for k in ("no_entendi", "sin_fuente", "fallo")}
    catalogo = Catalogo([_Falla(error)], textos["no_entendi"], textos["sin_fuente"], textos["fallo"])
    assert await catalogo.ejecutar("falla", {}, _ctx()) is textos[esperado]


def test_limpiar_esquema_recorre_items_y_alternativas_ignorando_lo_que_no_es_un_esquema():
    esquema = {
        "title": "T",
        "items": {"title": "I", "default": 1, "type": "string"},
        "anyOf": [{"title": "A", "type": "integer"}, True],
        "additionalProperties": False,
    }
    _limpiar_esquema(esquema)
    assert esquema == {
        "items": {"type": "string"}, "anyOf": [{"type": "integer"}, True], "additionalProperties": False,
    }
