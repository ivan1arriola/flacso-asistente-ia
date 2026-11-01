"""Estrategias de presentación por canal: qué mensajes recibe cada medio."""

from asistente.application.presentacion import (
    Capacidades,
    MensajeBotones,
    MensajeLista,
    MensajeRespuestasRapidas,
    MensajeTexto,
    PresentadorConWidgets,
    PresentadorTexto,
    presentador_de,
)
from asistente.application.respuesta import Opcion, Respuesta

INSTAGRAM = presentador_de("instagram")
ENLACE = Opcion("Ver programa", url="https://flacso.edu.uy/p")


def _opciones(n: int) -> tuple[Opcion, ...]:
    return tuple(Opcion(f"Opción {i}", f"Quiero la {i}") for i in range(1, n + 1))


def test_sin_opciones_es_solo_texto():
    assert INSTAGRAM.presentar(Respuesta("Hola")) == [MensajeTexto("Hola")]


def test_hasta_tres_opciones_van_en_una_plantilla_de_botones_y_pueden_ser_enlaces():
    (m,) = INSTAGRAM.presentar(Respuesta("Elija", (ENLACE, *_opciones(2))))
    assert isinstance(m, MensajeBotones)
    assert [o.es_enlace for o in m.opciones] == [True, False, False]


def test_mas_de_tres_acciones_son_respuestas_rapidas_con_titulo_de_20_caracteres():
    largas = tuple(Opcion("Especialización en Género y Políticas Públicas", f"v{i}") for i in range(5))
    (m,) = INSTAGRAM.presentar(Respuesta("Elija", largas))
    assert isinstance(m, MensajeRespuestasRapidas)
    assert all(len(o.titulo) <= 20 for o in m.opciones)
    assert [o.valor for o in m.opciones] == [f"v{i}" for i in range(5)]  # lo que se envía no se recorta


def test_con_detalle_es_una_lista_con_titulos_completos_hasta_80():
    elementos = tuple(Opcion("Seminario " + "largo " * 20, f"v{i}", detalle="Empieza el 04/11") for i in range(12))
    (m,) = INSTAGRAM.presentar(Respuesta("Estos empiezan pronto", elementos))
    assert isinstance(m, MensajeLista)
    assert len(m.elementos) == 10  # tope del carrusel
    assert all(21 < len(e.titulo) <= 80 for e in m.elementos)


def test_las_respuestas_rapidas_no_abren_enlaces_asi_que_van_al_texto():
    (m,) = INSTAGRAM.presentar(Respuesta("Elija", (ENLACE, *_opciones(4))))
    assert isinstance(m, MensajeRespuestasRapidas)
    assert "Ver programa: https://flacso.edu.uy/p" in m.texto
    assert all(not o.es_enlace for o in m.opciones)


def test_un_medio_sin_botones_de_enlace_manda_la_url_en_el_texto():
    sin_enlaces = PresentadorConWidgets(Capacidades(max_caracteres=1000, botones=3))
    (m,) = sin_enlaces.presentar(Respuesta("Mirá", (ENLACE, Opcion("Precios", "Quiero precios"))))
    assert isinstance(m, MensajeBotones)
    assert [o.titulo for o in m.opciones] == ["Precios"]
    assert "Ver programa: https://flacso.edu.uy/p" in m.texto


def test_el_texto_largo_se_parte_y_las_opciones_van_en_el_ultimo_mensaje():
    texto = "\n\n".join(f"Párrafo {i}. " + "palabra " * 40 for i in range(6))
    mensajes = INSTAGRAM.presentar(Respuesta(texto, _opciones(2)))
    assert len(mensajes) > 1
    assert all(isinstance(m, MensajeTexto) for m in mensajes[:-1])
    assert isinstance(mensajes[-1], MensajeBotones)
    assert all(len(m.texto) <= 1000 for m in mensajes)


def test_si_el_texto_no_cabe_junto_a_los_botones_se_manda_aparte():
    texto = "palabra " * 100  # unos 800 caracteres: más que lo que admite una plantilla (640)
    mensajes = INSTAGRAM.presentar(Respuesta(texto.strip(), _opciones(2)))
    assert isinstance(mensajes[0], MensajeTexto) and isinstance(mensajes[-1], MensajeBotones)
    assert len(mensajes[-1].texto) <= 640


def test_un_medio_solo_texto_escribe_las_opciones_debajo():
    (m,) = presentador_de("texto").presentar(
        Respuesta("Elija", (*_opciones(2), ENLACE, Opcion("Seminario A", detalle="Empieza el 04/11")))
    )
    assert isinstance(m, MensajeTexto)
    assert "- Opción 1" in m.texto and "- Seminario A (Empieza el 04/11)" in m.texto
    assert "Ver programa: https://flacso.edu.uy/p" in m.texto


def test_un_canal_desconocido_recibe_solo_texto():
    assert isinstance(presentador_de("telegram"), PresentadorTexto)


def test_los_limites_son_propios_de_cada_canal():
    texto = "palabra " * 200  # 1600 caracteres
    assert len(presentador_de("instagram").presentar(Respuesta(texto.strip()))) == 2  # tope de 1000
    assert len(presentador_de("messenger").presentar(Respuesta(texto.strip()))) == 1  # tope de 2000


def test_enlaces_con_respuestas_rapidas_respetan_el_tope_y_el_widget_va_al_final():
    mensajes = INSTAGRAM.presentar(Respuesta("a" * 990, (ENLACE, *_opciones(4))))

    assert len(mensajes) > 1
    assert all(len(m.texto) <= 1000 for m in mensajes)
    assert all(isinstance(m, MensajeTexto) for m in mensajes[:-1])
    assert isinstance(mensajes[-1], MensajeRespuestasRapidas)
    assert len(mensajes[-1].opciones) == 4
    assert "Ver programa: https://flacso.edu.uy/p" in mensajes[-1].texto
    assert mensajes[0].texto == "a" * 990


def test_si_ninguna_forma_entra_las_opciones_en_texto_respetan_el_tope():
    mensajes = INSTAGRAM.presentar(Respuesta("a" * 990, (ENLACE, *_opciones(14))))

    assert len(mensajes) > 1
    assert all(len(m.texto) <= 1000 for m in mensajes)
    assert all(isinstance(m, MensajeTexto) for m in mensajes)
    assert "- Opción 14" in mensajes[-1].texto
    assert "Ver programa: https://flacso.edu.uy/p" in "\n".join(m.texto for m in mensajes)
    assert mensajes[0].texto == "a" * 990
