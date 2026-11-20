"""Comentarios públicos: palabras clave, lectura del webhook y el recorrido hasta el privado."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from asistente.application.comentarios import AtenderComentario, Comentario, validar_disparador
from asistente.application.llm import Message
from asistente.application.ports import Sesion
from asistente.application.respuesta import Opcion
from asistente.domain.comentarios import Disparador, normalizar, resolver
from asistente.domain.consulta_informacion import DatosContacto, EtapaInformacion, ProcesoInformacion
from asistente.domain.conversacion import EstadoConversacion
from asistente.infrastructure.meta.comentarios import (
    ComentarioMeta, ComentarioStore, DisparadorStore, normalizar_comentarios,
)
from asistente.infrastructure.meta.models import MetaCuenta, ResultadoEnvio
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from helpers import RepoProgramas, ScriptLLM, armar, oferta, resumen

GENERO = Disparador("genero", ("género", "Genero e infancias"), "ficha_programa",
                    {"programa": "Maestría en Género"})
INFANCIAS = Disparador("infancias", ("infancias",), "ficha_programa", {"programa": "Diploma en Infancias"})
SALUD = Disparador("salud", ("salud mental",), "buscar_programas", {"consulta": "salud mental"})
POR_DEFECTO = Disparador("post-1", (), "ficha_programa", {"programa": "Maestría en Género"}, publicacion="P1")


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


def test_validacion_de_disparadores():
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


class RepoFijo:
    def __init__(self, *ds):
        self.ds = list(ds)

    async def activos(self):
        return [d for d in self.ds if d.activo]


class ClienteFalso:
    def __init__(self, privado="enviada", publico="enviada"):
        self.resultados = {"privado": privado, "publico": publico}
        self.enviados = []

    async def responder_privado(self, comentario_id, texto):
        self.enviados.append(("privado", comentario_id, texto))
        return ResultadoEnvio(self.resultados["privado"], "m1" if self.resultados["privado"] == "enviada" else "")

    async def responder_publico(self, comentario_id, texto):
        self.enviados.append(("publico", comentario_id, texto))
        return ResultadoEnvio(self.resultados["publico"], "r1" if self.resultados["publico"] == "enviada" else "")


def _programas():
    return RepoProgramas(
        [resumen(7, "Maestría en Género", "maestria", "https://flacso.edu.uy/m/")],
        ofertas=[oferta(7, "Maestría en Género", "maestria", True, url="https://flacso.edu.uy/m/")],
    )


def _comentario(id="c1", texto="Género", publicacion="P1", edad=timedelta(minutes=1)):
    return ComentarioMeta(id, "instagram", "ig1", "u1", publicacion, texto, datetime.now(UTC) - edad)


async def _armar(tmp_path, cliente, *disparadores, enviar=True):
    url = f"sqlite+aiosqlite:///{tmp_path / 'c.db'}"
    sesiones = SqlSessionStore(url)
    agente, _, _ = armar(ScriptLLM(), programas=_programas(), store=sesiones)  # sin IA: no debe llamarse
    store = ComentarioStore(url)
    consumidor = ConsumidorComentarios(
        AtenderComentario(agente, RepoFijo(*disparadores)), store, {"instagram": cliente},
        sesiones=sesiones, enviar=enviar,
    )
    return consumidor, store, sesiones


async def _correr(consumidor):
    while await consumidor.paso():
        pass


async def test_un_fallo_al_preparar_comentario_no_guarda_el_turno(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    comentario = _comentario()
    anterior = Sesion(history=[Message(role='assistant', text='Turno anterior')])
    try:
        await sesiones.save(comentario.conversation_id, anterior)
        await store.guardar([comentario])
        with closing(sqlite3.connect(tmp_path / 'c.db')) as conn, conn:
            conn.execute("""
                CREATE TRIGGER fallar_preparacion BEFORE UPDATE ON meta_comentarios
                WHEN NEW.status = 'prepared'
                BEGIN SELECT RAISE(ABORT, 'falló la preparación'); END
            """)
        await _correr(consumidor)
        assert await store.estado(comentario.comentario_id) == 'review'
        assert await sesiones.load(comentario.conversation_id) == anterior
        assert not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()


async def test_un_comentario_no_pisa_el_pedido_activo_por_dm(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    comentario = _comentario()
    anterior = Sesion(
        estado=EstadoConversacion(informacion=ProcesoInformacion(EtapaInformacion.RECOPILANDO, DatosContacto())),
        history=[Message(role='assistant', text='¿Cuál es su nombre?')],
        opciones=(Opcion('Cancelar'),),
    )
    try:
        await sesiones.save(comentario.conversation_id, anterior)
        await store.guardar([comentario])
        await _correr(consumidor)
        assert await store.estado(comentario.comentario_id) == 'ignored'
        assert await sesiones.load(comentario.conversation_id) == anterior
        assert not cliente.enviados
    finally:
        await store.close()
        await sesiones.close()


@pytest.mark.parametrize('estado', ['done', 'simulated', 'ignored', 'expired', 'resolved'])
async def test_comentario_terminal_vacia_texto_y_respuestas(tmp_path, estado):
    archivo = tmp_path / 'c.db'
    store = ComentarioStore(f'sqlite+aiosqlite:///{archivo}')
    try:
        await store.guardar([_comentario()])
        await store.preparar('c1', 'respuesta privada', 'respuesta pública')
        if estado in ('done', 'simulated'):
            envio = 'simulada' if estado == 'simulated' else 'enviada'
            await store.resultado('c1', 'privado', envio)
            await store.resultado('c1', 'publico', envio)
        elif estado == 'resolved':
            await store.resultado('c1', 'privado', 'rechazada')
            assert await store.cerrar_revision('c1')
        else:
            await store.marcar('c1', estado, '')
        with closing(sqlite3.connect(archivo)) as conn:
            assert conn.execute('SELECT status, texto, privado, publico FROM meta_comentarios').fetchone() == (
                estado, '', '', '',
            )
    finally:
        await store.close()


async def test_palabra_clave_manda_la_ficha_por_privado_y_despues_responde_en_el_comentario(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        (tipo1, id1, privado), (tipo2, id2, publico) = cliente.enviados
        assert (tipo1, id1, tipo2, id2) == ("privado", "c1", "publico", "c1")
        assert privado.startswith("Hola, vimos su comentario en nuestra publicación.")
        assert "Maestría en Género" in privado and "La preinscripción está abierta." in privado
        assert publico == "Le enviamos un mensaje privado con la información."
        assert await store.estado("c1") == "done"
        # La conversación sigue con contexto: el foco quedó guardado para la respuesta de la persona.
        sesion = await sesiones.load("instagram:ig1:u1")
        assert sesion.estado.foco.nombre == "Maestría en Género"
        assert sesion.history[0].text == "(comentario en una publicación)"
    finally:
        await store.close()
        await sesiones.close()


async def test_un_reintento_del_webhook_no_repite_nada(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        assert await store.guardar([_comentario()]) == 1
        await _correr(consumidor)
        assert await store.guardar([_comentario()]) == 0
        await _correr(consumidor)
        assert len(cliente.enviados) == 2
    finally:
        await store.close()
        await sesiones.close()


async def test_un_comentario_social_no_envia_nada(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario(texto="Felicitaciones 👏")])
        await _correr(consumidor)
        assert cliente.enviados == [] and await store.estado("c1") == "ignored"
    finally:
        await store.close()
        await sesiones.close()


async def test_pedido_generico_sin_programa_pregunta_con_el_menu(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario(texto="info")])
        await _correr(consumidor)
        privado = cliente.enviados[0][2]
        assert "¿Sobre qué le gustaría consultar?" in privado and "1. Ver posgrados" in privado
        assert privado.endswith("Responda con el número de la opción.")
        assert (await sesiones.load("instagram:ig1:u1")).opciones  # «2» o un botón se entienden después
    finally:
        await store.close()
        await sesiones.close()


async def test_si_el_privado_es_rechazado_no_se_publica_nada_y_queda_para_revisar(tmp_path):
    cliente = ClienteFalso(privado="rechazada")
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert [e[0] for e in cliente.enviados] == ["privado"]
        assert await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_si_el_privado_es_incierto_no_se_reenvia_ni_se_publica(tmp_path):
    cliente = ClienteFalso(privado="incierta")
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        await _correr(consumidor)
        assert [e[0] for e in cliente.enviados] == ["privado"] and await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_si_falla_la_respuesta_publica_no_se_repite_el_privado(tmp_path):
    cliente = ClienteFalso(publico="rechazada")
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        await _correr(consumidor)
        assert [e[0] for e in cliente.enviados] == ["privado", "publico"]
        assert await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_comentario_vencido_no_se_atiende(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO)
    try:
        await store.guardar([_comentario(edad=timedelta(hours=30))])
        await _correr(consumidor)
        assert cliente.enviados == [] and await store.estado("c1") == "expired"
    finally:
        await store.close()
        await sesiones.close()


async def test_en_ensayo_no_se_envia_nada(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, GENERO, enviar=False)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert cliente.enviados == [] and await store.estado("c1") == "simulated"
    finally:
        await store.close()
        await sesiones.close()


async def test_un_envio_interrumpido_pasa_a_revision_al_reiniciar(tmp_path):
    consumidor, store, sesiones = await _armar(tmp_path, ClienteFalso(), GENERO)
    try:
        await store.guardar([_comentario()])
        await store.reclamar()
        await store.recuperar_interrumpidos()
        assert await store.estado("c1") == "review"
    finally:
        await store.close()
        await sesiones.close()


async def test_un_programa_que_no_existe_en_el_sitio_no_rompe_el_privado(tmp_path):
    roto = Disparador("x", ("género",), "ficha_programa", {"programa": "Programa que no existe"})
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, roto)
    try:
        await store.guardar([_comentario()])
        await _correr(consumidor)
        assert cliente.enviados[0][0] == "privado" and "Hola, vimos su comentario" in cliente.enviados[0][2]
    finally:
        await store.close()
        await sesiones.close()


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


# --- Publicación que presenta varias propuestas (caso real: convenio con INAU) ----------------------

PROPUESTAS = ["Infancias y Adolescencias desde los derechos humanos", "Salud Mental, Subjetividad y Trabajo",
              "Herramientas de IA para la Enseñanza", "Género, interseccionalidad y derechos humanos"]
LISTA_INAU = Disparador("inau", (), "elegir_programa", {"programas": PROPUESTAS}, publicacion="P1")
# Comentarios reales de esa publicación (el correo ya llega enmascarado: ver normalizar_comentarios).
COMENTARIOS_INAU = ["Me interesa", "Información", "Más información (correo)", "Me interesa la info. Gracias!",
                    "Más información", "Info. Muchas gracias", "Info, por favor."]


@pytest.mark.parametrize("texto", COMENTARIOS_INAU)
def test_los_pedidos_de_info_de_esa_publicacion_usan_su_lista_de_propuestas(texto):
    assert resolver(texto, "P1", [LISTA_INAU]).disparador is LISTA_INAU


def test_en_otra_publicacion_ese_mismo_pedido_solo_pregunta():
    assert resolver("Me interesa", "P2", [LISTA_INAU]).accion == "aclarar"


def test_validacion_de_la_lista_de_propuestas():
    assert validar_disparador(LISTA_INAU) is None
    una = Disparador("x", (), "elegir_programa", {"programas": ["Solo una"]}, publicacion="P1")
    assert "parámetros" in validar_disparador(una)
    assert "parámetros" in validar_disparador(Disparador("x", (), "elegir_programa", {}, publicacion="P1"))


def _programas_inau():
    tipos = ["diploma", "diplomado", "seminario", "especializacion"]
    return RepoProgramas([resumen(i + 1, n, t) for i, (n, t) in enumerate(zip(PROPUESTAS, tipos))])


async def test_la_lista_se_manda_numerada_y_el_numero_se_entiende_despues(tmp_path):
    from asistente.application.seleccion import resolver_opcion

    url = f"sqlite+aiosqlite:///{tmp_path / 'l.db'}"
    sesiones = SqlSessionStore(url)
    agente, _, _ = armar(ScriptLLM(), programas=_programas_inau(), store=sesiones)
    store = ComentarioStore(url)
    cliente = ClienteFalso()
    consumidor = ConsumidorComentarios(AtenderComentario(agente, RepoFijo(LISTA_INAU)), store,
                                       {"instagram": cliente}, sesiones=sesiones, enviar=True)
    try:
        await store.guardar([_comentario(texto="Me interesa")])
        await _correr(consumidor)
        privado = cliente.enviados[0][2]
        assert privado.startswith("Hola, vimos su comentario en nuestra publicación. Esa publicación presenta")
        assert "Esto es lo que encontramos" not in privado
        for numero, nombre in enumerate(PROPUESTAS, 1):
            assert f"{numero}. {nombre}" in privado
        assert privado.endswith("Responda con el número de la opción.") and len(privado) <= 1000
        sesion = await sesiones.load("instagram:ig1:u1")
        assert resolver_opcion("2", sesion.opciones).titulo == PROPUESTAS[1]
        assert resolver_opcion("la tercera", sesion.opciones).titulo == PROPUESTAS[2]
    finally:
        await store.close()
        await sesiones.close()


async def test_la_lista_omite_lo_que_no_esta_en_el_sitio_y_sin_nada_cae_al_menu(tmp_path):
    agente, _, _ = armar(ScriptLLM(), programas=_programas_inau())
    atender = AtenderComentario(agente, RepoFijo(Disparador(
        "x", (), "elegir_programa", {"programas": [PROPUESTAS[0], "No existe", "Tampoco"]}, publicacion="P1")))
    parcial = await atender.ejecutar(Comentario("c1", "P1", "instagram:ig1:u1", "u1", "Info"))
    assert [o.titulo for o in parcial.privado.opciones] == [PROPUESTAS[0]]
    vacia = AtenderComentario(agente, RepoFijo(Disparador(
        "y", (), "elegir_programa", {"programas": ["No existe", "Tampoco"]}, publicacion="P1")))
    r = await vacia.ejecutar(Comentario("c2", "P1", "instagram:ig1:u2", "u2", "Info"))
    assert "¿Sobre qué le gustaría consultar?" in r.privado.texto


def test_el_modelo_no_ve_ni_puede_elegir_la_lista_de_propuestas():
    agente, _, _ = armar(ScriptLLM())
    catalogo = agente._catalogo
    assert "elegir_programa" not in [spec.name for spec in catalogo.specs()]
    assert not catalogo.contiene("elegir_programa")


async def test_quien_vuelve_a_comentar_la_misma_publicacion_no_recibe_otro_privado(tmp_path):
    cliente = ClienteFalso()
    consumidor, store, sesiones = await _armar(tmp_path, cliente, POR_DEFECTO)
    try:
        await store.guardar([_comentario("c1", "Me interesa")])
        await _correr(consumidor)
        await store.guardar([_comentario("c2", "Más información")])
        await _correr(consumidor)
        assert len(cliente.enviados) == 2  # el privado y la pública del primero; nada del segundo
        assert await store.estado("c2") == "ignored"
        otra = ComentarioMeta("c3", "instagram", "ig1", "u1", "P2", "Más información", datetime.now(UTC))
        await store.guardar([otra])
        await _correr(consumidor)
        assert len(cliente.enviados) == 4  # otra publicación: sí se atiende
    finally:
        await store.close()
        await sesiones.close()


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
