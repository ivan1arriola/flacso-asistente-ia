"""Cada respuesta del catálogo: con estos datos, este texto y estas opciones. Sin red."""

from datetime import date

import pytest

from helpers import (
    CORREO,
    RepoEventos,
    RepoInstitucional,
    RepoProgramas,
    ScriptLLM,
    armar,
    con_foco,
    convenio,
    convocatoria,
    elegir,
    evento,
    mensaje,
    oferta,
    pregunta,
    resumen,
    seminario,
)

from asistente.domain.conversacion import Etapa
from asistente.domain.programas import Categoria, Foco

CLIMA = [
    resumen(10, "Especialización en Género, Cambio Climático y Desastres", "especializacion"),
    resumen(11, "Aportes de Ecofeminismo al cambio climático y la gestión del riesgo", "seminario"),
    resumen(12, "Cambio Climático y Género", "seminario"),
    resumen(13, "Género y poder", "seminario"),
]


def _con_inscripcion_abierta(catalogo):
    """Todos los seminarios del catálogo con una convocatoria abierta: la lista no los separa."""
    return RepoProgramas(catalogo, convocatorias=[
        convocatoria(Categoria.SEMINARIO, p.id, date(2026, 11, 4)) for p in catalogo if p.tipo == "seminario"
    ])


async def _responder(llm_paso, programas=None, **repos):
    agente, store, registro = armar(ScriptLLM(llm_paso), programas, **repos)
    return await agente.responder(mensaje("consulta")), store


# --- buscar_programas ------------------------------------------------------------------------


async def test_con_varios_tipos_pregunta_cual_con_la_cantidad_y_no_lista():
    r, _ = await _responder(elegir("buscar_programas", consulta="cambio climatico"), _con_inscripcion_abierta(CLIMA))
    assert r.texto == "Encontramos propuestas de más de un tipo. ¿Cuál le interesa?"
    assert [o.titulo for o in r.opciones] == ["Especializaciones (1)", "Seminarios (2 abiertos)"]
    assert [o.corto for o in r.opciones] == ["Especializaciones", "Seminarios"]
    assert [o.valor for o in r.opciones] == [
        "Me interesan las especializaciones",
        "Me interesan los seminarios",
    ]


async def test_sin_consulta_ni_tipo_pregunta_que_tipo_busca():
    r, _ = await _responder(elegir("buscar_programas"), RepoProgramas(CLIMA))
    assert r.texto == "¿Qué tipo de propuesta le interesa?"


async def test_con_el_tipo_elegido_lista_solo_ese_tipo_con_el_tipo_como_detalle():
    r, _ = await _responder(elegir("buscar_programas", consulta="cambio climatico", tipo="seminario"),
                            _con_inscripcion_abierta(CLIMA))
    assert r.texto == "Encontramos 2 seminarios sobre «cambio climatico». Elija una opción para ver su información:"
    assert [o.detalle for o in r.opciones] == ["Seminario", "Seminario"]
    assert all(not o.es_enlace for o in r.opciones)  # los enlaces llegan con la ficha
    assert "https://" not in r.texto


async def test_las_opciones_traen_el_titulo_completo_para_que_tocar_una_la_identifique():
    r, _ = await _responder(elegir("buscar_programas", consulta="poder"), _con_inscripcion_abierta(CLIMA))
    (opcion,) = r.opciones
    assert opcion.texto_al_elegir == "Quiero ver la información de «Género y poder»"


async def test_sin_coincidencias_ofrece_inscripciones():
    r, _ = await _responder(elegir("buscar_programas", consulta="astronomía"), RepoProgramas(CLIMA))
    assert r.texto.startswith("No encontramos propuestas sobre «astronomía».")
    assert [o.titulo for o in r.opciones] == ["Escribir a Inscripciones"]


async def test_mas_de_diez_resultados_muestra_diez_y_lo_aclara():
    catalogo = [resumen(i, f"Seminario {i}", "seminario") for i in range(1, 16)]
    r, _ = await _responder(elegir("buscar_programas", tipo="seminario"), _con_inscripcion_abierta(catalogo))
    assert len(r.opciones) == 10
    assert "Mostramos los primeros 10." in r.texto


# Los seminarios son muchos y casi todos cerrados: primero los abiertos, los cerrados detrás de un botón.

SEMINARIOS = [resumen(i, f"Seminario {i}", "seminario") for i in range(1, 16)]


def _uno_abierto():
    return RepoProgramas(SEMINARIOS, convocatorias=[
        convocatoria(Categoria.SEMINARIO, 3, date(2026, 11, 4)),
        convocatoria(Categoria.SEMINARIO, 4, date(2026, 11, 4), abierta=False),
        convocatoria(Categoria.SEMINARIO, 5, date(2026, 11, 4), estado="cancelada"),
    ])


