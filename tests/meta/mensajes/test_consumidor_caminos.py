"""`ConsumidorMeta`: ciclo de vida, entrega por partes y foco por programa. SQLite en memoria, sin red."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from dobles_meta import ChatFicticio, TransporteFicticio
from helpers import RepoProgramas, oferta, resumen
from test_meta_cola import evento

from asistente.application.respuesta import Opcion
from asistente.domain.ports import FuenteNoDisponible
from asistente.domain.programas import Categoria
from asistente.infrastructure.meta.store import MetaEventStore
from asistente.interfaces.meta.worker import ConsumidorMeta, codificar, decodificar
from asistente.interfaces.presentacion import MensajeBotones, MensajeLista, MensajeRespuestasRapidas, MensajeTexto


@pytest.fixture
async def store():
    s = MetaEventStore("sqlite+aiosqlite:///:memory:")
    yield s
    await s.close()


# --- codificar / decodificar -------------------------------------------------------------------


@pytest.mark.parametrize(
    "mensaje",
    [
        MensajeTexto("hola"),
        MensajeRespuestasRapidas("¿Cuál?", (Opcion("Uno", "1", corto="U"),)),
        MensajeBotones("Elija", (Opcion("Carta", url="https://x"),)),
        MensajeLista("", (Opcion("A", "a", detalle="d"),)),
    ],
)
def test_codificar_y_decodificar_devuelven_el_mismo_mensaje(mensaje):
    assert decodificar(codificar(mensaje)) == mensaje


# --- ciclo de vida -----------------------------------------------------------------------------


async def test_iniciar_arranca_una_sola_tarea_y_close_la_detiene(store):
    consumidor = ConsumidorMeta(ChatFicticio(), store, {}, pausa=0.001)
    assert not consumidor.activo()
    consumidor.iniciar()
    tarea = consumidor._tarea
    consumidor.iniciar()
    assert consumidor._tarea is tarea and consumidor.activo()
    await consumidor.close()
    assert not consumidor.activo() and consumidor._tarea is None


async def test_close_sin_haber_iniciado_no_hace_nada(store):
    consumidor = ConsumidorMeta(ChatFicticio(), store, {})
    await consumidor.close()
    assert not consumidor.activo() and consumidor._tarea is None


async def test_close_cuando_el_paso_no_termina_a_tiempo_lo_cancela(store):
    class ChatColgado:
        async def responder(self, mensaje, *, preparar):
            await asyncio.Event().wait()

    consumidor = ConsumidorMeta(ChatColgado(), store, {}, pausa=0.001)
    await store.guardar_eventos([evento()])
    consumidor.iniciar()
    await asyncio.sleep(0.05)
    await consumidor.close(espera=0.01)
    assert not consumidor.activo()


async def test_bucle_cuando_un_paso_lanza_lo_registra_y_sigue(store, caplog):
    consumidor = ConsumidorMeta(ChatFicticio(), store, {}, pausa=0.001)
    pasos = []

    async def paso():
        pasos.append(1)
        if len(pasos) == 1:
            raise RuntimeError("falla transitoria")
        return False

    consumidor.paso = paso
    consumidor.iniciar()
    await asyncio.sleep(0.05)
    await consumidor.close()
    assert len(pasos) >= 2
    assert "detenido temporalmente (RuntimeError)" in caplog.text


# --- entrega -----------------------------------------------------------------------------------


async def _preparado(store, mensajes, e=None):
    e = e or evento()
    await store.guardar_eventos([e])
    await store.reclamar()
    await store.preparar(e.key, [codificar(MensajeTexto(m)) for m in mensajes])
    return e


async def test_entregar_cuando_una_parte_ya_no_esta_pendiente_la_saltea(store):
    e = await _preparado(store, ["uno", "dos"])
    await store.reservar_parte(e.key, 0)
    await store.resultado_parte(e.key, 0, "enviada", "x")
    transporte = TransporteFicticio()
    consumidor = ConsumidorMeta(ChatFicticio(), store, {"messenger": transporte}, enviar=True)
    await consumidor.paso()
    assert [m.texto for _, m in transporte.enviados] == ["dos"]


async def test_entregar_cuando_la_ventana_vence_a_mitad_marca_expirado_y_corta(store):
    e = await _preparado(store, ["uno", "dos"])
    transporte = TransporteFicticio()
    consumidor = ConsumidorMeta(
        ChatFicticio(), store, {"messenger": transporte}, enviar=True,
        ahora=lambda: e.occurred_at + timedelta(hours=25),
    )
    await consumidor.paso()
    assert await store.estado(e.key) == "expired"
    assert transporte.enviados == []


async def test_entregar_cuando_otra_instancia_ya_reservo_la_parte_no_la_envia(store):
    e = await _preparado(store, ["uno"])
    await store.reservar_parte(e.key, 0)
    transporte = TransporteFicticio()
    consumidor = ConsumidorMeta(ChatFicticio(), store, {"messenger": transporte}, enviar=True)
    await consumidor.paso()
    assert transporte.enviados == []


async def test_entregar_cuando_el_transporte_lanza_deja_la_parte_incierta_y_corta(store):
    e = await _preparado(store, ["uno", "dos"])

    class Roto:
        async def enviar(self, usuario, mensaje):
            raise RuntimeError("red caída")

    consumidor = ConsumidorMeta(ChatFicticio(), store, {"messenger": Roto()}, enviar=True)
    await consumidor.paso()
    assert (await store.partes(e.key))[0]["status"] == "uncertain"
    assert await store.estado(e.key) == "review"


async def test_entregar_cuando_el_canal_no_tiene_cliente_deja_la_parte_incierta(store):
    e = await _preparado(store, ["uno"])
    await ConsumidorMeta(ChatFicticio(), store, {}, enviar=True).paso()
    assert (await store.partes(e.key))[0]["status"] == "uncertain"


async def test_entregar_cuando_graph_rechaza_la_primera_parte_no_envia_la_segunda(store):
    e = await _preparado(store, ["uno", "dos"])
    transporte = TransporteFicticio("rechazada")
    await ConsumidorMeta(ChatFicticio(), store, {"messenger": transporte}, enviar=True).paso()
    assert len(transporte.enviados) == 1
    assert await store.estado(e.key) == "review"


async def test_entregar_en_ensayo_marca_las_partes_como_simuladas(store):
    e = await _preparado(store, ["uno", "dos"])
    transporte = TransporteFicticio()
    await ConsumidorMeta(ChatFicticio(), store, {"messenger": transporte}, enviar=False).paso()
    assert transporte.enviados == []
    assert await store.estado(e.key) == "simulated"


# --- preparar: partición de listas y guardado de sesión ----------------------------------------


async def test_respuesta_con_lista_separa_la_introduccion_en_un_mensaje_de_texto(store):
    class ChatLista:
        async def responder(self, mensaje, *, preparar):
            from asistente.application.respuesta import Respuesta

            await preparar(Respuesta("Estas son las opciones", tuple(Opcion(f"P{i}", f"p{i}", detalle="d") for i in range(3))), None)

    e = evento()
    consumidor = ConsumidorMeta(ChatLista(), store, {})
    await store.guardar_eventos([e])
    await consumidor.paso()
    partes = await store.partes(e.key)
    tipos = [p["mensaje"]["tipo"] for p in partes]
    assert tipos[0] == "MensajeTexto" and "MensajeLista" in tipos
    assert partes[0]["mensaje"]["texto"] == "Estas son las opciones"


async def test_respuesta_con_sesion_la_guarda_junto_con_los_mensajes(store):
    from asistente.application.ports import Sesion
    from asistente.application.respuesta import Respuesta

    guardadas = []

    class Sesiones:
        async def guardar_en(self, conn, clave, sesion):
            guardadas.append((clave, sesion))

    class ChatConSesion:
        async def responder(self, mensaje, *, preparar):
            await preparar(Respuesta("hola"), Sesion())

    e = evento()
    await store.guardar_eventos([e])
    await ConsumidorMeta(ChatConSesion(), store, {}, sesiones=Sesiones()).paso()
    assert [clave for clave, _ in guardadas] == [e.conversation_id]


# --- foco por programa -------------------------------------------------------------------------


def _con_programas(store, repo):
    return ConsumidorMeta(ChatFicticio(), store, {}, programas=repo)


async def test_foco_sin_programa_o_sin_repositorio_es_none(store):
    assert await _con_programas(store, RepoProgramas())._foco("", "cualquiera") is None
    assert await ConsumidorMeta(ChatFicticio(), store, {})._foco("Maestría X", "cualquiera") is None


async def test_foco_cuando_el_programa_es_unico_devuelve_su_foco(store):
    repo = RepoProgramas([resumen(7, "Maestría en Educación", "maestria")], [oferta(7, "Maestría en Educación")])
    foco = await _con_programas(store, repo)._foco("Maestría en Educación", "cualquiera")
    assert (foco.categoria, foco.id) == (Categoria.OFERTA, 7)


async def test_foco_cuando_la_ficha_no_existe_es_none(store):
    repo = RepoProgramas([resumen(7, "Maestría en Educación", "maestria")], [])
    assert await _con_programas(store, repo)._foco("Maestría en Educación", "cualquiera") is None


async def test_foco_cuando_no_hay_un_unico_programa_es_none(store):
    repo = RepoProgramas([resumen(7, "Maestría A", "maestria"), resumen(8, "Maestría B", "maestria")], [])
    assert await _con_programas(store, repo)._foco("Maestría", "cualquiera") is None
    assert await _con_programas(store, repo)._foco("Inexistente", "cualquiera") is None


async def test_foco_cuando_el_sitio_no_responde_es_none(store):
    class Caido(RepoProgramas):
        async def listar(self):
            raise FuenteNoDisponible("caído")

    assert await _con_programas(store, Caido())._foco("Maestría X", "cualquiera") is None


async def test_entregar_cuando_la_reserva_se_pierde_en_la_carrera_no_envia(store, monkeypatch):
    e = await _preparado(store, ["uno"])

    async def perdida(key, parte):
        return False

    monkeypatch.setattr(store, "reservar_parte", perdida)
    transporte = TransporteFicticio()
    await ConsumidorMeta(ChatFicticio(), store, {"messenger": transporte}, enviar=True).paso()
    assert transporte.enviados == []


async def test_paso_despues_de_un_error_recupera_los_interrumpidos_antes_de_seguir(store):
    consumidor = ConsumidorMeta(ChatFicticio(), store, {})
    llamadas = []

    async def recuperar():
        llamadas.append(1)

    async def falla():
        raise RuntimeError("x")

    store.recuperar_interrumpidos = recuperar
    consumidor._procesar_paso = falla
    with pytest.raises(RuntimeError):
        await consumidor.paso()
    assert consumidor._recuperacion_pendiente is True
    consumidor._procesar_paso = lambda: asyncio.sleep(0, False)
    assert await consumidor.paso() is False
    assert llamadas == [1] and consumidor._recuperacion_pendiente is False


async def test_paso_con_evento_fuera_de_ventana_lo_expira_sin_llamar_al_chat(store):
    e = evento()
    chat = ChatFicticio()
    consumidor = ConsumidorMeta(chat, store, {}, ahora=lambda: e.occurred_at + timedelta(hours=30))
    await store.guardar_eventos([e])
    assert await consumidor.paso() is True
    assert await store.estado(e.key) == "expired" and chat.llamadas == []


async def test_paso_sin_trabajo_devuelve_falso(store):
    assert await ConsumidorMeta(ChatFicticio(), store, {}).paso() is False


async def test_bucle_cuando_hay_trabajo_no_espera_entre_pasos(store):
    consumidor = ConsumidorMeta(ChatFicticio(), store, {}, pausa=60)
    resultados = iter([True, True])

    async def paso():
        try:
            return next(resultados)
        except StopIteration:
            consumidor._cerrando = True
            return True

    consumidor.paso = paso
    await asyncio.wait_for(consumidor._bucle(), timeout=2)


async def test_paso_cuando_el_chat_lanza_deja_el_evento_en_revision(store, caplog):
    class ChatRoto:
        async def responder(self, mensaje, *, preparar):
            raise ValueError("contenido privado")

    e = evento()
    await store.guardar_eventos([e])
    assert await ConsumidorMeta(ChatRoto(), store, {}).paso() is True
    assert await store.estado(e.key) == "review"
    assert "contenido privado" not in caplog.text and "ValueError" in caplog.text


# --- anti-bucle ante saludos repetidos ----------------------------------------------------------


async def test_rafaga_de_saludos_repetidos_en_una_conversacion_deja_de_encolar_tras_el_umbral(store):
    base = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    saludo = "Hola, gracias por comunicarte."
    eventos = [
        replace(evento(id=f"m{i}", user="u1"), text=saludo, occurred_at=base + timedelta(seconds=i * 5))
        for i in range(1, 5)
    ]
    eventos.append(replace(evento(id="m5", user="u2"), text=saludo, occurred_at=base + timedelta(seconds=20)))

    await store.guardar_eventos(eventos)
    transporte = TransporteFicticio()
    consumidor = ConsumidorMeta(
        ChatFicticio(), store, {"messenger": transporte}, enviar=True,
        ahora=lambda: base + timedelta(seconds=25),
    )

    while await consumidor.paso():
        pass

    salidas_u1 = [m for usuario, m in transporte.enviados if usuario == "u1"]
    salidas_u2 = [m for usuario, m in transporte.enviados if usuario == "u2"]
    assert 1 <= len(salidas_u1) <= 2
    assert len(salidas_u2) == 1


async def test_saludo_repetido_se_recupera_con_mensaje_distinto_y_al_vencer_ventana(store):
    base = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    reloj = [base]
    saludo = "Hola, gracias por comunicarte."
    transporte = TransporteFicticio()
    consumidor = ConsumidorMeta(
        ChatFicticio(), store, {"messenger": transporte}, enviar=True, ahora=lambda: reloj[0],
    )

    async def procesar(id_evento: str, texto: str) -> None:
        await store.guardar_eventos([replace(evento(id=id_evento, user="u1"), text=texto, occurred_at=reloj[0])])
        while await consumidor.paso():
            pass

    for i in range(1, 4):
        await procesar(f"s{i}", saludo)
    assert len(transporte.enviados) == 2
    assert await store.estado("messenger:p1:message:s3") == "done"

    # Un mensaje distinto se procesa normalmente y reinicia la racha.
    reloj[0] = base + timedelta(seconds=10)
    await procesar("c1", "¿Cuánto sale la maestría?")
    assert len(transporte.enviados) == 3

    for i in range(4, 7):
        reloj[0] = base + timedelta(seconds=15)
        await procesar(f"s{i}", saludo)
    assert len(transporte.enviados) == 5

    # Al vencer la ventana de 30 s vuelve a responder al saludo.
    reloj[0] = base + timedelta(seconds=46)
    await procesar("s7", saludo)
    assert len(transporte.enviados) == 6


async def test_consultas_botones_y_confirmaciones_repetidos_no_se_cortan(store):
    from asistente.application.messages import PREFIJO_CONFIRMACION, VALOR_LEGADO_CONFIRMACION

    base = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    casos = [
        ("u_precio", "¿Cuánto sale?", "message"),
        ("u_consulta", "Quiero información sobre diplomas", "message"),
        ("u_boton", "Hola", "postback"),
        ("u_conf_prefijo", f"{PREFIJO_CONFIRMACION}abc", "postback"),
        ("u_conf_legada", VALOR_LEGADO_CONFIRMACION, "message"),
    ]
    eventos = [
        replace(
            evento(id=f"{usuario}-{i}", user=usuario),
            text=texto,
            tipo_entrada=tipo_entrada,
            occurred_at=base + timedelta(seconds=i * 2),
        )
        for usuario, texto, tipo_entrada in casos
        for i in range(1, 4)
    ]

    await store.guardar_eventos(eventos)
    transporte = TransporteFicticio()
    consumidor = ConsumidorMeta(
        ChatFicticio(), store, {"messenger": transporte}, enviar=True,
        ahora=lambda: base + timedelta(seconds=10),
    )

    while await consumidor.paso():
        pass

    for usuario, _, _ in casos:
        assert len([m for u, m in transporte.enviados if u == usuario]) == 3
