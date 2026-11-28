"""El proceso de pedir más información: la IA interpreta, el código valida, responde con textos fijos y registra."""

import asyncio
import json
from dataclasses import replace

import pytest
from helpers import (
    CORREO,
    DATOS,
    RegistroFalso,
    RepoProgramas,
    ScriptLLM,
    armar,
    con_foco,
    elegir,
    interpretar,
    mensaje,
    oferta,
    resumen,
    seminario,
    sesion_de,
)

from asistente.application.guardrails import Limits
from asistente.application.ports import Sesion
from asistente.application.respuestas import vistas
from asistente.domain.consulta_informacion import (
    NIVELES,
    NO_RESPONDE,
    NivelAcademico,
    DatosContacto,
    EtapaInformacion,
    ProcesoInformacion,
    aplicar,
)
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.storage.serialization import a_dict, desde_dict
from asistente.interfaces.atribucion import atribuir_respuesta, carta_con_utm

FOCO = Foco(Categoria.OFERTA, 17, "Maestría en Género")
OFERTA_ABIERTA = Foco(
    Categoria.OFERTA, 17, "Maestría en Género", "https://flacso.edu.uy/formacion/maestrias/genero/", True
)

PEDIR_DATOS = (
    "Para enviarle más información de «Maestría en Género» por correo (fechas, precios, etc.) "
    "necesitamos estos datos: nombre, apellido, correo electrónico, país de residencia, "
    "profesión (opcional), nivel académico. "
    "Puede enviarlos todos juntos en un mismo mensaje."
)
RESUMEN = (
    "Por favor, verifique sus datos:\n- Nombre: Lucía\n- Apellido: Pérez\n"
    "- Correo electrónico: lucia@example.org\n- País de residencia: Chile\n- Profesión: Psicóloga\n"
    "- Nivel académico: Título universitario\n\n"
    "¿Confirma el envío de más información de «Maestría en Género» a lucia@example.org?\n"
    "Al confirmar, acepta recibir información de FLACSO Uruguay sobre este programa."
)
REGISTRADA = (
    "Su consulta por «Maestría en Género» quedó registrada. Le enviaremos más información "
    "(fechas, precios, etc.) por correo a lucia@example.org. Si no la recibe, revise la carpeta "
    "de spam o escriba a Inscripciones."
)


async def _proceso(store, usuario="u1"):
    return (await sesion_de(store, usuario)).estado.informacion


# --- Empezar --------------------------------------------------------------------------------------


async def test_con_un_programa_en_foco_pide_los_datos_nombrandolo():
    agente, store, _ = armar(ScriptLLM(elegir("pedir_informacion")))
    await con_foco(store, FOCO)
    r = await agente.responder(mensaje("¿cuánto cuesta?"))
    assert r.texto == PEDIR_DATOS
    assert (await _proceso(store)).etapa is EtapaInformacion.RECOPILANDO


async def test_sin_programa_pregunta_de_cual():
    agente, store, _ = armar(ScriptLLM(elegir("pedir_informacion")))
    assert await agente.reply(mensaje("quiero saber el precio")) == (
        "¿De qué programa desea recibir más información (fechas, precios, etc.)? Indíquenos el nombre o el tema."
    )
    assert (await _proceso(store)).etapa is EtapaInformacion.ELIGIENDO_PROGRAMA


async def test_con_el_nombre_exacto_identifica_el_programa_y_pide_los_datos():
    repo = RepoProgramas(
        [resumen(17, "Maestría en Género", "maestria")], ofertas=[oferta(17, "Maestría en Género")]
    )
    agente, store, _ = armar(ScriptLLM(elegir("pedir_informacion", programa="Maestría en Género")), repo)
    assert await agente.reply(mensaje("precio de la maestría en género")) == PEDIR_DATOS
    sesion = await sesion_de(store)
    assert sesion.estado.foco.id == 17 and sesion.estado.informacion.programa.id == 17


async def test_una_coincidencia_aproximada_exige_elegir_antes_de_pedir_datos():
    nombre = "Diploma en Archivística"
    repo = RepoProgramas([resumen(17, nombre, "diploma")], [oferta(17, nombre, "diploma")])
    llm = ScriptLLM(elegir("pedir_informacion", programa="Archivística jurídica"))
    agente, store, registro = armar(llm, repo)
    respuesta = await agente.responder(mensaje("Precio de Archivística jurídica"))
    assert respuesta.texto.startswith("¿Se refiere")
    assert [o.titulo for o in respuesta.opciones] == [nombre]
    proceso = await _proceso(store)
    assert proceso.etapa is EtapaInformacion.ELIGIENDO_PROGRAMA and proceso.programa is None
    assert "necesitamos estos datos" not in respuesta.texto

    assert "necesitamos estos datos" in await agente.reply(mensaje("1"))
    assert (await _proceso(store)).programa.id == 17
    assert llm.cantidad == 1 and not registro.consultas


async def test_el_recorrido_de_cambio_climatico_pregunta_el_tipo_luego_elige_y_pide_los_datos():
    repo = RepoProgramas(
        [
            resumen(10, "Especialización en Género, Cambio Climático y Desastres", "especializacion"),
            resumen(11, "Aportes de Ecofeminismo al cambio climático y la gestión del riesgo", "seminario"),
            resumen(12, "Cambio Climático y Género", "seminario"),
        ],
        seminarios=[seminario(12, "Cambio Climático y Género")],
    )
    llm = ScriptLLM(elegir("pedir_informacion", programa="cambio climatico"))
    agente, store, _ = armar(llm, repo)

    r1 = await agente.responder(mensaje("precio de lo de cambio climático"))
    assert r1.texto == "Encontramos propuestas de más de un tipo. ¿Cuál le interesa?"
    assert [o.corto for o in r1.opciones] == ["Especializaciones", "Seminarios"]
    proceso = await _proceso(store)
    assert proceso.etapa is EtapaInformacion.ELIGIENDO_PROGRAMA and proceso.consulta == "cambio climatico"

    r2 = await agente.responder(mensaje(r1.opciones[1].texto_al_elegir))
    assert r2.texto == "Encontramos 2 seminarios sobre «cambio climatico». Elija una opción para ver su información:"
    assert [o.titulo for o in r2.opciones][1] == "Cambio Climático y Género"

    r3 = await agente.responder(mensaje(r2.opciones[1].texto_al_elegir))
    assert r3.texto.startswith("Para enviarle más información de «Cambio Climático y Género» por correo")
    assert (await _proceso(store)).etapa is EtapaInformacion.RECOPILANDO
    assert llm.cantidad == 1


