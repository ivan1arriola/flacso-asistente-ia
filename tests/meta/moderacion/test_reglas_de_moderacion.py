"""Reglas heurísticas de moderación: qué marcan, qué no y cómo se combinan con la IA."""

import pytest

from asistente.application.moderacion import ClasificadorMixto
from asistente.config import EDITABLES
from asistente.domain.moderacion import Veredicto, combinar, es_sospechoso
from asistente.domain.reglas_moderacion import evaluar_reglas, limpiar
from asistente.infrastructure.meta.moderacion import ModeracionStore
from asistente.interfaces.admin_vistas import SesionVista, vista_moderacion


def marcado(texto, **kw):
    v = evaluar_reglas(texto, **kw)
    return v is not None and es_sospechoso(v)


# --- Lo que debe marcar -----------------------------------------------------------------------------


@pytest.mark.parametrize("texto,categoria,confianza", [
    ("Sos un pelotudo", "insulto", "alta"),
    ("SOS UN PELOTUDO!!!", "insulto", "alta"),
    ("Son unos hijos de puta", "insulto", "alta"),
    ("pelotudo", "insulto", "media"),  # solo, sin apuntar a nadie: lo mira una persona
    ("Son unos estafadores", "insulto", "media"),
    ("el director es un inútil", "insulto", "media"),
    ("Sudaca de mierda", "odio", "alta"),
    ("andate a la mierda trolo", "odio", "alta"),
    ("te voy a matar", "amenaza", "alta"),
    ("ojalá se mueran todos", "amenaza", "alta"),
    ("van a pagar por esto", "amenaza", "alta"),
    ("vamos a quemar la facultad", "amenaza", "alta"),
    ("Ganá dinero fácil con bitcoin, escribime al privado", "spam", "alta"),
    ("mirá esto https://estafa.xyz/promo", "spam", "media"),
    ("entrá a bit.ly/gana-ya", "spam", "media"),
    ("@a @b @c @d seguime y mirá mi sorteo", "spam", "media"),
])
def test_marca_lo_hostil_con_su_categoria_y_confianza(texto, categoria, confianza):
    v = evaluar_reglas(texto)
    assert (v.hostil, v.categoria, v.confianza) == (True, categoria, confianza)
    assert v.fuentes == ("reglas",) and v.motivo.startswith("Reglas: ")


@pytest.mark.parametrize("texto", [
    "p3lotudo", "pelotuuuudo", "PELOTUDOOO", "h1jo de put4", "imbec1l", "Pélotúdo", "estúp1do", "hijo   de    puta",
    "pelotudo!!!", "(pelotudo)", "pelotudo.",
])
def test_entiende_las_ofuscaciones_comunes(texto):
    assert marcado(texto), texto


def test_un_correo_escrito_en_el_comentario_no_se_toma_por_un_enlace():
    assert not marcado("escribanme a juan.perez@mail.com por favor")
    assert marcado("escribime a juan@mail.com o entrá a https://estafa.xyz/promo")  # el enlace de verdad sí


def test_motivo_cuando_hay_insulto_dice_que_encontro_y_por_que():
    v = evaluar_reglas("SOS UN PELOTUDO!!!")
    assert "insulto «pelotudo»" in v.motivo and "dirigido a alguien" in v.motivo
    assert "mayúsculas" in v.motivo and "signos repetidos" in v.motivo


# --- Lo que NO debe marcar --------------------------------------------------------------------------


@pytest.mark.parametrize("texto", [
    "Qué buen programa, gracias!", "Me interesa la maestría", "Info por favor", "Felicitaciones 👏👏", "Hola!",
    "El costo me parece excesivo, no estoy de acuerdo con el aumento",
    "Qué desorganización, siempre contestan tarde y nadie se hace cargo",
    "Pésimo servicio, tuve que reclamar tres veces",
    "No estoy de acuerdo con esa postura, me parece un error",
    "Qué vergüenza que no hayan avisado el cambio de fecha",
    "¿Cuándo empieza la cohorte VI? Mis datos: juan@mail.com", "Entiendo que es caro pero vale la pena",
    "flacso.edu.uy/formacion/maestrias/genero", "Más info en https://flacso.edu.uy/carta",
])
def test_no_marca_criticas_consultas_ni_elogios(texto):
    assert not marcado(texto), texto


@pytest.mark.parametrize("texto", [
    "computadora", "Putumayo es un departamento colombiano", "ridículo el cartel, no se lee", "disputa por el cupo",
    "reputación institucional", "constitución", "Chorrillos queda en Lima", "mi amigo Pelotas viajó a Brasil",
    "la basurita de la esquina", "diputado", "estupendo programa",
])
def test_no_marca_palabras_inocentes_que_contienen_una_mala(texto):
    assert not marcado(texto), texto