async def test_la_lista_de_seminarios_muestra_solo_los_abiertos_y_un_boton_para_los_cerrados():
    r, _ = await _responder(elegir("buscar_programas", tipo="seminario"), _uno_abierto())
    assert r.texto == "Este seminario tiene la inscripción abierta. Elija una opción para ver su información:"
    assert [o.titulo for o in r.opciones] == ["Seminario 3", "Con inscripción cerrada (14)"]
    boton = r.opciones[-1]
    assert (boton.plantilla, boton.parametros["solo_cerradas"], boton.parametros["tipo"]) == (
        "buscar_programas", True, "seminario")


async def test_el_boton_de_cerrados_lista_los_que_tienen_la_inscripcion_cerrada():
    r, _ = await _responder(elegir("buscar_programas", tipo="seminario", solo_cerradas=True), _uno_abierto())
    assert r.texto == ("Estos 14 seminarios tienen la inscripción cerrada por ahora. "
                       "Elija una opción para ver su información: Mostramos los primeros 10.")
    assert "Seminario 3" not in [o.titulo for o in r.opciones] and len(r.opciones) == 10


async def test_si_ningun_seminario_esta_abierto_lo_dice_y_ofrece_ver_los_cerrados():
    r, _ = await _responder(elegir("buscar_programas", consulta="seminario 1", tipo="seminario"), RepoProgramas(SEMINARIOS))
    assert r.texto.startswith("Por ahora ningún seminario sobre «seminario 1» tiene la inscripción abierta.")
    assert [o.corto for o in r.opciones] == ["Inscripción cerrada"]


async def test_varios_seminarios_abiertos_se_listan_en_plural():
    repo = RepoProgramas(SEMINARIOS[:3], convocatorias=[
        convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 4)), convocatoria(Categoria.SEMINARIO, 2, date(2026, 11, 4)),
    ])
    r, _ = await _responder(elegir("buscar_programas", tipo="seminario"), repo)
    assert r.texto.startswith("Estos 2 seminarios tienen la inscripción abierta.")
    assert [o.titulo for o in r.opciones] == ["Seminario 1", "Seminario 2", "Con inscripción cerrada (1)"]


async def test_un_solo_seminario_cerrado_se_lista_en_singular():
    repo = RepoProgramas(SEMINARIOS[:2], convocatorias=[convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 4))])
    r, _ = await _responder(elegir("buscar_programas", tipo="seminario", solo_cerradas=True), repo)
    assert r.texto.startswith("Este seminario tiene la inscripción cerrada por ahora.")


async def test_si_no_se_pueden_leer_las_convocatorias_lista_todos_los_seminarios():
    class SinConvocatorias(RepoProgramas):
        async def convocatorias(self):
            raise RuntimeError("sitio caído")

    r, _ = await _responder(elegir("buscar_programas", tipo="seminario"), SinConvocatorias(SEMINARIOS[:2]))
    assert r.texto.startswith("Encontramos 2 seminarios")


async def test_el_boton_de_seminarios_cuenta_los_abiertos():
    repo = RepoProgramas(CLIMA, convocatorias=[convocatoria(Categoria.SEMINARIO, 12, date(2026, 11, 4))])
    r, _ = await _responder(elegir("buscar_programas", consulta="cambio climatico"), repo)
    assert [o.titulo for o in r.opciones] == ["Especializaciones (1)", "Seminarios (1 abierto)"]


async def test_el_boton_de_seminarios_sin_abiertos_dice_cero_abiertos():
    r, _ = await _responder(elegir("buscar_programas", consulta="cambio climatico"), RepoProgramas(CLIMA))
    assert [o.titulo for o in r.opciones] == ["Especializaciones (1)", "Seminarios (0 abiertos)"]


async def test_si_no_se_pueden_leer_las_convocatorias_el_boton_cuenta_todos():
    class SinConvocatorias(RepoProgramas):
        async def convocatorias(self):
            raise RuntimeError("sitio caído")

    r, _ = await _responder(elegir("buscar_programas", consulta="cambio climatico"), SinConvocatorias(CLIMA))
    assert [o.titulo for o in r.opciones] == ["Especializaciones (1)", "Seminarios (2)"]


# --- proximas_convocatorias ----------------------------------------------------------------------


def _repo_fechas():
    catalogo = [resumen(1, "Seminario A", "seminario"), resumen(2, "Seminario B", "seminario"), resumen(7, "Maestría C", "maestria")]
    return RepoProgramas(
        catalogo,
        convocatorias=[
            convocatoria(Categoria.SEMINARIO, 2, date(2026, 11, 20)),
            convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 4)),
            convocatoria(Categoria.OFERTA, 7, date(2026, 12, 2)),
            convocatoria(Categoria.SEMINARIO, 1, date(2026, 11, 5), estado="cancelada"),
        ],
    )