@pytest.mark.parametrize("sugerencia", [False, True])
async def test_opciones_de_una_busqueda_sin_coincidencia_en_el_pedido(sugerencia):
    nombre = "Diploma en IA Educativa"
    repo = RepoProgramas([resumen(17, nombre, "diploma")], [oferta(17, nombre, "diploma")])
    llm = ScriptLLM(elegir("pedir_informacion", programa="IA y salud"))
    agente, store, _ = armar(llm, repo, correo=CORREO)
    opciones = (await agente.responder(mensaje("precio de IA y salud"))).opciones
    assert [o.titulo for o in opciones] == [nombre, "Escribir a Inscripciones"]
    if sugerencia:
        assert nombre in await agente.reply(mensaje("1"))
        assert (await _proceso(store)).programa.id == 17
    else:
        assert CORREO in await agente.reply(mensaje(opciones[1].texto_al_elegir))
        assert (await _proceso(store)).etapa is EtapaInformacion.ELIGIENDO_PROGRAMA
    assert llm.cantidad == 1


# --- Recopilar y confirmar ----------------------------------------------------------------------------


async def _hasta_confirmar(registro=None, foco=FOCO, llm_extra=()):
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **DATOS), *llm_extra)
    agente, store, registro = armar(llm, registro=registro)
    await con_foco(store, foco)
    await agente.responder(mensaje("precio?"))
    resumen_ = await agente.responder(mensaje("Soy Lucía Pérez, Lucia@Example.org, de Chile, psicóloga, título"))
    return agente, store, registro, resumen_


async def test_con_todos_los_datos_muestra_el_resumen_y_pide_confirmar():
    _, store, registro, r = await _hasta_confirmar()
    assert r.texto == RESUMEN
    assert [o.titulo for o in r.opciones] == ["Sí, enviar", "Corregir un dato", "Cancelar"]
    assert (await _proceso(store)).etapa is EtapaInformacion.CONFIRMANDO
    assert not registro.consultas  # todavía no confirmó


async def test_confirmar_registra_una_vez_con_los_datos_normalizados():
    agente, store, registro, _ = await _hasta_confirmar()
    assert await agente.reply(mensaje("sí")) == REGISTRADA
    (consulta,) = registro.consultas
    assert consulta.programa == FOCO and consulta.conversacion_id == "consola:u1"
    assert (consulta.datos.correo, consulta.datos.pais) == ("lucia@example.org", "Chile")
    assert consulta.event_id.startswith("metabot-") and len(consulta.event_id) == 72
    assert await _proceso(store) is None


@pytest.mark.parametrize("texto", ["Sí, confirmo el envío", "sí, enviar", "Confirmo.", "1", "la opción 1", "la primera"])
async def test_consentimiento_explicito_registra_sin_consultar_al_modelo(texto):
    agente, _, registro, _ = await _hasta_confirmar()
    assert await agente.reply(mensaje(texto)) == REGISTRADA
    assert len(registro.consultas) == 1


@pytest.mark.parametrize("texto", ["no sé si quiero enviarlo", "¿ya lo enviaron?", "sí, pero revisemos", "¿1?", "1 でも教えてください"])
async def test_el_modelo_no_puede_convertir_un_mensaje_ambiguo_en_autorizacion(texto):
    agente, _, registro, _ = await _hasta_confirmar(llm_extra=(interpretar("confirmar"),))
    await agente.responder(mensaje(texto))
    assert not registro.consultas


async def test_una_referencia_truncada_no_equivale_a_elegir_la_confirmacion():
    agente, _, registro, _ = await _hasta_confirmar(llm_extra=(interpretar("continuar"),))
    texto = "1" + " " * Limits().max_user_text_chars + "pero quiero corregir mis datos"
    await agente.responder(mensaje(texto))
    assert not registro.consultas


async def test_despues_de_otra_pregunta_se_muestra_el_resumen_antes_de_registrar():
    agente, _, registro, _ = await _hasta_confirmar(
        llm_extra=(interpretar("otra_consulta"), elegir("contacto")),
    )
    await agente.responder(mensaje("¿Cuál es el correo de Inscripciones?"))
    assert await agente.reply(mensaje("sí")) == RESUMEN
    assert not registro.consultas
    assert await agente.reply(mensaje("sí")) == REGISTRADA


async def test_la_opcion_de_un_resumen_anterior_no_envia_datos_corregidos():
    agente, _, registro, anterior = await _hasta_confirmar(
        llm_extra=(interpretar("continuar", correo="nuevo@example.org"),),
    )
    corregido = await agente.responder(mensaje("El correo es nuevo@example.org"))
    assert anterior.opciones[0].valor != corregido.opciones[0].valor
    assert "nuevo@example.org" not in corregido.opciones[0].valor

    vigente = await agente.responder(mensaje(anterior.opciones[0].valor))
    assert "nuevo@example.org" in vigente.texto and not registro.consultas
    await agente.responder(mensaje(vigente.opciones[0].valor))
    assert [consulta.datos.correo for consulta in registro.consultas] == ["nuevo@example.org"]


