"""Plantilla de eventos: textos exactos según los datos de inscripción del sitio."""

from dataclasses import replace
from datetime import datetime

from helpers import RepoEventos, evento

from asistente.application.respuestas.institucional import PlantillaEventos
from asistente.application.use_cases.eventos import ListarEventos

AHORA = datetime(2026, 11, 1, 10, 0)
FORMULARIO = "https://formularios.flacso.edu.uy/f/charla/"


async def _ejecutar(*eventos, consulta=""):
    plantilla = PlantillaEventos(ListarEventos(RepoEventos(eventos), lambda: AHORA))
    return await plantilla.ejecutar(PlantillaEventos.Params(consulta=consulta), None)  # type: ignore[arg-type]


async def test_eventos_cuando_no_hay_sin_tema_avisa_que_no_hay():
    assert (await _ejecutar()).texto == "No hay eventos próximos publicados."


async def test_eventos_cuando_no_hay_con_tema_lo_menciona():
    assert (await _ejecutar(consulta=" clima ")).texto == "No hay eventos próximos publicados sobre «clima»."


async def test_eventos_sin_inscripcion_en_el_sitio_explica_como_inscribirse_y_enlaza_la_pagina():
    salida = await _ejecutar(evento("Charla sobre género"))
    assert salida.texto == (
        "Próximos eventos:\n\n- Charla sobre género\n  12/11/2026 18:30 · Virtual\n  https://flacso.edu.uy/e/"
        "\n\nPara inscribirse, ingrese a la página del evento y use el botón «Inscribirme»."
    )
    assert [(o.titulo, o.url, o.corto) for o in salida.opciones] == [
        ("Charla sobre género", "https://flacso.edu.uy/e/", "Inscribirme")
    ]


async def test_eventos_con_inscripcion_abierta_el_boton_enlaza_al_formulario_y_no_repite_la_frase():
    e = replace(evento("Charla"), inscripcion_url=FORMULARIO, inscripcion_abierta=True)
    salida = await _ejecutar(e)
    assert salida.texto == (
        "Próximos eventos:\n\n- Charla\n  12/11/2026 18:30 · Virtual\n  Inscripción: " + FORMULARIO
    )
    assert [(o.url, o.corto) for o in salida.opciones] == [(FORMULARIO, "Inscribirme")]


async def test_eventos_con_inscripcion_cerrada_el_boton_enlaza_a_la_pagina_del_evento():
    e = replace(evento("Charla"), inscripcion_url=FORMULARIO, inscripcion_abierta=False)
    salida = await _ejecutar(e)
    assert salida.texto == "Próximos eventos:\n\n- Charla\n  12/11/2026 18:30 · Virtual\n  https://flacso.edu.uy/e/"
    assert [o.url for o in salida.opciones] == ["https://flacso.edu.uy/e/"]


async def test_eventos_gratuito_lo_indica_en_la_linea_del_evento():
    salida = await _ejecutar(replace(evento("Charla"), gratuito=True))
    assert "  12/11/2026 18:30 · Virtual\n  Gratuito.\n  https://flacso.edu.uy/e/" in salida.texto


async def test_eventos_cuando_hay_varios_los_botones_no_llevan_nombre_corto():
    otro = replace(evento("Otra"), inscripcion_url=FORMULARIO, inscripcion_abierta=True)
    salida = await _ejecutar(evento("Primera"), otro)
    assert [o.corto for o in salida.opciones] == ["", ""]
    assert [o.url for o in salida.opciones] == ["https://flacso.edu.uy/e/", FORMULARIO]
    assert salida.texto.endswith("botón «Inscribirme».")  # el primero no tiene formulario


async def test_eventos_sin_enlace_ni_fecha_no_arma_botones_ni_cierre():
    salida = await _ejecutar(replace(evento("Charla", inicio=None, url=""), inicio=datetime(2026, 12, 1, 9, 0)))
    assert salida.opciones == () and "Para inscribirse" not in salida.texto


async def test_listar_eventos_filtra_por_hora_fina_ordena_y_respeta_el_limite():
    class Repo:
        async def listar(self, *, texto, desde, limite):
            self.desde = desde
            return [evento("Tarde", datetime(2026, 11, 5, 18, 0)), evento("Pasado", datetime(2026, 11, 1, 8, 0)),
                    evento("Sin fecha", None), evento("Temprano", datetime(2026, 11, 2, 9, 0))]

    repo = Repo()
    caso = ListarEventos(repo, lambda: AHORA)  # type: ignore[arg-type]
    assert [e.titulo for e in await caso.ejecutar(" ", True, 5)] == ["Temprano", "Tarde"]
    assert repo.desde == AHORA
    assert [e.titulo for e in await caso.ejecutar("", True, 1)] == ["Temprano"]


async def test_listar_eventos_cuando_no_pide_solo_proximos_no_filtra_y_deja_los_sin_fecha_al_final():
    class Repo:
        async def listar(self, *, texto, desde, limite):
            assert desde is None
            return [evento("Sin fecha", None), evento("Pasado", datetime(2026, 11, 1, 8, 0))]

    caso = ListarEventos(Repo(), lambda: AHORA.replace(tzinfo=None))  # type: ignore[arg-type]
    assert [e.titulo for e in await caso.ejecutar(solo_proximos=False)] == ["Pasado", "Sin fecha"]