async def test_lista_lo_que_empieza_en_el_periodo_ordenado_por_fecha():
    r, _ = await _responder(
        elegir("proximas_convocatorias", desde="2026-11-01", hasta="2026-11-30", tipo="seminario"), _repo_fechas()
    )
    assert r.texto == (
        "Seminarios que comienzan entre el 01/11/2026 y el 30/11/2026. "
        "Elija una opción para ver su información:"
    )
    assert [(o.titulo, o.detalle) for o in r.opciones] == [
        ("Seminario A", "Empieza el 04/11/2026"),
        ("Seminario B", "Empieza el 20/11/2026"),
    ]  # la edición cancelada no aparece


async def test_desde_hoy_dice_proximamente_y_no_escribe_la_fecha_de_hoy():
    # HOY es 01/11/2026: escribirla suena a que las propuestas empiezan hoy.
    r, _ = await _responder(elegir("proximas_convocatorias", desde="2026-11-01", tipo="seminario"), _repo_fechas())
    assert r.texto == "Próximos comienzos. Elija una opción para ver su información:"
    assert [o.detalle for o in r.opciones] == ["Empieza el 04/11/2026", "Empieza el 20/11/2026"]


async def test_una_fecha_de_inicio_que_no_es_hoy_se_conserva_en_el_texto():
    r, _ = await _responder(elegir("proximas_convocatorias", desde="2026-11-10", tipo="seminario"), _repo_fechas())
    assert r.texto.startswith("Seminarios que comienzan desde el 10/11/2026.")


async def test_si_hay_varios_tipos_en_el_periodo_los_lista():
    r, _ = await _responder(elegir("proximas_convocatorias", desde="2026-11-01", hasta="2026-12-31"), _repo_fechas())
    assert r.texto.startswith("Maestrías que comienzan entre el 01/11/2026 y el 31/12/2026.")
    assert [o.titulo for o in r.opciones] == ["Maestría C", "Seminarios (2)"]


async def test_sin_nada_en_el_periodo_lo_dice():
    r, _ = await _responder(elegir("proximas_convocatorias", desde="2027-06-01", hasta="2027-06-30", tipo="seminario"), _repo_fechas())
    assert r.texto == "No hay propuestas con inicio previsto entre el 01/06/2027 y el 30/06/2027."


async def test_una_fecha_mal_escrita_no_rompe():
    r, _ = await _responder(elegir("proximas_convocatorias", desde="noviembre"), _repo_fechas())
    assert r.texto.startswith("No pudimos interpretar las fechas.")


# --- ficha_programa --------------------------------------------------------------------------------


def _repo_ficha(abierta=True):
    return RepoProgramas(
        [resumen(7, "Maestría en Género", "maestria", "https://flacso.edu.uy/m/"), resumen(8, "Diploma en Género", "diploma")],
        ofertas=[
            oferta(7, "Maestría en Género", "maestria", abierta, url="https://flacso.edu.uy/m/"),
            oferta(8, "Diploma en Género", "diploma", reconocido_mec=False, requisitos_ingreso=""),
        ],
    )


async def test_la_ficha_general_resume_el_programa_y_ofrece_enlaces_y_pedir_informacion():
    r, store = await _responder(elegir("ficha_programa", programa="Maestría en Género"), _repo_ficha())
    assert r.texto == (
        "Maestría en Género\nMaestría\n\nPresentación del programa.\n\n"
        "Duración: 24 meses · Carga horaria: 600 horas · Créditos: 60\n\nModalidad: Virtual\n\n"
        "Cohorte III, inicio el 07/04/2027\n\nLa preinscripción está abierta."
    )
    assert [(o.titulo, o.es_enlace) for o in r.opciones] == [
        ("Ver web del posgrado", True), ("Preinscribirme", True), ("Pedir información", False),
    ]
    sesion = await store.load("consola:u1")
    assert sesion.estado.foco.nombre == "Maestría en Género" and sesion.estado.etapa is Etapa.EN_PROGRAMA


async def test_sin_preinscripcion_abierta_no_hay_boton_de_preinscribirse():
    r, _ = await _responder(elegir("ficha_programa", programa="Maestría en Género"), _repo_ficha(abierta=False))
    assert [o.titulo for o in r.opciones] == ["Ver web del posgrado", "Pedir información"]
    assert "La preinscripción está cerrada." in r.texto


async def test_se_responde_solo_el_aspecto_pedido():
    r, _ = await _responder(elegir("ficha_programa", programa="Maestría en Género", aspecto="requisitos"), _repo_ficha())
    assert r.texto == "Maestría en Género\n\nRequisitos de ingreso:\nTítulo universitario."
    r, _ = await _responder(elegir("ficha_programa", programa="Maestría en Género", aspecto="modalidad"), _repo_ficha())
    assert r.texto == "Maestría en Género\n\nModalidad: Virtual"
    r, _ = await _responder(elegir("ficha_programa", programa="Maestría en Género", aspecto="reconocimiento"), _repo_ficha())
    assert r.texto == "Maestría en Género\n\nEs una propuesta reconocida por el MEC."