@pytest.mark.parametrize("texto", ["Sí, confirmo el envío", "1"])
async def test_la_primera_confirmacion_de_un_resumen_legado_pide_renovarlo(texto):
    agente, store, registro, _ = await _hasta_confirmar()
    guardado = a_dict(await sesion_de(store))
    guardado["estado"]["informacion"].pop("id_resumen", None)
    guardado["opciones"][0]["valor"] = "Sí, confirmo el envío"
    await store.save("consola:u1", desde_dict(guardado))
    assert await agente.reply(mensaje(texto)) == RESUMEN
    assert not registro.consultas
    assert await agente.reply(mensaje("Sí, confirmo el envío")) == REGISTRADA


async def test_resumen_marcado_vencido_no_envia_aun_si_la_etapa_dice_confirmando():
    agente, store, registro, _ = await _hasta_confirmar()
    sesion = await sesion_de(store)
    sesion.estado = replace(
        sesion.estado, informacion=replace(sesion.estado.informacion, confirmacion_expirada=True),
    )
    await store.save("consola:u1", sesion)

    respuesta = await agente.responder(mensaje("Sí, confirmo el envío"))
    assert respuesta.texto.startswith("La confirmación anterior venció")
    assert not registro.consultas
    assert await agente.reply(mensaje("Sí, confirmo el envío")) == REGISTRADA


async def test_los_datos_personales_no_quedan_en_el_historial():
    agente, store, _, _ = await _hasta_confirmar()
    await agente.reply(mensaje("sí"))
    texto = " ".join(m.text for m in (await sesion_de(store)).history)
    assert "example.org" not in texto and "Pérez" not in texto and "Chile" not in texto


async def test_un_dato_invalido_se_vuelve_a_pedir_explicando_como_debe_ser():
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **{**DATOS, "correo": "no-es-un-correo"}))
    agente, store, _ = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    r = await agente.responder(mensaje("mis datos"))
    assert r.texto == (
        "No pudimos validar: correo electrónico (debe tener un formato válido, por ejemplo "
        "nombre@dominio.com). Todavía necesitamos: correo electrónico."
    )
    assert (await _proceso(store)).datos.faltantes() == ["correo"]


async def test_si_solo_falta_el_nivel_se_ofrecen_los_cuatro():
    sin_nivel = {k: v for k, v in DATOS.items() if k != "nivel_academico"}
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **sin_nivel))
    agente, store, _ = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    r = await agente.responder(mensaje("mis datos"))
    assert r.texto == "¿Cuál es su nivel académico?"
    assert len(r.opciones) == 4 and r.opciones[0].valor == "Título universitario"


async def test_confirmar_antes_de_tener_los_datos_no_registra():
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("confirmar"))
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    await agente.responder(mensaje("sí, dale"))
    assert not registro.consultas
    assert (await _proceso(store)).etapa is EtapaInformacion.RECOPILANDO


@pytest.mark.parametrize("entrada,solo_nivel", [("5", True), ("+59899123456", False), ("12345678", False)])
async def test_un_numero_sin_opcion_en_el_pedido_se_interpreta_en_el_flujo(entrada, solo_nivel):
    datos = {k: v for k, v in DATOS.items() if k != "nivel_academico"} if solo_nivel else {}
    llm = ScriptLLM(elegir("pedir_informacion", **datos), interpretar("continuar"))
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    inicial = await agente.responder(mensaje("precio"))
    respuesta = await agente.responder(mensaje(entrada))
    assert respuesta.opciones == inicial.opciones
    assert llm.llamadas[-1][0] == "interpretar"
    assert (await _proceso(store)).programa == FOCO
    assert entrada not in (await sesion_de(store)).history[-2].text
    assert not registro.consultas


async def test_si_no_acepta_el_resumen_pregunta_que_dato_corregir():
    agente, store, registro, _ = await _hasta_confirmar(llm_extra=(interpretar("continuar"),))
    assert await agente.reply(mensaje("no está bien")) == "¿Qué dato desea corregir?"
    assert not registro.consultas
    # Sale de la confirmación: un «sí» suelto después ya no puede enviar sin ver el resumen.
    assert (await _proceso(store)).etapa is EtapaInformacion.RECOPILANDO


async def test_corregir_un_dato_vuelve_a_mostrar_el_resumen():
    agente, _, _, _ = await _hasta_confirmar(llm_extra=(interpretar("continuar", correo="otra@example.org"),))
    r = await agente.responder(mensaje("el correo es otra@example.org"))
    assert "- Correo electrónico: otra@example.org" in r.texto and r.texto.startswith("Por favor, verifique")


async def test_confirmar_con_un_correo_distinto_muestra_el_resumen_nuevo_antes_de_registrar():
    agente, store, registro, _ = await _hasta_confirmar(
        llm_extra=(interpretar("continuar", correo="otra@example.org"),)
    )
    r1 = await agente.responder(mensaje("sí, pero mi correo es otra@example.org"))
    assert not registro.consultas
    assert "- Correo electrónico: otra@example.org" in r1.texto and r1.texto.startswith("Por favor, verifique")
    assert (await _proceso(store)).etapa is EtapaInformacion.CONFIRMANDO

    r2 = await agente.responder(mensaje("sí"))
    assert len(registro.consultas) == 1 and registro.consultas[0].datos.correo == "otra@example.org"
    assert "otra@example.org" in r2.texto


async def test_confirmar_con_un_dato_invalido_no_registra_y_explica_como_debe_ser():
    agente, store, registro, _ = await _hasta_confirmar(
        llm_extra=(interpretar("continuar", correo="no-es-un-correo"),)
    )
    r = await agente.responder(mensaje("sí, mi correo es no-es-un-correo"))
    assert not registro.consultas
    assert r.texto == (
        "No pudimos validar: correo electrónico (debe tener un formato válido, por ejemplo "
        "nombre@dominio.com). Todavía necesitamos: correo electrónico."
    )
    assert (await _proceso(store)).etapa is EtapaInformacion.RECOPILANDO


