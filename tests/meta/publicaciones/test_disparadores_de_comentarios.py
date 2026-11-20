"""Comentarios públicos: palabras clave, lectura del webhook y el recorrido hasta el privado."""

import pytest
import httpx

from asistente.application.comentarios import validar_disparador
from asistente.domain.comentarios import Disparador, normalizar, resolver
from asistente.infrastructure.meta.comentarios import ComentarioStore, DisparadorStore, normalizar_comentarios
from asistente.infrastructure.meta.models import MetaCuenta
from dobles_comentarios import GENERO, INFANCIAS, SALUD, POR_DEFECTO, LISTA_INAU
from helpers import ScriptLLM, armar
from helpers import ScriptLLM, armar


# --- Reglas ----------------------------------------------------------------------------------------


def test_normaliza_tildes_mayusculas_emojis_y_signos():
    assert normalizar("¡GÉNERO!! 🙌") == "genero"


@pytest.mark.parametrize("texto", ["Género", "genero 🙌", "quiero saber de GÉNERO por favor", "¿genero?"])
def test_la_palabra_clave_se_reconoce_en_cualquier_forma(texto):
    d = resolver(texto, "P9", [GENERO])
    assert d.accion == "responder" and d.disparador is GENERO


def test_no_coincide_por_fragmentos():
    assert resolver("generoso aporte", "P9", [GENERO]).accion == "ignorar"


def test_gana_la_frase_mas_especifica():
    amplio = Disparador("salud", ("salud",), "buscar_programas", {"consulta": "salud"})
    assert resolver("salud mental", "P1", [amplio, SALUD]).disparador is SALUD


def test_la_palabra_de_la_publicacion_gana_a_la_global():
    propia = Disparador("g-p1", ("género",), "buscar_programas", {"consulta": "género"}, publicacion="P1")
    assert resolver("género", "P1", [GENERO, propia]).disparador is propia
    assert resolver("género", "P2", [GENERO, propia]).disparador is GENERO


def test_palabras_de_otra_publicacion_no_aplican():
    propia = Disparador("g-p1", ("género",), "ficha_programa", {"programa": "X"}, publicacion="P1")
    assert resolver("género", "P2", [propia]).accion == "ignorar"


def test_dos_destinos_distintos_con_la_misma_fuerza_piden_aclarar():
    assert resolver("género infancias", "P1", [GENERO, INFANCIAS]).accion == "aclarar"


def test_un_pedido_generico_usa_el_programa_de_la_publicacion():
    assert resolver("Info!", "P1", [POR_DEFECTO]).disparador is POR_DEFECTO


def test_un_pedido_generico_sin_programa_asociado_pregunta():
    assert resolver("más info", "P2", [POR_DEFECTO]).accion == "aclarar"


@pytest.mark.parametrize("texto", ["Felicitaciones 👏", "Qué lindo", "", "   ", "🙌🙌"])
def test_comentarios_sociales_no_abren_nada(texto):
    assert resolver(texto, "P1", [GENERO, POR_DEFECTO]).accion == "ignorar"


def test_un_comentario_largo_es_un_debate_y_no_se_interpreta():
    assert resolver("me parece que el género es un tema " * 3, "P1", [GENERO]).accion == "ignorar"


def test_un_disparador_inactivo_no_cuenta():
    apagado = Disparador("g", ("género",), "ficha_programa", {"programa": "X"}, activo=False)
    assert resolver("género", "P1", [apagado]).accion == "ignorar"


def test_validar_disparador_cuando_es_invalido_dice_por_que():
    assert validar_disparador(GENERO) is None
    assert "una de" in validar_disparador(Disparador("x", ("a",), "pedir_informacion"))
    assert "parámetros" in validar_disparador(Disparador("x", ("a",), "ficha_programa", {"aspecto": "nada"}))
    assert "publicación" in validar_disparador(Disparador("x", (), "ficha_programa", {}))


# --- Webhook ---------------------------------------------------------------------------------------

CUENTA = MetaCuenta("instagram", "ig1", "t", "s", "v", "v26.0")