async def test_un_dato_que_no_esta_publicado_se_dice_y_se_da_el_contacto():
    r, _ = await _responder(elegir("ficha_programa", programa="Diploma en Género", aspecto="requisitos"), _repo_ficha())
    assert r.texto == (
        "No hay información publicada sobre los requisitos de «Diploma en Género». "
        "Para consultarlo, escriba a programa@flacso.edu.uy."
    )
    r, _ = await _responder(elegir("ficha_programa", programa="Diploma en Género", aspecto="reconocimiento"), _repo_ficha())
    assert "No hay información publicada sobre el reconocimiento" in r.texto  # no se afirma que NO esté reconocido


async def test_la_ficha_de_un_seminario():
    repo = RepoProgramas(
        [resumen(5, "Seminario de Ecofeminismo", "seminario")],
        seminarios=[seminario(5, "Seminario de Ecofeminismo", acredita_maestria=True)],
    )
    r, _ = await _responder(elegir("ficha_programa", programa="Ecofeminismo", aspecto="reconocimiento"), repo)
    assert r.texto == (
        "Seminario de Ecofeminismo\n\nSegún sus datos, puede acreditarse a una maestría. "
        "Que se reconozca depende de la maestría o el doctorado de destino."
    )


async def test_si_el_nombre_es_ambiguo_no_elige_por_aproximacion():
    r, _ = await _responder(elegir("ficha_programa", programa="género"), _repo_ficha())
    assert r.texto == "Encontramos propuestas de más de un tipo. ¿Cuál le interesa?"
    r, _ = await _responder(elegir("ficha_programa", programa="género", tipo="maestria"), _repo_ficha())
    assert r.texto.startswith("Maestría en Género")  # con el tipo, queda una sola


async def test_sin_nombre_usa_el_programa_en_foco_y_sin_foco_pregunta():
    agente, store, _ = armar(ScriptLLM(elegir("ficha_programa", aspecto="modalidad")), _repo_ficha())
    await con_foco(store, Foco(Categoria.OFERTA, 7, "Maestría en Género"))
    assert (await agente.reply(mensaje("¿y la modalidad?"))) == "Maestría en Género\n\nModalidad: Virtual"
    agente, _, _ = armar(ScriptLLM(elegir("ficha_programa")), _repo_ficha())
    assert (await agente.reply(mensaje("contame más"))).startswith("¿De qué programa desea información?")


async def test_un_programa_que_no_esta_publicado_se_dice():
    repo = RepoProgramas([resumen(9, "Maestría fantasma", "maestria")])  # figura en el catálogo, sin ficha
    r, _ = await _responder(elegir("ficha_programa", programa="fantasma"), repo)
    assert r.texto.startswith("No encontramos ese programa publicado.")


@pytest.fixture
def catalogo_auditoria():
    infancias = "Diploma en Infancias, Derechos y Políticas públicas"
    ia = "Diploma en IA y Prácticas de Enseñanza"
    return RepoProgramas(
        [resumen(21, infancias, "diploma"), resumen(22, ia, "diploma")],
        ofertas=[oferta(21, infancias, "diploma"), oferta(22, ia, "diploma")],
    )


async def test_costos_de_infancias_permite_elegir_el_diploma_si_la_persona_dice_diplomado(catalogo_auditoria):
    agente, store, registro = armar(ScriptLLM(elegir(
        "pedir_informacion", programa="diplomado en políticas públicas para las infancias",
        tipo="diplomado",
    )), catalogo_auditoria)
    r = await agente.responder(mensaje(
        "El diplomado en políticas públicas para las infancias. ¿Es gratuito? ¿Cuál es el costo? Soy de Ecuador"
    ))
    assert r.texto.startswith("¿Se refiere")
    assert [o.titulo for o in r.opciones] == ["Diploma en Infancias, Derechos y Políticas públicas"]
    r = await agente.responder(mensaje("1"))
    assert r.texto.startswith("Para enviarle por correo la carta de «Diploma en Infancias, Derechos y Políticas públicas»")
    pedido = (await store.load("consola:u1")).estado.informacion
    assert not registro.consultas


async def test_diploma_de_ia_en_la_ensenanza_identifica_el_programa_y_da_sus_fechas(catalogo_auditoria):
    agente, _, _ = armar(ScriptLLM(elegir(
        "ficha_programa", programa="IA en la enseñanza", tipo="diploma", aspecto="fechas",
    )), catalogo_auditoria)
    r = await agente.responder(mensaje("Diploma de IA en la enseñanza que inicia en abril de 2027"))
    assert r.texto.startswith("Diploma en IA y Prácticas de Enseñanza\n\n")
    assert "07/04/2027" in r.texto


