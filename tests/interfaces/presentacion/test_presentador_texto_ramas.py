from asistente.application.respuesta import Respuesta
from asistente.interfaces.presentacion import MensajeTexto, PresentadorTexto


def test_presentador_texto_sin_opciones_no_agrega_lineas():
    assert PresentadorTexto().presentar(Respuesta("Hola")) == [MensajeTexto("Hola")]