async def test_el_modo_prueba_no_escribe_datos_personales_en_los_logs(caplog):
    import logging
    from asistente.infrastructure.wordpress.consultas import SimuladorRegistroConsultas

    simulador = SimuladorRegistroConsultas()
    with caplog.at_level(logging.DEBUG):
        agente, _, _, _ = await _hasta_confirmar(simulador)
        await agente.responder(mensaje("sí"))
    assert len(simulador.simuladas) == 1
    logs = " ".join(r.getMessage() for r in caplog.records)
    assert "Maestría en Género" in logs
    assert "lucia@example.org" not in logs.lower() and "lucía" not in logs.lower() and "pérez" not in logs.lower()


# --- Cancelar, cambiar, otra consulta ------------------------------------------------------------------


async def test_cancelar_cierra_el_proceso_sin_registrar():
    agente, store, registro, _ = await _hasta_confirmar(llm_extra=(interpretar("cancelar"),))
    assert await agente.reply(mensaje("mejor no")) == (
        "Entendido. No se envió ni se guardó nada. Quedamos a su disposición para lo que necesite."
    )
    assert await _proceso(store) is None and not registro.consultas


async def test_otra_consulta_se_atiende_y_el_proceso_sigue_abierto():
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("otra_consulta"), elegir("fuera_de_alcance"))
    agente, store, _ = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    r = await agente.responder(mensaje("¿y la receta de tortas?"))
    assert r.texto == vistas.TEXTO_FUERA_DE_ALCANCE
    assert (await _proceso(store)).etapa is EtapaInformacion.RECOPILANDO


async def test_cambiar_de_programa_conserva_los_datos_ya_cargados():
    repo = RepoProgramas(
        [resumen(8, "Diploma en Género", "diploma")], ofertas=[oferta(8, "Diploma en Género", "diploma")]
    )
    llm = ScriptLLM(
        elegir("pedir_informacion"),
        interpretar("continuar", nombre="Lucía", apellido="Pérez"),
        interpretar("cambiar_programa", programa="Diploma en Género"),
    )
    agente, store, _ = armar(llm, repo)
    await con_foco(store, FOCO)
    for texto in ("precio?", "Lucía Pérez", "mejor el diploma en género"):
        r = await agente.responder(mensaje(texto))
    assert r.texto.startswith("Para enviarle más información de «Diploma en Género»")
    assert "nombre" not in r.texto.split("datos:")[1]  # ya tenía nombre y apellido
    assert (await _proceso(store)).datos.nombre == "Lucía"


# --- El mensaje final es siempre el mismo --------------------------------------------------------------


@pytest.mark.parametrize(
    ("estado", "frase", "sigue_abierto"),
    [
        ("registrada", "quedó registrada", False),
        ("duplicada", "no se duplicó", False),
        ("simulada", "MODO PRUEBA", False),
        ("rechazada", "El sitio no aceptó los datos y no se envió ningún correo", True),
        ("no_disponible", "No pudimos confirmar el registro de su consulta en este momento", True),
    ],
)
async def test_cada_resultado_del_registro_tiene_su_texto_fijo(estado, frase, sigue_abierto):
    agente, store, _, _ = await _hasta_confirmar(RegistroFalso(estado))
    r = await agente.responder(mensaje("sí"))
    assert frase in r.texto
    assert ((await _proceso(store)) is not None) is sigue_abierto
    if sigue_abierto:
        assert [o.titulo for o in r.opciones] == ["Sí, enviar", "Corregir un dato", "Cancelar"]


async def test_el_mensaje_final_no_cambia_entre_ejecuciones():
    respuestas = []
    for _ in range(2):
        agente, _, _, _ = await _hasta_confirmar()
        respuestas.append(await agente.responder(mensaje("sí")))
    assert respuestas[0] == respuestas[1] and respuestas[0].texto == REGISTRADA


# --- Carta con UTM --------------------------------------------------------------------------------------


CARTA_BASE = "https://flacso.edu.uy/formacion/maestrias/genero/carta"
CARTA = CARTA_BASE + "?utm_source=consola&utm_medium=dm&utm_campaign=asistente_ia&utm_content=carta"


async def test_oferta_abierta_muestra_la_carta_limpia_en_el_texto_y_con_utm_en_el_boton():
    agente, store, _, _ = await _hasta_confirmar(foco=OFERTA_ABIERTA)
    nucleo = await agente.responder(mensaje("sí"))
    assert nucleo.texto == f"{REGISTRADA}\n\nCarta del programa: {CARTA_BASE}"  # el núcleo no atribuye
    assert [(o.titulo, o.url) for o in nucleo.opciones] == [("Ver carta", CARTA_BASE)]
    r = atribuir_respuesta(nucleo, "consola")
    assert r.texto == f"{REGISTRADA}\n\nCarta del programa: {CARTA_BASE}"  # el texto muestra el enlace limpio
    assert [(o.titulo, o.url) for o in r.opciones] == [("Ver carta", CARTA)]  # el UTM va solo en el botón
    assert "utm_" not in r.texto
    assert "utm_source" not in " ".join(m.text for m in (await sesion_de(store)).history)


async def test_sin_inscripcion_abierta_o_en_un_seminario_no_hay_carta():
    cerrada = Foco(Categoria.OFERTA, 17, "Maestría en Género", "https://flacso.edu.uy/m/", False)
    seminario_ = Foco(Categoria.SEMINARIO, 5, "Maestría en Género", "https://flacso.edu.uy/s/", True)
    for foco in (cerrada, seminario_):
        agente, _, _, _ = await _hasta_confirmar(foco=foco)
        r = await agente.responder(mensaje("sí"))
        assert r.texto == REGISTRADA and r.opciones == ()