@pytest.mark.parametrize("con_programa", [False, True])
async def test_presencialidad_sin_faq_usa_el_foco_o_deriva(catalogo_auditoria, con_programa):
    agente, store, _ = armar(ScriptLLM(elegir(
        "preguntas_frecuentes", consulta="consulta sobre la presencialidad",
    )), catalogo_auditoria, correo=CORREO)
    if con_programa:
        await con_foco(store, Foco(Categoria.OFERTA, 22, "Diploma en IA y Prácticas de Enseñanza"))
    r = await agente.responder(mensaje("consulta sobre la presencialidad"))
    if con_programa:
        assert r.texto == "Diploma en IA y Prácticas de Enseñanza\n\nModalidad: Virtual"
    else:
        assert CORREO in r.texto
        assert [o.titulo for o in r.opciones] == ["Pedir información"]
        assert (await store.load("consola:u1")).estado.etapa is Etapa.DERIVADO


@pytest.mark.parametrize("con_programa", [False, True])
async def test_archivistica_es_la_formacion_previa_y_la_ficha_necesita_un_programa(catalogo_auditoria, con_programa):
    agente, store, _ = armar(ScriptLLM(elegir(
        "ficha_programa", aspecto="requisitos",
    )), catalogo_auditoria)
    if con_programa:
        await con_foco(store, Foco(Categoria.OFERTA, 22, "Diploma en IA y Prácticas de Enseñanza"))
    r = await agente.responder(mensaje("mi formación en archivística, ¿puedo cursar la diplomatura?"))
    if con_programa:
        assert r.texto == "Diploma en IA y Prácticas de Enseñanza\n\nRequisitos de ingreso:\nTítulo universitario."
    else:
        assert r.texto.startswith("¿De qué programa desea información?")


async def test_ficha_con_empate_aproximado_ofrece_hasta_tres_programas():
    repo = RepoProgramas([
        resumen(i, f"Diploma en Políticas Educativas {i}", "diploma") for i in range(1, 5)
    ])
    r, _ = await _responder(elegir("ficha_programa", programa="diplomatura de políticas y educación"), repo)
    assert r.texto.startswith("¿Se refiere a")
    assert [o.titulo for o in r.opciones] == [f"Diploma en Políticas Educativas {i}" for i in range(1, 4)]


async def test_busqueda_con_ganador_aproximado_avisa_del_otro_tipo_y_pide_confirmacion(catalogo_auditoria):
    r, _ = await _responder(elegir(
        "buscar_programas", consulta="derecho de las infancias", tipo="diplomado",
    ), catalogo_auditoria)
    assert r.texto == "La búsqueda encontró propuestas de otro tipo. ¿Se refiere a alguna de estas propuestas?"
    assert [o.titulo for o in r.opciones] == ["Diploma en Infancias, Derechos y Políticas públicas"]


async def test_sin_coincidencias_fuertes_ofrece_hasta_tres_parciales_e_inscripciones():
    repo = RepoProgramas([
        resumen(i, f"Diploma en Arte {i}", "diploma") for i in range(1, 5)
    ])
    r, _ = await _responder(elegir("buscar_programas", consulta="arte textil"), repo)
    assert r.texto.startswith("No encontramos propuestas sobre «arte textil».")
    assert [o.titulo for o in r.opciones] == [
        *(f"Diploma en Arte {i}" for i in range(1, 4)), "Escribir a Inscripciones",
    ]


# --- eventos, preguntas frecuentes, convenios y contacto ------------------------------------------


async def test_eventos():
    r, _ = await _responder(elegir("eventos"), eventos=RepoEventos([evento("Charla sobre género")]))
    assert r.texto == (
        "Próximos eventos:\n\n- Charla sobre género\n  12/11/2026 18:30 · Virtual\n  https://flacso.edu.uy/e/"
        "\n\nPara inscribirse, ingrese a la página del evento y use el botón «Inscribirme»."
    )
    assert [(o.titulo, o.url) for o in r.opciones] == [("Charla sobre género", "https://flacso.edu.uy/e/")]
    r, _ = await _responder(elegir("eventos", consulta="clima"), eventos=RepoEventos())
    assert r.texto == "No hay eventos próximos publicados sobre «clima»."


async def test_preguntas_frecuentes_responde_con_la_del_sitio_y_ofrece_las_parecidas():
    faq = RepoInstitucional(
        preguntas=[
            pregunta(1, "¿Cómo obtengo mi certificado?", "Se emite al finalizar el curso."),
            pregunta(2, "¿Dónde veo mis certificados anteriores?", "En la plataforma."),
        ]
    )
    r, _ = await _responder(elegir("preguntas_frecuentes", consulta="certificado"), institucional=faq)
    assert r.texto == "¿Cómo obtengo mi certificado?\n\nSe emite al finalizar el curso."
    assert [o.titulo for o in r.opciones] == ["¿Dónde veo mis certificados anteriores?"]
    r, _ = await _responder(elegir("preguntas_frecuentes", consulta="astronomía"), institucional=faq)
    assert r.texto.startswith("No encontramos una respuesta a esa consulta")


