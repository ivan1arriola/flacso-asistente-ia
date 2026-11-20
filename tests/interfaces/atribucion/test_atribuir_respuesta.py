from asistente.application.respuesta import Opcion, Respuesta, recortar
from asistente.interfaces.atribucion import atribuir_respuesta


def test_atribuir_respuesta_deja_sin_cambios_opciones_que_no_son_carta():
    sin_url = Opcion("Ver todo")
    otra = Opcion("Agenda", url="https://flacso.edu.uy/agenda/")
    r = atribuir_respuesta(Respuesta("x", (sin_url, otra)), "instagram")
    assert r.opciones == (sin_url, otra)


def test_atribuir_respuesta_agrega_utm_solo_al_boton_de_carta():
    carta = Opcion("Ver carta", url="https://flacso.edu.uy/formacion/x/carta")
    r = atribuir_respuesta(Respuesta("x", (carta,)), "instagram")
    assert "utm_source=instagram" in r.opciones[0].url and "utm_content=carta" in r.opciones[0].url


def test_recortar_cuando_corta_justo_en_un_espacio_no_descarta_la_ultima_palabra():
    assert recortar("ab cd ef", 6) == "ab cd…"