async def test_si_el_registro_falla_no_se_muestra_la_carta():
    agente, _, _, _ = await _hasta_confirmar(
        RegistroFalso("no_disponible"), foco=OFERTA_ABIERTA
    )
    r = await agente.responder(mensaje("sí"))
    assert "carta" not in r.texto.lower() and all(not o.es_enlace for o in r.opciones)


def test_la_carta_conserva_los_parametros_que_ya_tenia_la_url():
    assert carta_con_utm("https://x.org/p/carta?lang=es", "instagram").startswith(
        "https://x.org/p/carta?lang=es&utm_source=instagram&utm_medium=dm"
    )


# --- Dominio y serialización -----------------------------------------------------------------------------


def test_validaciones_del_formulario():
    datos, rechazados = aplicar(
        DatosContacto(), {**DATOS, "nombre": "A", "nivel_academico": "Doctorado inventado", "pais": " españa "}
    )
    assert set(rechazados) == {"nombre", "nivel_academico"}
    assert datos.pais == "españa" and datos.correo == "lucia@example.org"
    assert datos.faltantes() == ["nombre", "nivel_academico"]


def test_el_proceso_con_la_consulta_pendiente_se_guarda_y_se_lee():
    estado = EstadoConversacion(
        foco=OFERTA_ABIERTA,
        informacion=ProcesoInformacion(EtapaInformacion.ELIGIENDO_PROGRAMA, DatosContacto(nombre="Lucía"), None, "cambio climatico"),
    )
    assert desde_dict(json.loads(json.dumps(a_dict(Sesion(estado=estado))))).estado == estado


def test_las_sesiones_guardadas_en_formatos_anteriores_se_siguen_leyendo():
    viejo = {"v": 1, "estado": {"etapa": "inicio", "foco": None}, "history": []}
    assert desde_dict(viejo).estado.informacion is None
    sin_consulta = {
        "v": 2,
        "estado": {
            "etapa": "en_programa",
            "foco": {"categoria": "oferta", "id": 1, "nombre": "X"},
            "informacion": {"etapa": "recopilando", "datos": {}, "programa": {"categoria": "oferta", "id": 1, "nombre": "X"}},
        },
        "history": [],
    }
    leida = desde_dict(sin_consulta).estado
    assert leida.foco == Foco(Categoria.OFERTA, 1, "X") and leida.informacion.consulta == ""


# --- La profesión es opcional ------------------------------------------------------------------------------

SIN_PROFESION = {k: v for k, v in DATOS.items() if k != "profesion"}


async def test_sin_profesion_igual_se_llega_al_resumen_y_se_anota_no_responde():
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **SIN_PROFESION))
    agente, store, _ = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    r = await agente.responder(mensaje("mis datos, prefiero no decir mi profesión"))
    assert "- Profesión: No responde" in r.texto
    assert (await _proceso(store)).etapa is EtapaInformacion.CONFIRMANDO
    assert (await _proceso(store)).datos.profesion == NO_RESPONDE


async def test_se_registra_la_profesion_como_no_responde():
    llm = ScriptLLM(
        elegir("pedir_informacion"), interpretar("continuar", **SIN_PROFESION)
    )
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    for texto in ("precio?", "mis datos", "sí"):
        await agente.responder(mensaje(texto))
    (consulta,) = registro.consultas
    assert consulta.datos.profesion == "No responde"


async def test_se_puede_dar_la_profesion_despues_en_el_resumen():
    llm = ScriptLLM(
        elegir("pedir_informacion"),
        interpretar("continuar", **SIN_PROFESION),
        interpretar("continuar", profesion="Psicóloga"),
    )
    agente, store, _ = armar(llm)
    await con_foco(store, FOCO)
    for texto in ("precio?", "mis datos"):
        await agente.responder(mensaje(texto))
    r = await agente.responder(mensaje("mi profesión es psicóloga"))
    assert "- Profesión: Psicóloga" in r.texto and "No responde" not in r.texto


async def test_si_falta_algo_obligatorio_se_pide_la_profesion_marcada_como_opcional():
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", nombre="Lucía"))
    agente, store, _ = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    r = await agente.responder(mensaje("Lucía"))
    assert r.texto == (
        "Todavía necesitamos: apellido, correo electrónico, país de residencia, profesión (opcional), "
        "nivel académico. Puede enviarlos todos juntos en un mismo mensaje."
    )


def test_la_profesion_no_es_obligatoria_pero_lo_demas_si():
    datos, _ = aplicar(DatosContacto(), SIN_PROFESION)
    assert datos.faltantes() == []
    assert aplicar(DatosContacto(), {"nombre": "Lucía"})[0].faltantes() == [
        "apellido", "correo", "pais", "nivel_academico",
    ]


# --- El nivel académico es un enum ------------------------------------------------------------------------------


def test_el_nivel_academico_es_un_enum_con_los_textos_del_formulario_web():
    assert [n.value for n in NivelAcademico] == [
        "Título universitario",
        "Título terciario no universitario",
        "Estudiante en curso (aún no egresado/a)",
        "Sin formación terciaria",
    ]
    assert NIVELES == tuple(n.value for n in NivelAcademico)


def test_el_nivel_se_guarda_como_miembro_del_enum_y_solo_acepta_las_opciones():
    datos, rechazados = aplicar(DatosContacto(), {"nivel_academico": "título universitario"})
    assert datos.nivel_academico is NivelAcademico.UNIVERSITARIO and not rechazados
    datos, rechazados = aplicar(DatosContacto(), {"nivel_academico": "Doctorado"})
    assert datos.nivel_academico is None and rechazados == ["nivel_academico"]