@pytest.mark.parametrize("importe", ["$ 1.200", "USD 1200", "U$S 1200", "1200 pesos",
                                     "Arancel para residentes: 1200", "Matrícula: 1200", "Cuota: 1200"])
async def test_ficha_y_faq_derivan_los_importes_al_pedido_por_correo(importe):
    nombre = "Diploma en Docencia"
    repo = RepoProgramas([resumen(1, nombre, "diploma")],
                         [oferta(1, nombre, "diploma", presentacion=f"Docencia. {importe}.")])
    faq = RepoInstitucional(preguntas=[pregunta(1, "¿Cómo se aplican las becas?", importe)])
    agente, _, _ = armar(ScriptLLM(elegir("preguntas_frecuentes", consulta="becas")), repo, institucional=faq)
    ficha = await agente.abrir(mensaje("Publicación compartida"), "ficha_programa", {"programa": nombre})
    respuesta_faq = await agente.responder(mensaje("¿Hay becas?"))
    for respuesta in (ficha, respuesta_faq):
        assert "1200" not in respuesta.texto and "1.200" not in respuesta.texto
        assert "por correo" in respuesta.texto
        assert any(o.plantilla == "pedir_informacion" for o in respuesta.opciones)
    assert "necesitamos estos datos" in await agente.reply(mensaje(respuesta_faq.opciones[0].texto_al_elegir))


async def test_requisitos_con_matricula_sin_importe_no_se_censuran():
    nombre = "Diploma en Docencia"
    requisitos = "1. Título de grado de 4 años. 2. Abonar la matrícula antes del inicio."
    repo = RepoProgramas(
        [resumen(1, nombre, "diploma")],
        [oferta(1, nombre, "diploma", requisitos_ingreso=requisitos)],
    )
    r, _ = await _responder(elegir("ficha_programa", programa=nombre, aspecto="requisitos"), repo)
    assert requisitos in r.texto
    assert "aranceles por correo" not in r.texto


async def test_censura_de_arancel_quita_solo_la_oracion_con_importe():
    nombre = "Diploma en Docencia"
    presentacion = "Formación en docencia universitaria. El arancel es de USD 1200. Cursada virtual."
    repo = RepoProgramas(
        [resumen(1, nombre, "diploma")],
        [oferta(1, nombre, "diploma", presentacion=presentacion)],
    )
    faq = RepoInstitucional(preguntas=[
        pregunta(1, "¿Cómo se aplican las becas?", "Las becas cubren parte del cursado. La cuota es de $ 5.000."),
    ])
    agente, _, _ = armar(ScriptLLM(elegir("preguntas_frecuentes", consulta="becas")), repo, institucional=faq)
    ficha = await agente.abrir(mensaje("Consulta"), "ficha_programa", {"programa": nombre})
    respuesta_faq = await agente.responder(mensaje("¿Hay becas?"))

    assert "Formación en docencia universitaria." in ficha.texto
    assert "Cursada virtual." in ficha.texto
    assert "1200" not in ficha.texto
    assert "por correo" in ficha.texto

    assert "Las becas cubren parte del cursado." in respuesta_faq.texto
    assert "5.000" not in respuesta_faq.texto
    assert "por correo" in respuesta_faq.texto
    assert any(o.plantilla == "pedir_informacion" for o in respuesta_faq.opciones)


@pytest.mark.parametrize("bloque", [
    "Arancel 2026:\nInscripción: 5.000\nCuota mensual: 9.000",
    "Arancel vigente:\n12.500",
])
async def test_censura_de_arancel_quita_parrafo_con_rotulo_e_importe_en_lineas_separadas(bloque):
    from asistente.application.respuestas import vistas

    nombre = "Diploma en Docencia"
    presentacion = f"Formación en docencia.\n\n{bloque}\n\nLa matrícula para la cohorte 2026 está abierta."
    repo = RepoProgramas(
        [resumen(1, nombre, "diploma")],
        [oferta(1, nombre, "diploma", presentacion=presentacion)],
    )
    ficha, _ = await _responder(elegir("ficha_programa", programa=nombre), repo)
    assert "Formación en docencia." in ficha.texto
    assert "La matrícula para la cohorte 2026 está abierta." in ficha.texto
    assert "5.000" not in ficha.texto
    assert "9.000" not in ficha.texto
    assert "12.500" not in ficha.texto
    assert "Inscripción:" not in ficha.texto
    assert "por correo" in ficha.texto
    assert vistas._contenido_publicado("La matrícula para la cohorte 2026 está abierta.") == (
        "La matrícula para la cohorte 2026 está abierta."
    )


