from asistente.domain.consulta_informacion import DatosContacto, aplicar


def test_aplicar_cuando_el_pais_es_demasiado_corto_lo_rechaza():
    datos, rechazados = aplicar(DatosContacto(), {"pais": "U"})
    assert rechazados == ["pais"] and datos.pais == ""