def _payload(**valor):
    base = {"id": "c1", "text": "Género", "from": {"id": "u1"}, "media": {"id": "P1"}}
    return {"object": "instagram", "entry": [{"id": "ig1", "time": 1790000000, "changes": [
        {"field": "comments", "value": {**base, **valor}}]}]}


def test_lee_un_comentario_nuevo():
    [c] = normalizar_comentarios(_payload(), CUENTA)
    assert (c.comentario_id, c.publicacion_id, c.user_id, c.texto) == ("c1", "P1", "u1", "Género")
    assert c.conversation_id == "instagram:ig1:u1"


@pytest.mark.parametrize("valor", [
    {"from": {"id": "ig1"}},  # nuestra propia respuesta: evita el bucle
    {"parent_id": "c0"},  # respuesta dentro de un hilo
    {"text": "  "}, {"text": None}, {"media": {}}, {"id": ""},
])
def test_descarta_lo_que_no_es_un_pedido_de_otra_persona(valor):
    assert normalizar_comentarios(_payload(**valor), CUENTA) == []


def test_lee_la_forma_de_instagram_login_con_field_y_value_en_la_entrada():
    directo = {"object": "instagram", "entry": [{"id": "ig1", "time": 1790000000, "field": "comments", "value": {
        "id": "c9", "text": "Info", "from": {"id": "u2", "username": "x"}, "media": {"id": "P1"}}}]}
    [c] = normalizar_comentarios(directo, CUENTA)
    assert (c.comentario_id, c.user_id, c.texto) == ("c9", "u2", "Info")


def test_lee_comment_id_de_la_forma_unified_login():
    [c] = normalizar_comentarios(_payload(id=None, comment_id="c7"), CUENTA)
    assert c.comentario_id == "c7"


def test_ignora_otros_objetos_cuentas_y_campos():
    assert normalizar_comentarios({"object": "page"}, CUENTA) == []
    assert normalizar_comentarios("x", CUENTA) == []
    ajena = _payload()
    ajena["entry"][0]["id"] = "otra"
    assert normalizar_comentarios(ajena, CUENTA) == []
    otro = _payload()
    otro["entry"][0]["changes"][0]["field"] = "mentions"
    assert normalizar_comentarios(otro, CUENTA) == []
    assert normalizar_comentarios(_payload(), MetaCuenta("messenger", "ig1", "t", "s", "v", "v1.0")) == []


# --- Recorrido completo ----------------------------------------------------------------------------


async def test_disparadores_se_guardan_reemplazan_y_se_quitan(tmp_path):
    store = DisparadorStore(f"sqlite+aiosqlite:///{tmp_path / 'd.db'}")
    try:
        await store.guardar(GENERO)
        await store.guardar(Disparador("genero", ("equidad",), "ficha_programa", {"programa": "X"}, activo=False))
        [d] = await store.listar()
        assert d.palabras == ("equidad",) and d.parametros == {"programa": "X"} and not d.activo
        assert await store.activos() == []
        assert await store.quitar("genero") and not await store.quitar("genero")
    finally:
        await store.close()


async def test_el_webhook_firmado_guarda_el_comentario_antes_de_responder(tmp_path):
    import hashlib
    import hmac
    import json
    from types import SimpleNamespace

    import httpx

    from asistente.config import Settings
    from asistente.infrastructure.meta.store import MetaEventStore
    from asistente.interfaces.meta.http import create_app
    from asistente.interfaces.meta.worker import ConsumidorMeta
    from asistente.meta_container import MetaRuntime

    url = f"sqlite+aiosqlite:///{tmp_path / 'w.db'}"
    store, comentarios = MetaEventStore(url), ComentarioStore(url)
    cuenta = MetaCuenta("instagram", "ig1", "token", "secreto", "verificar", "v26.0")

    async def noop():
        pass

    runtime = MetaRuntime(SimpleNamespace(start=noop, close=noop), store, {"instagram": cuenta}, {},
                          ConsumidorMeta(None, store, {}), comentarios=comentarios)
    runtime.consumidor.iniciar = lambda: None
    app = create_app(Settings(_env_file=None), runtime)
    cuerpo = json.dumps(_payload()).encode()
    firma = "sha256=" + hmac.new(b"secreto", cuerpo, hashlib.sha256).hexdigest()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://prueba") as http:
            sin_firma = await http.post("/meta/instagram/webhook", content=cuerpo)
            assert sin_firma.status_code == 403 and await comentarios.recuentos() == {}
            ok = await http.post("/meta/instagram/webhook", content=cuerpo, headers={"X-Hub-Signature-256": firma})
            assert ok.json() == {"accepted": 1}
            assert await comentarios.recuentos() == {"pending": 1}
    finally:
        await store.close()
        await comentarios.close()


