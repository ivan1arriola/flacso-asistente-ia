"""Opciones (botones, lista) de punta a punta y su dibujo en consola. Sin red."""

from helpers import RepoProgramas, ScriptLLM, armar, elegir, mensaje, resumen

from asistente.application.presentacion import presentador_de
from asistente.application.respuesta import Opcion, Respuesta, recortar
from asistente.application.use_cases.programas import BuscarProgramas
from asistente.interfaces.cli import _dibujar


def test_elegir_una_opcion_equivale_a_escribir_su_valor():
    assert Opcion("Eventos", "¿Qué eventos hay?").texto_al_elegir == "¿Qué eventos hay?"
    assert Opcion("Eventos").texto_al_elegir == "Eventos"


def test_los_recortes_no_cortan_palabras():
    titulo = "Estudios sobre Varones y Masculinidades en el marco de los Estudios de Género y Diversidad"
    corto = recortar(titulo, 80)
    assert len(corto) <= 80 and corto.endswith("…")
    assert titulo.startswith(corto[:-1])  # corta en el límite de una palabra


# --- Tocar una opción lleva al mismo lugar que escribirla ---------------------------------------------


async def test_tocar_una_opcion_de_la_lista_identifica_exactamente_ese_programa():
    repo = RepoProgramas(
        [
            resumen(10, "Especialización en Género, Cambio Climático y Desastres", "especializacion"),
            resumen(12, "Cambio Climático y Género", "seminario"),
        ]
    )
    # El título completo, en orden, es ese programa y no los que lo mencionan de pasada.
    encontrados = await BuscarProgramas(repo).ejecutar("Quiero ver la información de «Cambio Climático y Género»")
    assert [p.id for p in encontrados] == [12]
    # Las mismas palabras en otro orden son un tema: no se elige por aproximación.
    assert {p.id for p in await BuscarProgramas(repo).ejecutar("género y cambio climático")} == {10, 12}


async def test_la_opcion_de_una_lista_vuelve_al_agente_como_un_mensaje_mas():
    repo = RepoProgramas([resumen(10, "Diploma en Género", "diploma"), resumen(11, "Diploma en Infancias", "diploma")])
    llm = ScriptLLM(
        elegir("buscar_programas", consulta="diploma"),
        elegir("ficha_programa", programa="Diploma en Infancias"),
    )
    agente, _, _ = armar(llm, repo)
    lista = await agente.responder(mensaje("qué diplomas hay"))
    segunda = lista.opciones[1].texto_al_elegir  # lo que «dice» quien toca la segunda
    assert segunda == "Quiero ver la información de «Diploma en Infancias»"
    await agente.responder(mensaje(segunda))
    assert llm.llamadas[1][2][-1].text == segunda  # el selector la recibe como un mensaje de texto


# --- La consola dibuja los mensajes de la estrategia ---------------------------------------------------


def test_la_consola_dibuja_una_lista_numerada_y_los_enlaces_aparte(capsys):
    elegibles = _dibujar(
        presentador_de("instagram").presentar(
            Respuesta(
                "Mirá estas opciones",
                (
                    Opcion("Diploma en Género", detalle="Diploma"),
                    Opcion("Maestría en Educación", detalle="Maestría"),
                    Opcion("Ver sitio", url="https://flacso.edu.uy"),
                ),
            )
        )
    )
    salida = capsys.readouterr().out
    assert "1. Diploma en Género\n     Diploma" in salida
    assert "2. Maestría en Educación" in salida
    assert "Ver sitio: https://flacso.edu.uy" in salida
    assert len(elegibles) == 2  # el enlace no se elige por número


def test_la_consola_dibuja_botones_cortos(capsys):
    opciones = (Opcion("Sí, enviar"), Opcion("Cancelar"))
    _dibujar(presentador_de("consola").presentar(Respuesta("¿Confirma?", opciones)))
    salida = capsys.readouterr().out
    assert "[1] Sí, enviar" in salida and "[2] Cancelar" in salida
