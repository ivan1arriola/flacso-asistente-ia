"""Formato para mensajes directos: texto plano y largo máximo."""

from asistente.application.formato import a_texto_plano, dividir_mensajes


def test_los_enlaces_markdown_pasan_a_url_visible():
    assert a_texto_plano("[agenda](https://x.org/a)") == "agenda: https://x.org/a"
    assert a_texto_plano("Mirá [la agenda](https://x.org/a).") == "Mirá la agenda: https://x.org/a."
    assert a_texto_plano("[https://x.org/a](https://x.org/a)") == "https://x.org/a"


def test_quita_negritas_titulos_y_vinetas_con_asterisco():
    texto = "## Seminarios\n\n**Abren en noviembre:**\n* Uno\n* Dos con `código`"
    assert a_texto_plano(texto) == "Seminarios\n\nAbren en noviembre:\n- Uno\n- Dos con código"


def test_no_toca_un_texto_que_ya_es_plano():
    texto = "Hola, ¿cómo estás?\n- uno\n- dos\nhttps://flacso.edu.uy/a_b_c"
    assert a_texto_plano(texto) == texto


def test_un_mensaje_corto_no_se_divide():
    assert dividir_mensajes("hola", 1000) == ["hola"]


def test_divide_por_parrafos_sin_superar_el_limite():
    texto = "\n\n".join(f"Párrafo {i}: " + "palabra " * 20 for i in range(6))
    partes = dividir_mensajes(texto, 300)
    assert len(partes) > 1
    assert all(len(p) <= 300 for p in partes)
    assert " ".join(partes).split() == texto.split()  # no se pierde ni se corta nada


def test_un_parrafo_enorme_se_parte_por_oraciones_y_no_corta_enlaces():
    url = "https://flacso.edu.uy/formacion/diplomas/un-diploma-con-nombre-largo/"
    texto = ("Esta es una oración de relleno. " * 40) + f"Más info en {url} y listo."
    partes = dividir_mensajes(texto, 200)
    assert all(len(p) <= 200 for p in partes)
    assert any(url in p for p in partes)