COMENTARIOS_INAU = ["Me interesa", "Información", "Más información (correo)", "Me interesa la info. Gracias!",
                    "Más información", "Info. Muchas gracias", "Info, por favor."]


@pytest.mark.parametrize("texto", COMENTARIOS_INAU)
def test_los_pedidos_de_info_de_esa_publicacion_usan_su_lista_de_propuestas(texto):
    assert resolver(texto, "P1", [LISTA_INAU]).disparador is LISTA_INAU


def test_en_otra_publicacion_ese_mismo_pedido_solo_pregunta():
    assert resolver("Me interesa", "P2", [LISTA_INAU]).accion == "aclarar"


def test_validar_lista_de_propuestas_cuando_tiene_menos_de_dos_o_sin_lista_rechaza():
    assert validar_disparador(LISTA_INAU) is None
    una = Disparador("x", (), "elegir_programa", {"programas": ["Solo una"]}, publicacion="P1")
    assert "parámetros" in validar_disparador(una)
    assert "parámetros" in validar_disparador(Disparador("x", (), "elegir_programa", {}, publicacion="P1"))


def test_el_modelo_no_ve_ni_puede_elegir_la_lista_de_propuestas():
    agente, _, _ = armar(ScriptLLM())
    catalogo = agente._catalogo
    assert "elegir_programa" not in [spec.name for spec in catalogo.specs()]
    assert not catalogo.contiene("elegir_programa")


def test_el_correo_y_el_telefono_del_comentario_no_se_guardan():
    [c] = normalizar_comentarios(_payload(text="Más información paulacurras28@gmail.com o 099123456"), CUENTA)
    assert "@" not in c.texto and "099123456" not in c.texto and "(correo)" in c.texto
    assert resolver(c.texto, "P1", [POR_DEFECTO]).accion == "responder"  # sigue siendo un pedido


# Comentarios reales de otras publicaciones de FLACSO (reportados el 02/11/2026).
@pytest.mark.parametrize("texto", [
    "Me pasas información trabajo en inau", "Agradezco más información por favor.", "Info. Gracias",
    "Hola, me podrán informar? Me interesa sobre la imagen número 7. Gracias", "Quiero recibir información, por favor",
    "Información 💗", "Información!", "Informes", "Me escribís por privado?", "Pasame el link por DM",
])
def test_pedidos_reales_de_informacion_se_reconocen(texto):
    assert resolver(texto, "P9", []).accion == "aclarar"  # sin programa asociado: pregunta, no ignora


@pytest.mark.parametrize("texto", ["👏👏", "Felicitaciones", "Muy buena propuesta, gracias!", "@amiga mirá esto"])
def test_los_comentarios_sociales_reales_siguen_sin_abrir_nada(texto):
    assert resolver(texto, "P9", []).accion == "ignorar"


SEMINARIOS = Disparador("seminarios-nov", (), "proximas_convocatorias", {"tipo": "seminario"}, publicacion="P7")


def test_una_publicacion_de_categoria_usa_las_proximas_convocatorias_de_ese_tipo():
    assert validar_disparador(SEMINARIOS) is None
    d = resolver("Hola, me podrán informar? Me interesa sobre la imagen número 7. Gracias", "P7", [SEMINARIOS])
    assert d.disparador is SEMINARIOS
