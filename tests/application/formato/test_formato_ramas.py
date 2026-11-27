"""Ramas de `dividir_mensajes` que los casos felices no recorren."""

from asistente.application.formato import dividir_mensajes


def test_dividir_mensajes_cuando_no_hay_separador_corta_por_largo_fijo():
    assert dividir_mensajes("a" * 25, 10) == ["a" * 10, "a" * 10, "a" * 5]


def test_dividir_mensajes_cuando_el_primer_parrafo_supera_el_limite_lo_subdivide():
    texto = ("palabra " * 6).strip() + "\n\ncorto"
    partes = dividir_mensajes(texto, 20)
    assert partes[-1] == "corto"
    assert all(len(p) <= 20 for p in partes)


def test_dividir_mensajes_cuando_el_ultimo_parrafo_supera_el_limite_no_deja_resto_vacio():
    texto = "corto\n\n" + ("palabra " * 6).strip()
    partes = dividir_mensajes(texto, 20)
    assert partes[0] == "corto" and all(p and len(p) <= 20 for p in partes)