async def test_resumen_historial_incluye_titulos_mostrados_y_respeta_tope():
    eventos = RepoEventos([
        evento("Charla sobre género y políticas públicas"),
        evento("Seminario abierto de educación y tecnología"),
        evento("Conversatorio regional sobre infancias y derechos"),
    ])
    _, store = await _responder(elegir("eventos"), eventos=eventos)
    resumen_eventos = (await store.load("consola:u1")).history[-1].text
    assert resumen_eventos.startswith("(eventos mostrados: ")
    assert "Charla sobre género y políticas públicas" in resumen_eventos
    assert "Seminario abierto de educación y tecnología" in resumen_eventos
    assert len(resumen_eventos) <= 200

    convenios = RepoInstitucional(
        convenios=[convenio(i, f"Institución Asociada Número {i}") for i in range(1, 16)]
    )
    _, store_conv = await _responder(elegir("convenios"), institucional=convenios)
    resumen_conv = (await store_conv.load("consola:u1")).history[-1].text
    assert "Institución Asociada Número 1" in resumen_conv
    assert len(resumen_conv) <= 200

    _, store_ficha = await _responder(elegir("ficha_programa", programa="Maestría en Género"), _repo_ficha(abierta=False))
    resumen_ficha = (await store_ficha.load("consola:u1")).history[-1].text
    assert "Maestría en Género" in resumen_ficha
    assert "inscripción cerrada" in resumen_ficha
    assert len(resumen_ficha) <= 200


async def test_convenios_nunca_afirma_que_la_persona_califica():
    inst = RepoInstitucional(convenios=[convenio(1, "ANEP", "Convenio marco.", "https://x.org/anep"), convenio(2, "INAU")])
    r, _ = await _responder(elegir("convenios", institucion="ANEP"), institucional=inst)
    assert r.texto == (
        "Existe convenio con:\n\n- ANEP\n  Convenio marco.\n  https://x.org/anep\n\n"
        "Las condiciones y el alcance de cada convenio se confirman con Inscripciones: escriba a Inscripciones."
    )
    r, _ = await _responder(elegir("convenios"), institucional=inst)
    assert r.texto.startswith("Contamos con convenios con 2 instituciones.")
    r, _ = await _responder(elegir("convenios", institucion="Universidad X"), institucional=inst)
    assert r.texto.startswith("No encontramos un convenio con «Universidad X».")


async def test_contacto_del_programa_o_general():
    repo = _repo_ficha()
    agente, store, _ = armar(ScriptLLM(elegir("contacto", programa="Maestría en Género"), elegir("contacto")), repo, correo=CORREO)
    assert await agente.reply(mensaje("¿a quién escribo por la maestría?")) == (
        "Para consultas sobre «Maestría en Género» puede escribir a programa@flacso.edu.uy."
    )
    assert await agente.reply(mensaje("quiero hablar con una persona")) == f"Puede escribirnos a {CORREO}."
    agente, store, _ = armar(ScriptLLM(elegir("contacto", institucional=True)), repo, correo=CORREO)
    await con_foco(store, Foco(Categoria.OFERTA, 7, "Maestría en Género"))
    assert await agente.reply(mensaje("Quiero el correo de Inscripciones")) == f"Puede escribirnos a {CORREO}."
    sin_correo, _, _ = armar(ScriptLLM(elegir("contacto")), RepoProgramas())
    assert await sin_correo.reply(mensaje("contacto")) == "No tenemos un correo de contacto disponible en este momento."
    assert (await store.load("consola:u1")).estado.etapa is Etapa.DERIVADO


async def test_fuera_de_alcance_explica_que_se_puede_consultar():
    r, _ = await _responder(elegir("fuera_de_alcance"))
    assert r.texto.startswith("Solo podemos ayudarle con consultas sobre FLACSO Uruguay")
    assert r.opciones


# --- Las cohortes se numeran en romanos -------------------------------------------------------------


@pytest.mark.parametrize("numero,romano", [
    (1, "I"), (4, "IV"), (6, "VI"), (9, "IX"), (14, "XIV"), (19, "XIX"), (40, "XL"), (49, "XLIX"),
    (90, "XC"), (1994, "MCMXCIV"), (3999, "MMMCMXCIX"),
])
def test_los_numeros_de_cohorte_van_en_romanos(numero, romano):
    from asistente.domain.programas import a_romano

    assert a_romano(numero) == romano


@pytest.mark.parametrize("numero", [0, -2, 4000])
def test_un_numero_sin_romano_valido_se_deja_como_esta(numero):
    from asistente.domain.programas import a_romano

    assert a_romano(numero) == str(numero)


async def test_la_ficha_dice_cohorte_en_romano():
    from helpers import cohorte

    repo = RepoProgramas(
        [resumen(7, "Maestría en Género", "maestria", "https://flacso.edu.uy/m/")],
        ofertas=[oferta(7, "Maestría en Género", "maestria", True, url="https://flacso.edu.uy/m/",
                        cohortes=(cohorte(numero=6),))],
    )
    r, _ = await _responder(elegir("ficha_programa", programa="Maestría en Género"), repo)
    assert "Cohorte VI, inicio el 07/04/2027" in r.texto and "Cohorte 6" not in r.texto