def test_a_la_ia_se_le_ofrece_el_nivel_como_lista_cerrada():
    from asistente.application.proceso_informacion import _Interpretacion

    propiedad = _Interpretacion.model_json_schema()["properties"]["nivel_academico"]
    assert propiedad["enum"] == ["", *NIVELES]
    with pytest.raises(Exception):
        _Interpretacion(accion="continuar", nivel_academico="Doctorado")


async def test_el_registro_recibe_el_texto_del_nivel():
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **DATOS))
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    for texto in ("precio?", "mis datos", "sí"):
        await agente.responder(mensaje(texto))
    assert registro.consultas[0].datos.nivel_academico is NivelAcademico.UNIVERSITARIO


def test_el_nivel_sobrevive_al_guardado_y_se_leen_las_sesiones_con_texto_anterior():
    datos = DatosContacto(nombre="Lucía", nivel_academico=NivelAcademico.TERCIARIO)
    estado = EstadoConversacion(informacion=ProcesoInformacion(EtapaInformacion.RECOPILANDO, datos, FOCO))
    guardado = json.loads(json.dumps(a_dict(Sesion(estado=estado))))
    assert guardado["estado"]["informacion"]["datos"]["nivel_academico"] == "Título terciario no universitario"
    assert desde_dict(guardado).estado == estado
    guardado["estado"]["informacion"]["datos"]["nivel_academico"] = ""  # aún sin elegir
    assert desde_dict(guardado).estado.informacion.datos.nivel_academico is None


# --- F01: un «sí» suelto no envía datos que la persona quería corregir ----------------------------------


async def test_despues_de_no_esta_bien_un_si_suelto_muestra_el_resumen_y_no_envia():
    agente, store, registro, _ = await _hasta_confirmar(
        llm_extra=(interpretar("continuar"),)
    )
    assert await agente.reply(mensaje("no, está mal")) == "¿Qué dato desea corregir?"
    r = await agente.responder(mensaje("sí"))
    assert not registro.consultas and r.texto == RESUMEN  # vuelve a mostrar lo que se enviaría
    await agente.responder(mensaje("sí, confirmo"))
    assert len(registro.consultas) == 1  # recién ahora, con el resumen a la vista


async def test_un_dato_invalido_dentro_de_la_confirmacion_vuelve_a_pedirlo():
    agente, store, registro, _ = await _hasta_confirmar(
        llm_extra=(interpretar("continuar", correo="invalido"),)
    )
    r = await agente.responder(mensaje("no, mi correo es invalido"))
    assert "No pudimos validar: correo electrónico" in r.texto and not registro.consultas
    assert (await _proceso(store)).etapa is EtapaInformacion.RECOPILANDO


# --- F02: cada pedido tiene su identificador -------------------------------------------------------------


async def _pedido_completo(registro: RegistroFalso, foco=FOCO):
    """Un pedido de punta a punta de la misma persona, mismo programa y mismo correo."""
    llm = ScriptLLM(elegir("pedir_informacion"), interpretar("continuar", **DATOS))
    agente, store, _ = armar(llm, registro=registro)
    await con_foco(store, foco)
    for texto in ("precio?", "mis datos", "sí"):
        await agente.responder(mensaje(texto))


async def test_un_pedido_nuevo_de_la_misma_persona_es_otra_consulta():
    registro = RegistroFalso()
    await _pedido_completo(registro)
    await _pedido_completo(registro)  # meses después: mismo programa, mismo correo
    primero, segundo = registro.consultas
    assert primero.event_id != segundo.event_id


async def test_reintentar_la_confirmacion_del_mismo_pedido_conserva_el_identificador():
    registro = RegistroFalso("no_disponible")
    llm = ScriptLLM(
        elegir("pedir_informacion"), interpretar("continuar", **DATOS),
    )
    agente, store, _ = armar(llm, registro=registro)
    await con_foco(store, FOCO)
    for texto in ("precio?", "mis datos", "sí"):
        await agente.responder(mensaje(texto))
    registro.estado = "registrada"  # el sitio vuelve
    await agente.responder(mensaje("sí, confirmo"))
    primero, segundo = registro.consultas
    assert primero.event_id == segundo.event_id  # el sitio puede detectar el duplicado


def test_el_identificador_del_pedido_se_guarda_con_la_sesion():
    proceso = ProcesoInformacion(EtapaInformacion.RECOPILANDO, DatosContacto(), FOCO)
    estado = EstadoConversacion(informacion=proceso)
    leido = desde_dict(json.loads(json.dumps(a_dict(Sesion(estado=estado)))))
    assert leido.estado.informacion.id_proceso == proceso.id_proceso


# --- F03: un timeout no prueba que no se haya registrado -------------------------------------------------


async def test_si_no_se_puede_confirmar_el_registro_no_se_afirma_que_no_se_envio():
    agente, _, _, _ = await _hasta_confirmar(RegistroFalso("no_disponible"))
    r = await agente.responder(mensaje("sí"))
    assert r.texto == (
        "No pudimos confirmar el registro de su consulta en este momento. Si no recibe el correo en "
        "unos minutos, puede confirmar nuevamente o escribir a Inscripciones."
    )


# --- F04: se aprovechan los datos del primer mensaje -------------------------------------------------------


def _repo_genero():
    return RepoProgramas(
        [resumen(17, "Maestría en Género", "maestria")], ofertas=[oferta(17, "Maestría en Género")]
    )


async def test_los_datos_del_primer_mensaje_no_se_vuelven_a_pedir():
    llm = ScriptLLM(
        elegir("pedir_informacion", programa="Maestría en Género", nombre="Ana", apellido="Pérez",
               correo="ana@mail.com", pais="Uruguay")
    )
    agente, store, _ = armar(llm, _repo_genero())
    r = await agente.responder(mensaje("info de la maestría en género, soy Ana Pérez, ana@mail.com, Uruguay"))
    assert r.texto == (
        "Para enviarle más información de «Maestría en Género» por correo (fechas, precios, etc.) "
        "necesitamos estos datos: profesión (opcional), nivel académico. "
        "Puede enviarlos todos juntos en un mismo mensaje."
    )
    assert (await _proceso(store)).datos.correo == "ana@mail.com"