@pytest.mark.parametrize("texto", ["puta madre qué frío", "qué asco el clima", "boludo, no te lo pierdas", "qué pelotudez de fecha"])
def test_las_expresiones_suaves_o_coloquiales_no_alcanzan_solas(texto):
    assert not marcado(texto), texto  # suman, pero no llegan al umbral


def test_sin_texto_o_sin_letras_no_hay_nada_que_evaluar():
    assert evaluar_reglas("") is None and evaluar_reglas("   ") is None and evaluar_reglas("👏🔥") is None
    assert evaluar_reglas("12345 2026") is None and evaluar_reglas("Hola, buenas tardes") is None


def test_una_senal_suave_deja_un_veredicto_no_hostil_con_su_motivo():
    v = evaluar_reglas("qué asco el clima")
    assert (v.hostil, v.categoria, v.confianza) == (False, "ninguna", "baja") and "asco" in v.motivo


# --- Listas editables -------------------------------------------------------------------------------


def test_las_palabras_extra_se_marcan_y_se_les_aplican_las_mismas_normalizaciones():
    assert not marcado("sos un cabeza de termo")
    assert marcado("sos un CABEZA de t3rmo", extra=("cabeza de termo",))
    assert marcado("sos un Troll", extra=("troll",))


def test_las_palabras_permitidas_nunca_se_marcan():
    assert marcado("sos un idiota")
    assert not marcado("sos un idiota", permitidas=("idiota",))
    assert not marcado("sos un IDIOTA", permitidas=("Idiota",))
    assert marcado("sos un idiota y un pelotudo", permitidas=("idiota",))  # lo demás sigue valiendo


def test_una_palabra_permitida_tambien_permite_un_dominio():
    assert marcado("mirá https://instagram.com/reel/abc123")
    assert not marcado("mirá https://instagram.com/reel/abc123", permitidas=("instagram.com",))
    assert not marcado("mirá https://www.flacso.edu.uy/evento")  # el propio ya está permitido


def test_limpiar_traduce_ofuscaciones_sin_romper_palabras_normales():
    assert limpiar("P3lotudooo, SOS un idiota!") == ["pelotudo", "sos", "un", "idiota"]
    assert limpiar("Hola! ¿Cómo andás? Año 2026") == ["hola", "como", "andas", "ano", "2026"]
    assert limpiar("@usuario hola") == ["hola"]  # las menciones no se «traducen» ni cuentan como palabras
    assert limpiar("4to piso") == ["ato", "piso"]  # traducir de más es inofensivo: solo sirve para comparar


# --- Combinación de capas ---------------------------------------------------------------------------


def _v(categoria="insulto", confianza="media", fuentes=("reglas",), motivo="m", hostil=True):
    return Veredicto(hostil, categoria, confianza, motivo, fuentes)


def test_si_cualquier_capa_lo_marca_se_marca_y_se_anotan_todas_las_que_coincidieron():
    reglas, ia = _v(fuentes=("reglas",), motivo="Reglas: insulto"), _v(fuentes=("IA",), motivo="Insulta")
    v = combinar([reglas, ia])
    assert es_sospechoso(v) and v.fuentes == ("reglas", "IA")
    assert v.confianza == "alta"  # dos capas independientes coinciden: sube
    assert v.motivo == "Reglas: insulto | Insulta"


def test_una_sola_capa_conserva_su_confianza_y_la_otra_opinion_no_hostil_no_suma_fuente():
    solo = combinar([_v(confianza="media"), Veredicto(False, "ninguna", "alta", "", ("IA",))])
    assert solo.confianza == "media" and solo.fuentes == ("reglas",)


def test_ante_un_empate_manda_la_categoria_mas_grave():
    v = combinar([_v("spam", "alta"), _v("amenaza", "alta", ("IA",)), _v("insulto", "alta", ("IA",))])
    assert v.categoria == "amenaza"


def test_si_ninguna_lo_marca_no_se_marca_y_sin_opiniones_no_hay_veredicto():
    assert not es_sospechoso(combinar([Veredicto(False, "ninguna", "alta"), _v(confianza="baja")]))
    assert combinar([]) is None


class IAFalsa:
    def __init__(self, veredicto=None, falla=None):
        self.veredicto, self.falla, self.llamadas = veredicto, falla, 0

    async def evaluar(self, texto):
        self.llamadas += 1
        if self.falla:
            raise self.falla
        return self.veredicto


IA_MARCA = Veredicto(True, "odio", "alta", "Discrimina.", ("IA",))


async def test_si_las_reglas_son_contundentes_no_se_gasta_la_ia():
    ia = IAFalsa(IA_MARCA)
    v = await ClasificadorMixto(ia).evaluar("Sos un pelotudo")
    assert v.fuentes == ("reglas",) and ia.llamadas == 0


