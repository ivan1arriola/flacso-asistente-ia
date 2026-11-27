from asistente.domain.conversacion import EstadoConversacion, transicion


def test_transicion_cuando_el_evento_es_desconocido_no_devuelve_estado():
    assert transicion(EstadoConversacion(), object()) is None
