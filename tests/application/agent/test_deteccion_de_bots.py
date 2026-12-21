"""Indicios de bot del otro lado: cada señal por separado, combinadas, y personas que no deben quedar silenciadas."""

from datetime import UTC, datetime, timedelta

from asistente.application.deteccion_bot import DetectorBots, debe_silenciar, describir

T0 = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
CONV = "instagram:1:u1"
NUESTRO = "Gracias por escribir a FLACSO Uruguay. Estas son las propuestas que tenemos abiertas para este año"
LARGO = "Quisiera saber cuando abren las inscripciones para la maestria en el proximo semestre"


def seg(n):
    return T0 + timedelta(seconds=n)


def test_una_persona_que_escribe_distinto_no_dispara_ninguna_senal():
    d = DetectorBots()
    textos = ["buenas, me interesa la maestria", "cuanto dura el curso?", "y el costo?", "gracias"]
    assert [d.evaluar(CONV, t, seg(i * 40)) for i, t in enumerate(textos)] == [()] * 4


def test_repetir_hola_no_dispara_senales_ni_silencia():
    d = DetectorBots()
    for i in range(8):
        assert d.evaluar(CONV, "Hola", seg(i * 2)) == ()


def test_repeticion_sola_es_una_senal_debil_y_no_silencia():
    d = DetectorBots()
    for i in range(2):
        assert d.evaluar(CONV, "necesito hablar con alguien por favor", seg(i * 50)) == ()
    senales = d.evaluar(CONV, "Necesito hablar con alguien, por favor!", seg(130))
    assert senales == ("repite",) and not debe_silenciar(senales)


def test_repeticion_casi_igual_cuenta_pero_un_texto_distinto_no():
    d = DetectorBots()
    d.evaluar(CONV, "quiero informacion sobre la diplomatura en genero y politicas publicas", seg(0))
    d.evaluar(CONV, "quiero informacion sobre la diplomatura en genero y politicas publicas hoy", seg(60))
    assert d.evaluar(CONV, "cual es el horario de atencion de la secretaria de posgrado", seg(120)) == ()


def test_respuesta_rapida_tras_nuestro_envio_necesita_varias_veces_y_textos_largos():
    d = DetectorBots()
    d.registrar_envio(CONV, NUESTRO, seg(0))
    assert d.evaluar(CONV, LARGO, seg(1)) == ()  # una sola vez: puede ser un pegado
    d.registrar_envio(CONV, "otra respuesta nuestra", seg(10))
    assert d.evaluar(CONV, LARGO + " gracias", seg(11)) == ("rapida",)


def test_una_respuesta_corta_en_segundos_no_es_rapida():
    d = DetectorBots()
    for i in range(4):
        d.registrar_envio(CONV, NUESTRO, seg(i * 10))
        assert "rapida" not in d.evaluar(CONV, "ok dale", seg(i * 10 + 1))


def test_una_respuesta_larga_pero_lenta_no_es_rapida():
    d = DetectorBots()
    for i in range(3):
        d.registrar_envio(CONV, NUESTRO, seg(i * 100))
        assert "rapida" not in d.evaluar(CONV, LARGO + str(i), seg(i * 100 + 30))


def test_devolver_nuestro_texto_es_una_senal_fuerte_que_silencia_sola():
    d = DetectorBots()
    d.registrar_envio(CONV, NUESTRO, seg(0))
    senales = d.evaluar(CONV, "Hola! " + NUESTRO, seg(90))
    assert senales == ("eco",) and debe_silenciar(senales)


def test_citar_unas_pocas_palabras_nuestras_no_es_eco():
    d = DetectorBots()
    d.registrar_envio(CONV, NUESTRO, seg(0))
    assert d.evaluar(CONV, "ustedes dijeron estas son las propuestas pero no vi la que busco", seg(90)) == ()


def test_menu_de_bot_solo_es_senal_debil():
    d = DetectorBots()
    senales = d.evaluar(CONV, "Soy un asistente virtual. Escribi 1 para ventas o 2 para soporte", seg(0))
    assert senales == ("menu",) and not debe_silenciar(senales)
    assert d.evaluar("otra", "Elegi: 1️⃣ Ventas 2️⃣ Soporte 3️⃣ Otros", seg(0)) == ("menu",)
    assert d.evaluar("otra2", "opcion 1 para cursos u opcion 2 para becas", seg(0)) == ("menu",)


def test_pedir_la_opcion_dos_de_nuestro_menu_no_es_menu_de_bot():
    assert DetectorBots().evaluar(CONV, "quiero la opcion 2 por favor", seg(0)) == ()


def test_respuesta_automatica_por_frases_conocidas_es_senal_debil():
    senales = DetectorBots().evaluar(CONV, "Nuestro horario de atencion es de 9 a 17. Dejanos tu mensaje", seg(0))
    assert senales == ("automatica",)


def test_ritmo_constante_es_senal_y_uno_irregular_no():
    d = DetectorBots()
    resultados = [d.evaluar(CONV, f"mensaje numero {i} sobre cosas distintas {i * 7}", seg(i * 5)) for i in range(6)]
    assert resultados[:5] == [()] * 5 and resultados[5] == ("ritmo",)
    h = DetectorBots()
    irregulares = [0, 3, 20, 22, 70, 71]
    assert [h.evaluar(CONV, f"mensaje numero {i} sobre cosas distintas {i * 7}", seg(s))
            for i, s in enumerate(irregulares)][-1] == ()


def test_dos_senales_distintas_juntas_silencian():
    d = DetectorBots()
    d.registrar_envio(CONV, NUESTRO, seg(0))
    primera = d.evaluar(CONV, "Soy un asistente virtual, en que puedo ayudarte hoy con tu consulta", seg(1))
    assert primera == ("menu",)
    d.registrar_envio(CONV, "otra respuesta", seg(5))
    segunda = d.evaluar(CONV, "Soy un asistente virtual, en que puedo ayudarte hoy con tu consulta", seg(6))
    assert set(segunda) >= {"menu", "rapida"} and debe_silenciar(segunda)


def test_las_observaciones_viejas_se_olvidan_tras_la_ventana():
    d = DetectorBots()
    d.evaluar(CONV, "Soy un asistente virtual, en que puedo ayudarte hoy con tu consulta", seg(0))
    assert d.evaluar(CONV, "una consulta cualquiera sobre una carrera", seg(3600)) == ()


def test_el_estado_esta_acotado_y_olvidar_borra_la_conversacion():
    d = DetectorBots(max_conversaciones=3)
    for i in range(10):
        d.evaluar(f"c{i}", "una consulta cualquiera sobre una carrera", seg(i))
    assert len(d._conversaciones) == 3
    d.olvidar("c9")
    d.olvidar("no existe")
    assert len(d._conversaciones) == 2


def test_las_conversaciones_vencidas_se_depuran_al_llegar_una_nueva():
    d = DetectorBots()
    d.evaluar("vieja", "una consulta cualquiera sobre una carrera", seg(0))
    d.evaluar("nueva", "una consulta cualquiera sobre una carrera", seg(3600))
    assert list(d._conversaciones) == ["nueva"]


def test_un_mensaje_sin_palabras_no_dice_nada():
    assert DetectorBots().evaluar(CONV, "👍👍", seg(0)) == ()


def test_describir_nombra_las_senales_en_palabras_y_ignora_las_desconocidas():
    assert describir(["eco", "menu", "inventada"]) == "devuelve nuestro propio texto, usa un menú de bot"