async def test_si_el_primer_mensaje_trae_todo_se_pasa_directo_al_resumen():
    llm = ScriptLLM(elegir("pedir_informacion", programa="Maestría en Género", **DATOS))
    agente, store, registro = armar(llm, _repo_genero())
    r = await agente.responder(mensaje("quiero info, estos son mis datos"))
    assert r.texto == RESUMEN and not registro.consultas
    assert (await _proceso(store)).etapa is EtapaInformacion.CONFIRMANDO


async def test_un_dato_invalido_del_primer_mensaje_se_pide_de_nuevo():
    llm = ScriptLLM(elegir("pedir_informacion", programa="Maestría en Género", nombre="Ana", correo="no-es-correo"))
    agente, store, _ = armar(llm, _repo_genero())
    r = await agente.responder(mensaje("info maestría género, Ana, no-es-correo"))
    assert "correo electrónico" in r.texto.split("datos:")[1]  # se vuelve a pedir
    assert (await _proceso(store)).datos.nombre == "Ana" and (await _proceso(store)).datos.correo == ""


async def test_los_datos_del_primer_mensaje_no_quedan_en_el_historial():
    llm = ScriptLLM(elegir("pedir_informacion", programa="Maestría en Género", nombre="Ana", correo="ana@mail.com"))
    agente, store, _ = armar(llm, _repo_genero())
    await agente.responder(mensaje("info maestría género, soy Ana, ana@mail.com"))
    assert "ana@mail.com" not in " ".join(m.text for m in (await sesion_de(store)).history)


# --- F06: nada de datos personales sin protección ---------------------------------------------------------------


async def test_un_correo_o_telefono_espontaneo_no_queda_en_el_historial():
    agente, store, _ = armar(ScriptLLM(elegir("contacto")))
    await agente.responder(mensaje("escribime a ana@mail.com o al +598 99 123 456"))
    guardado = (await sesion_de(store)).history[0].text
    assert guardado == "escribime a (correo) o al (teléfono)"


def test_el_simulador_no_acumula_consultas_sin_limite():
    from asistente.domain.consulta_informacion import ConsultaInformacion
    from asistente.infrastructure.wordpress.consultas import SimuladorRegistroConsultas

    simulador = SimuladorRegistroConsultas()
    consulta = ConsultaInformacion("metabot-" + "a" * 64, "consola:local", FOCO, DatosContacto(nombre="Ana"), "m")
    for _ in range(200):
        asyncio.run(simulador.registrar(consulta))
    assert len(simulador.simuladas) == 50



@pytest.mark.parametrize("escrito,esperado", [
    ("Montevideo", "Uruguay"), (" montevideo ", "Uruguay"), ("Punta del Este", "Uruguay"),
    ("Montevideo, Uruguay", "Uruguay"), ("Buenos Aires, Argentina", "Argentina"), ("Bogotá", "Colombia"),
    ("Asunción", "Paraguay"), ("São Paulo", "Brasil"), ("chile", "Chile"), ("Perú", "Perú"),
    ("España", "España"), ("Madrid", "Madrid"), ("La Paz", "La Paz"),  # fuera de la lista o ambiguo: queda como lo escribió
])
def test_una_ciudad_en_el_pais_se_traduce_a_su_pais(escrito, esperado):
    datos, rechazados = aplicar(DatosContacto(), {**DATOS, "pais": escrito})
    assert not rechazados and datos.pais == esperado


async def test_correos_ambiguos_en_un_turno_preguntan_cual_corresponde_y_no_guardan_destinatario():
    llm = ScriptLLM(
        elegir("pedir_informacion", programa="Maestría en Género", nombre="Ana", apellido="Pérez",
               correo="ana1@example.org"),
        interpretar("continuar", correo="ana1@example.org"),
    )
    agente, store, registro = armar(llm, _repo_genero())
    r = await agente.responder(mensaje("info de la maestría en género, soy Ana Pérez, mi correo personal es ana1@example.org y el del trabajo ana2@example.org"))
    # Esperamos que pregunte cuál correo corresponde al titular y NO guarde destinatario ni registre en WP
    assert "correo" in r.texto.lower() and ("cuál" in r.texto.lower() or "cual" in r.texto.lower())
    proceso = await _proceso(store)
    assert proceso.datos.nombre == "Ana"
    assert proceso.datos.apellido == "Pérez"
    assert not proceso.datos.correo
    assert not registro.consultas

    # Continuación con un único correo válido posterior para retomar flujo normal
    r2 = await agente.responder(mensaje("es ana1@example.org"))
    assert proceso.id_proceso == (await _proceso(store)).id_proceso
    assert (await _proceso(store)).datos.correo == "ana1@example.org"


async def test_correccion_ambigua_con_correo_previo_invalida_resumen_y_vuelve_a_recopilando():
    agente, store, registro, anterior = await _hasta_confirmar(
        llm_extra=(interpretar("continuar", correo="ana1@example.org"),),
    )
    proceso_previo = await _proceso(store)
    assert proceso_previo.etapa is EtapaInformacion.CONFIRMANDO
    assert proceso_previo.id_resumen != ""
    assert proceso_previo.datos.correo != ""

    # Intento de corrección enviando dos correos a la vez
    r = await agente.responder(mensaje("cambié de correo, puede ser ana1@example.org o ana2@example.org"))
    assert "correo" in r.texto.lower() and ("cuál" in r.texto.lower() or "cual" in r.texto.lower())

    proceso_actual = await _proceso(store)
    assert proceso_actual.etapa is EtapaInformacion.RECOPILANDO
    assert proceso_actual.id_resumen == ""
    assert proceso_actual.datos.correo == ""
    assert proceso_actual.registro_incierto == proceso_previo.registro_incierto
    assert not registro.consultas


