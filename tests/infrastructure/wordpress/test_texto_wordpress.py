"""Conversión defensiva de correos y booleanos que entrega WordPress."""

import pytest

from asistente.infrastructure.wordpress import texto


def test_correo_cuando_llega_en_lista_o_con_separadores_se_normaliza_sin_repetidos():
    assert texto.correo(["davia@flacso.edu.uy"]) == "davia@flacso.edu.uy"
    assert texto.correo(["a@flacso.edu.uy", "b@flacso.edu.uy", "a@flacso.edu.uy"]) == (
        "a@flacso.edu.uy, b@flacso.edu.uy"
    )
    assert texto.correo("a@flacso.edu.uy; b@flacso.edu.uy,  a@flacso.edu.uy ") == (
        "a@flacso.edu.uy, b@flacso.edu.uy"
    )


@pytest.mark.parametrize("valor", [["", "  "], None, "", 5])
def test_correo_cuando_no_hay_direcciones_devuelve_vacio(valor):
    assert texto.correo(valor) == ""


@pytest.mark.parametrize(
    "valor", [True, 1, "1", "true", "TRUE", " True ", "si", "sí", "SÍ", "yes", "on"]
)
def test_booleano_cuando_el_valor_es_afirmativo_es_verdadero(valor):
    assert texto.booleano(valor) is True


@pytest.mark.parametrize(
    "valor", [False, None, "", "   ", 0, "0", "false", "FALSE", "no", "off", "2", "otro", []]
)
def test_booleano_cuando_el_valor_no_es_afirmativo_es_falso(valor):
    assert texto.booleano(valor) is False