async def test_proximas_lista_las_ofertas_y_deja_los_seminarios_detras_de_un_boton():
    repo = RepoProgramas(
        [resumen(1, 'Seminario reciente', 'seminario'), resumen(2, 'Maestría próxima', 'maestria'),
         resumen(3, 'Seminario antiguo', 'seminario')],
        convocatorias=[convocatoria(Categoria.SEMINARIO, 1, date(2026, 10, 25)),
                       convocatoria(Categoria.OFERTA, 2, date(2026, 11, 5)),
                       convocatoria(Categoria.SEMINARIO, 3, date(2026, 10, 24))])
    r, _ = await _responder(elegir('proximas_convocatorias'), repo)
    assert r.texto.startswith('Próximos comienzos.')
    assert [o.titulo for o in r.opciones] == ['Maestría próxima', 'Seminarios (1)']
    assert 'Empieza' in r.opciones[0].detalle
    ver = r.opciones[1]
    assert (ver.corto, ver.plantilla) == ('Seminarios', 'proximas_convocatorias')
    assert ver.parametros == {'desde': '', 'hasta': '', 'tipo': 'seminario'}
    assert 'tipo de propuesta' not in r.texto


async def test_proximas_con_solo_seminarios_los_lista_normalmente():
    repo = RepoProgramas(
        [resumen(1, 'Seminario reciente', 'seminario')],
        convocatorias=[convocatoria(Categoria.SEMINARIO, 1, date(2026, 10, 25))])
    r, _ = await _responder(elegir('proximas_convocatorias'), repo)
    assert [o.titulo for o in r.opciones] == ['Seminario reciente']
    assert 'Comenzó' in r.opciones[0].detalle


async def test_si_modelo_busca_tipos_ante_pregunta_general_de_que_abre_pronto():
    agente, _, _ = armar(ScriptLLM(elegir('buscar_programas')), _repo_fechas())
    r = await agente.responder(mensaje('¿Qué posgrados abren pronto?'))
    assert 'tipo de propuesta' not in r.texto
    assert [o.titulo for o in r.opciones] == ['Maestría C', 'Seminarios (2)']

async def test_pregunta_habre_pronto_sin_llamada_al_modelo():
    agente, _, _ = armar(ScriptLLM(), _repo_fechas())
    r = await agente.responder(mensaje('que habre pronto?'))
    assert [o.titulo for o in r.opciones] == ['Maestría C', 'Seminarios (2)']


# --- Niveles que FLACSO Uruguay no ofrece ------------------------------------------------------

EDUCACION = [
    resumen(20, "Maestría en Educación, Sociedad y Política", "maestria"),
    resumen(21, "Educación y territorio", "seminario"),
    resumen(22, "Maestría en Género", "maestria"),
]


@pytest.mark.parametrize("consulta", ["licenciaturas", "Tienen licenciaturas ?", "carreras de grado", "tecnicatura"])
async def test_licenciaturas_dice_que_solo_hay_posgrados_y_ofrece_verlos(consulta):
    r, _ = await _responder(elegir("buscar_programas", consulta=consulta), RepoProgramas(EDUCACION))
    assert r.texto.startswith("FLACSO Uruguay ofrece solo posgrados")
    assert "licenciaturas" in r.texto and "Escribir" not in r.texto
    assert [o.titulo for o in r.opciones] == ["Ver posgrados"]


@pytest.mark.parametrize("consulta", ["doctorados", "¿Tienen doctorado?", "PhD"])
async def test_doctorados_dice_que_hoy_no_se_ofrecen(consulta):
    r, _ = await _responder(elegir("buscar_programas", consulta=consulta, tipo="maestria"), RepoProgramas(EDUCACION))
    assert r.texto.startswith("FLACSO Uruguay actualmente no ofrece doctorados.")
    assert [o.titulo for o in r.opciones] == ["Ver posgrados"]


async def test_doctorado_con_tema_ofrece_los_posgrados_del_tema_sin_seminarios():
    r, _ = await _responder(elegir("buscar_programas", consulta="doctorado en educación"), RepoProgramas(EDUCACION))
    assert r.texto.startswith("FLACSO Uruguay actualmente no ofrece doctorados.")
    assert [o.titulo for o in r.opciones] == ["Maestría en Educación, Sociedad y Política"]


@pytest.mark.parametrize("consulta", ["título de grado", "requisitos de grado"])
async def test_el_titulo_de_grado_como_requisito_no_dispara_la_respuesta(consulta):
    r, _ = await _responder(elegir("buscar_programas", consulta=consulta), RepoProgramas(EDUCACION))
    assert not r.texto.startswith("FLACSO Uruguay")


async def test_seminarios_que_acreditan_para_doctorado_siguen_la_busqueda_normal():
    r, _ = await _responder(elegir("buscar_programas", consulta="doctorado", tipo="seminario"), RepoProgramas(EDUCACION))
    assert not r.texto.startswith("FLACSO Uruguay")