async def test_dos_titulares_con_correos_distintos_no_se_mezclan_en_un_contacto():
    """Con dos titulares y dos correos en el mensaje, no se combinan ni se registran mezclados."""
    llm = ScriptLLM(
        elegir("pedir_informacion"),
        interpretar(
            "continuar",
            nombre="Ana",
            apellido="Gómez",
            correo="bruno.silva@example.org",
            pais="Uruguay",
            nivel_academico="Título universitario",
        ),
    )
    agente, store, registro = armar(llm)
    await con_foco(store, FOCO)
    await agente.responder(mensaje("precio?"))
    r = await agente.responder(
        mensaje(
            "Queremos información para Ana Gómez (ana.gomez@example.org) y para "
            "Bruno Silva (bruno.silva@example.org), ambos de Uruguay, título universitario."
        )
    )

    def _mezclado(datos: DatosContacto) -> bool:
        nombre = datos.nombre.casefold()
        apellido = datos.apellido.casefold()
        correo = datos.correo.casefold()
        compuesto = " y " in nombre or "," in nombre or " y " in apellido or "," in apellido or "," in correo
        cruce_ana_bruno = ("ana" in nombre or "gómez" in apellido) and correo == "bruno.silva@example.org"
        cruce_bruno_ana = ("bruno" in nombre or "silva" in apellido) and correo == "ana.gomez@example.org"
        return compuesto or cruce_ana_bruno or cruce_bruno_ana

    assert "por separado" in r.texto.lower()
    proceso = await _proceso(store)
    assert proceso is not None and proceso.etapa is EtapaInformacion.RECOPILANDO
    assert not proceso.datos.nombre and not proceso.datos.correo
    assert not _mezclado(proceso.datos)
    assert not any(_mezclado(c.datos) for c in registro.consultas)


async def test_dos_titulares_en_primer_mensaje_y_registro_por_separado():
    """Al pedir info para dos personas, rechaza fusionar y permite confirmar cada consulta por separado."""
    llm = ScriptLLM(
        elegir(
            "pedir_informacion",
            programa="Maestría en Género",
            nombre="Ana",
            apellido="Gómez",
            correo="bruno.silva@example.org",
        ),
        interpretar(
            "continuar",
            nombre="Ana",
            apellido="Gómez",
            correo="ana.gomez@example.org",
            pais="Uruguay",
            nivel_academico="Título universitario",
        ),
        elegir(
            "pedir_informacion",
            programa="Maestría en Género",
            nombre="Bruno",
            apellido="Silva",
            correo="bruno.silva@example.org",
            pais="Uruguay",
            nivel_academico="Título universitario",
        ),
    )
    agente, store, registro = armar(llm, _repo_genero())

    r1 = await agente.responder(
        mensaje("Info de la maestría en género para Ana Gómez y Bruno Silva (ana.gomez@example.org)")
    )
    assert "por separado" in r1.texto.lower()
    proceso = await _proceso(store)
    assert proceso.etapa is EtapaInformacion.RECOPILANDO
    assert not proceso.datos.nombre and not proceso.datos.correo

    # Primer registro: Ana Gómez
    r2 = await agente.responder(
        mensaje("Ana Gómez, ana.gomez@example.org, Uruguay, título universitario")
    )
    assert "Nombre: Ana" in r2.texto and "Apellido: Gómez" in r2.texto and "ana.gomez@example.org" in r2.texto
    assert (await _proceso(store)).etapa is EtapaInformacion.CONFIRMANDO
    await agente.responder(mensaje("sí"))
    assert len(registro.consultas) == 1
    assert registro.consultas[0].datos.nombre == "Ana"
    assert registro.consultas[0].datos.correo == "ana.gomez@example.org"

    # Segundo registro: Bruno Silva
    r3 = await agente.responder(
        mensaje("Ahora para Bruno Silva, bruno.silva@example.org, Uruguay, título universitario")
    )
    assert "Nombre: Bruno" in r3.texto and "Apellido: Silva" in r3.texto and "bruno.silva@example.org" in r3.texto
    await agente.responder(mensaje("sí"))
    assert len(registro.consultas) == 2
    assert registro.consultas[1].datos.nombre == "Bruno"
    assert registro.consultas[1].datos.correo == "bruno.silva@example.org"


async def test_identidad_compuesta_con_correo_compartido_y_sin_programa_no_fusiona():
    llm = ScriptLLM(
        elegir("pedir_informacion", nombre="Ana y Bruno", correo="equipo@example.org"),
        interpretar("continuar", nombre="Ana", apellido="Gómez", correo="equipo@example.org"),
    )
    agente, store, registro = armar(llm)
    r1 = await agente.responder(mensaje("precio para equipo@example.org"))
    assert "por separado" in r1.texto.lower()
    p1 = await _proceso(store)
    assert p1.etapa is EtapaInformacion.ELIGIENDO_PROGRAMA
    assert not p1.datos.nombre and not p1.datos.correo
    assert not registro.consultas

    # También si luego llega una identidad compuesta en continuar sin programa fijo
    llm2 = ScriptLLM(
        elegir("pedir_informacion"),
        interpretar("continuar", nombre="Ana, Bruno", correo="equipo@example.org"),
    )
    agente2, store2, _ = armar(llm2)
    await agente2.responder(mensaje("precio?"))
    r2 = await agente2.responder(mensaje("equipo@example.org"))
    assert "por separado" in r2.texto.lower()
    p2 = await _proceso(store2)
    assert p2.etapa is EtapaInformacion.ELIGIENDO_PROGRAMA
    assert not p2.datos.nombre and not p2.datos.correo