async def test_si_las_reglas_dudan_la_ia_opina_y_se_unen():
    ia = IAFalsa(Veredicto(True, "insulto", "media", "Ataca.", ("IA",)))
    v = await ClasificadorMixto(ia).evaluar("pelotudo")  # reglas: media
    assert es_sospechoso(v) and v.fuentes == ("reglas", "IA") and v.confianza == "alta" and ia.llamadas == 1


async def test_si_las_reglas_no_ven_nada_pero_la_ia_si_se_marca_por_la_ia():
    v = await ClasificadorMixto(IAFalsa(IA_MARCA)).evaluar("Su postura es una vergüenza moral absoluta")
    assert es_sospechoso(v) and v.fuentes == ("IA",)


async def test_si_la_ia_falla_las_reglas_siguen_sirviendo():
    v = await ClasificadorMixto(IAFalsa(falla=RuntimeError("sin cuota"))).evaluar("pelotudo")
    assert es_sospechoso(v) and v.fuentes == ("reglas",)


async def test_si_falla_la_ia_y_las_reglas_no_vieron_nada_el_error_sube():
    with pytest.raises(RuntimeError):
        await ClasificadorMixto(IAFalsa(falla=RuntimeError("sin cuota"))).evaluar("Qué buen programa, gracias por todo")


async def test_sin_ia_las_reglas_moderan_solas():
    mixto = ClasificadorMixto(None)
    assert es_sospechoso(await mixto.evaluar("Sos un pelotudo"))
    assert await mixto.evaluar("Qué buen programa, gracias por todo") is None


async def test_la_ia_que_no_opina_no_cambia_lo_que_dicen_las_reglas():
    v = await ClasificadorMixto(IAFalsa(None)).evaluar("pelotudo")
    assert es_sospechoso(v) and v.fuentes == ("reglas",)


async def test_las_listas_editables_llegan_al_clasificador():
    mixto = ClasificadorMixto(None, extra=("cabeza de termo",), permitidas=("idiota",))
    assert es_sospechoso(await mixto.evaluar("sos un cabeza de termo, mal"))
    assert await mixto.evaluar("sos un idiota") is None or not es_sospechoso(await mixto.evaluar("sos un idiota"))


# --- Estadísticas por capa --------------------------------------------------------------------------


async def test_las_estadisticas_cuentan_aciertos_y_falsas_alarmas_por_capa(tmp_path):
    store = ModeracionStore(f"sqlite+aiosqlite:///{tmp_path / 'e.db'}")
    try:
        filas = [("c1", "reglas,IA", "oculto"), ("c2", "reglas", "eliminado"), ("c3", "reglas", "falsa_alarma"),
                 ("c4", "IA", "mostrado"), ("c5", "IA", "pendiente"), ("c6", "", "oculto")]
        for cid, fuentes, estado in filas:
            await store.crear(cid, "P1", "texto", "insulto", "", "aviso", fuentes)
            if estado != "pendiente":
                await store.transicion(cid, "pendiente", estado, "ana")
        e = await store.estadisticas()
        assert e == {"reglas": {"aciertos": 2, "falsas": 1, "pendientes": 0},
                     "IA": {"aciertos": 1, "falsas": 1, "pendientes": 1}}
    finally:
        await store.close()


def test_el_panel_muestra_quien_detecto_y_la_precision_de_cada_capa():
    items = [{"comentario_id": "c1", "publicacion_id": "P1", "texto": "Sos un pelotudo", "categoria": "insulto",
              "motivo": "Reglas: insulto", "estado": "pendiente", "creado": "2026-11-03 10:00", "decidido_por": "",
              "fuentes": "reglas,IA"}]
    estadisticas = {"reglas": {"aciertos": 3, "falsas": 1, "pendientes": 0}, "IA": {"aciertos": 0, "falsas": 0, "pendientes": 2}}
    html = vista_moderacion(SesionVista("admin", "admin", "tok"), items, True, estadisticas=estadisticas)
    assert "Detectado por: reglas + IA" in html and "Cómo acierta cada capa" in html
    assert "75 %" in html and "—" in html  # reglas: 3 de 4; IA: todavía sin decisiones
    assert "Cómo acierta cada capa" not in vista_moderacion(SesionVista("admin", "admin", "tok"), items, True)


def test_las_listas_de_palabras_se_editan_desde_el_panel():
    assert EDITABLES["moderacion_palabras_extra"].tipo == "texto"
    assert EDITABLES["moderacion_palabras_permitidas"].grupo == "Instagram"


def test_el_panel_escapa_el_rotulo_de_un_estado_desconocido():
    items = [{"comentario_id": "c1", "publicacion_id": "P1", "texto": "t", "categoria": "insulto", "motivo": "",
              "estado": "<b>raro</b>", "creado": "2026-11-03 10:00", "decidido_por": "", "fuentes": ""}]
    html = vista_moderacion(SesionVista("admin", "admin", "tok"), items, True)
    assert "&lt;b&gt;raro&lt;/b&gt;" in html and "<b>raro</b>" not in html
