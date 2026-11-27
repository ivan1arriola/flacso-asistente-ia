from asistente.application.respuesta import Respuesta
from asistente.interfaces.presentacion import MensajeTexto, PresentadorTexto


def test_presentador_texto_sin_opciones_no_agrega_lineas():
    assert PresentadorTexto().presentar(Respuesta("Hola")) == [MensajeTexto("Hola")]


def test_presentador_texto_cuando_el_texto_ya_trae_la_url_no_la_repite():
    from asistente.application.respuesta import Opcion

    texto = "Evento\n  https://flacso.edu.uy/e/50/"
    r = Respuesta(texto, (Opcion("Charla", url="https://flacso.edu.uy/e/50/"),))
    assert PresentadorTexto().presentar(r) == [MensajeTexto(texto)]
