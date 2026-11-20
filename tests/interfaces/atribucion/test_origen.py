from asistente.infrastructure.atribucion import contexto_origen, obtener_origen


def test_obtener_origen_sin_contexto_devuelve_consola():
    assert obtener_origen() == "consola"


def test_contexto_origen_declara_el_origen_y_lo_restaura_al_salir():
    with contexto_origen("instagram"):
        assert obtener_origen() == "instagram"
    assert obtener_origen() == "consola"
