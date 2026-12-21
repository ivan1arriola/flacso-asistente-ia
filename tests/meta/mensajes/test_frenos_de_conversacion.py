"""Frenos del consumidor: pausa, conversaciones silenciadas por ráfaga o por bot, y el bucle del 21/12."""

from datetime import UTC, datetime, timedelta

import pytest
from dobles_meta import ChatFicticio, TelegramFalso, TransporteFicticio
from helpers import RepoProgramas, ScriptLLM, armar, elegir
from sqlalchemy import select

from asistente.application.guardrails import Limits
from asistente.infrastructure.meta.models import EventoMeta, ResultadoEnvio
from asistente.infrastructure.meta.silenciadas import SilenciadasStore
from asistente.infrastructure.meta.store import MetaEventStore, inbox
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.interfaces.meta.silenciadas import Silenciadas
from asistente.interfaces.meta.worker import ConsumidorMeta

T0 = datetime(2026, 12, 21, 17, 0, tzinfo=UTC)
BOT = "Hola, soy el asistente virtual de otra cuenta. En que puedo ayudarte hoy con tu consulta de siempre?"


def ev(n, *, user="u1", texto="una consulta cualquiera sobre las propuestas", t=T0, channel="instagram", account="ig1",
       tipo=""):
    return EventoMeta(key=f"{channel}:{account}:message:{n}", event_id=f"m{n}", channel=channel, account_id=account,
                      user_id=user, text=texto, occurred_at=t, tipo_entrada=tipo)


class Mundo:
    def __init__(self, url):
        self.url = url
        self.reloj = [T0 + timedelta(hours=10)]
        self.telegram = TelegramFalso()
        self.store = MetaEventStore(url)
        self.silenciadas_store = SilenciadasStore(url)
        self.recursos = [self.store, self.silenciadas_store]

    def servicio(self, **kw):
        return Silenciadas(self.silenciadas_store, self.telegram, base_url="https://ia.example", ahora=lambda: self.reloj[0],
                           deteccion=kw.pop("deteccion", False), **kw)

    def consumidor(self, chat=None, clientes=None, servicio=None, **kw):
        return ConsumidorMeta(chat or ChatFicticio(), self.store, clientes or {}, ahora=lambda: self.reloj[0],
                              silenciadas=servicio or self.servicio(), **kw)

    async def procesar(self, consumidor, limite=400):
        for _ in range(limite):
            if not await consumidor.paso():
                return
        raise AssertionError("el consumidor no terminó")

    async def codigos(self):
        async with self.store._engine.connect() as conn:
            filas = await conn.execute(select(inbox.c.event_key, inbox.c.status, inbox.c.codigo).order_by(inbox.c.orden))
            return {k: (s, c) for k, s, c in filas}


@pytest.fixture
async def mundo(tmp_path):
    m = Mundo(f"sqlite+aiosqlite:///{tmp_path / 'meta.db'}")
    yield m
    for recurso in m.recursos:
        await recurso.close()


def _rafaga(desde, hasta, **kw):
    return [ev(n, t=T0 + timedelta(seconds=5 * n), **kw) for n in range(desde, hasta)]


# --- Pausa -------------------------------------------------------------------------------------------


async def test_en_pausa_no_se_llama_a_la_ia_ni_se_envia_y_esos_mensajes_no_se_contestan_despues(mundo):
    chat, transporte = ChatFicticio(), TransporteFicticio()
    consumidor = mundo.consumidor(chat, {"instagram": transporte}, enviar=True, pausada=True)
    await mundo.store.guardar_eventos([ev(1), ev(2, user="u2")])
    await mundo.procesar(consumidor)
    assert chat.llamadas == [] and transporte.enviados == []
    assert await mundo.codigos() == {e: ("done", "paused") for e in ("instagram:ig1:message:1", "instagram:ig1:message:2")}

    consumidor.pausada = False  # al reanudar solo se contesta lo nuevo
    await mundo.store.guardar_eventos([ev(3)])
    await mundo.procesar(consumidor)
    assert [m.text for m in chat.llamadas] == ["una consulta cualquiera sobre las propuestas"] and len(transporte.enviados) == 1
    assert (await mundo.codigos())["instagram:ig1:message:1"] == ("done", "paused")


async def test_en_pausa_lo_que_ya_estaba_preparado_tampoco_sale(mundo):
    chat, transporte = ChatFicticio(), TransporteFicticio()
    consumidor = mundo.consumidor(chat, {"instagram": transporte}, enviar=True)
    await mundo.store.guardar_eventos([ev(1)])
    assert await consumidor.paso()  # responde y deja el mensaje preparado, sin entregarlo todavía
    consumidor.pausada = True
    await mundo.procesar(consumidor)
    assert transporte.enviados == []
    assert (await mundo.codigos())["instagram:ig1:message:1"] == ("done", "paused")


# --- Ráfaga ------------------------------------------------------------------------------------------


async def test_mas_de_15_mensajes_en_3_minutos_silencia_avisa_una_vez_y_el_resto_no_se_contesta(mundo):
    chat = ChatFicticio()
    consumidor = mundo.consumidor(chat)  # sin límites de frecuencia: el freno rige igual
    await mundo.store.guardar_eventos(_rafaga(0, 19))
    await mundo.procesar(consumidor)
    assert len(chat.llamadas) == 15
    codigos = await mundo.codigos()
    assert [codigos[f"instagram:ig1:message:{n}"] for n in (14, 15, 18)] == [("simulated", "")] + [("done", "conversation_muted")] * 2
    assert len(mundo.telegram.mensajes) == 1
    aviso, botones = mundo.telegram.mensajes[0]
    fila = await mundo.silenciadas_store.silenciada("instagram:ig1:u1")
    assert fila["motivo"] == "rafaga" and fila["senales"]["mensajes"] == 16 and not fila["permanente"]
    assert "Instagram" in aviso and "Mensajes: 16 en 3 minutos" in aviso and "una consulta" not in aviso and "u1" not in aviso


async def test_otra_conversacion_sigue_respondiendo_mientras_una_esta_silenciada(mundo):
    chat = ChatFicticio()
    consumidor = mundo.consumidor(chat)
    await mundo.store.guardar_eventos([*_rafaga(0, 17), ev(100, user="u2", t=T0 + timedelta(seconds=90))])
    await mundo.procesar(consumidor)
    assert (await mundo.codigos())["instagram:ig1:message:100"] == ("simulated", "")


async def test_quince_mensajes_justos_o_repartidos_en_mas_tiempo_no_silencian(mundo):
    chat = ChatFicticio()
    consumidor = mundo.consumidor(chat)
    await mundo.store.guardar_eventos([ev(n, t=T0 + timedelta(seconds=5 * n)) for n in range(15)])
    await mundo.store.guardar_eventos([ev(50 + n, user="u3", t=T0 + timedelta(seconds=20 * n)) for n in range(30)])
    await mundo.procesar(consumidor)
    assert len(chat.llamadas) == 45 and mundo.telegram.mensajes == []


async def test_la_rafaga_se_cuenta_en_la_base_y_sobrevive_a_un_reinicio(mundo):
    await mundo.store.guardar_eventos(_rafaga(0, 10))
    await mundo.procesar(mundo.consumidor())
    # «Reinicio»: consumidor y servicio nuevos, con la memoria vacía; la bandeja y la tabla siguen.
    reiniciado, chat = mundo.consumidor(servicio=mundo.servicio()), ChatFicticio()
    reiniciado.chat = chat
    await mundo.store.guardar_eventos(_rafaga(10, 18))
    await mundo.procesar(reiniciado)
    assert len(chat.llamadas) == 5 and len(mundo.telegram.mensajes) == 1


async def test_si_telegram_falla_el_silencio_rige_igual(mundo):
    mundo.telegram.falla_envio = True
    chat = ChatFicticio()
    await mundo.store.guardar_eventos(_rafaga(0, 18))
    await mundo.procesar(mundo.consumidor(chat))
    assert len(chat.llamadas) == 15 and await mundo.silenciadas_store.silenciada("instagram:ig1:u1")


async def test_una_pulsacion_no_alimenta_la_deteccion_de_bots(mundo):
    servicio = mundo.servicio(deteccion=True)
    chat = ChatFicticio()
    await mundo.store.guardar_eventos([ev(n, texto=BOT, tipo="postback", t=T0 + timedelta(seconds=n)) for n in range(5)])
    await mundo.procesar(mundo.consumidor(chat, servicio=servicio))
    assert len(chat.llamadas) == 5 and mundo.telegram.mensajes == []


# --- Reanudación -------------------------------------------------------------------------------------


async def _silenciar(mundo, chat=None, **kw):
    consumidor = mundo.consumidor(chat or ChatFicticio(), **kw)
    await mundo.store.guardar_eventos(_rafaga(0, 17))
    await mundo.procesar(consumidor)
    return consumidor, T0 + timedelta(seconds=5 * 16)  # hora del último mensaje de la ráfaga


async def test_vuelve_a_responder_tras_60_minutos_sin_mensajes_y_edita_el_aviso(mundo):
    chat = ChatFicticio()
    consumidor, ultimo = await _silenciar(mundo, chat)
    llamadas = len(chat.llamadas)
    await mundo.store.guardar_eventos([ev(200, t=ultimo + timedelta(minutes=59))])  # sigue escribiendo: cuenta desde acá
    await mundo.procesar(consumidor)
    assert len(chat.llamadas) == llamadas
    await mundo.store.guardar_eventos([ev(201, t=ultimo + timedelta(minutes=59 + 59))])
    await mundo.procesar(consumidor)
    assert len(chat.llamadas) == llamadas
    await mundo.store.guardar_eventos([ev(202, t=ultimo + timedelta(minutes=59 + 59 + 61))])
    await mundo.procesar(consumidor)
    assert len(chat.llamadas) == llamadas + 1
    fila = await mundo.silenciadas_store.obtener(1)
    assert fila["estado"] == "reanudada" and fila["reanudada_por"] == "automático" and fila["reanudada_en"]
    assert "Reanudada sola tras 60 minutos" in mundo.telegram.ediciones[0][1]


async def test_una_conversacion_silenciada_para_siempre_no_se_reanuda_sola(mundo):
    chat = ChatFicticio()
    consumidor, ultimo = await _silenciar(mundo, chat)
    fila = await mundo.silenciadas_store.silenciada("instagram:ig1:u1")
    assert await mundo.silenciadas_store.hacer_permanente(fila["id"], fila["episodio"])
    llamadas = len(chat.llamadas)
    await mundo.store.guardar_eventos([ev(300, t=ultimo + timedelta(hours=8))])
    await mundo.procesar(consumidor)
    assert len(chat.llamadas) == llamadas
    assert (await mundo.codigos())["instagram:ig1:message:300"] == ("done", "conversation_muted")


async def test_tras_reanudarla_a_mano_responde_y_si_vuelve_la_rafaga_se_silencia_de_nuevo_con_otro_episodio(mundo):
    chat = ChatFicticio()
    consumidor, ultimo = await _silenciar(mundo, chat)
    fila = await mundo.silenciadas_store.silenciada("instagram:ig1:u1")
    reanudada = ultimo + timedelta(minutes=59)
    assert await mundo.silenciadas_store.reanudar(fila["id"], fila["episodio"], "telegram:42", reanudada)
    await mundo.store.guardar_eventos([ev(400, t=ultimo + timedelta(hours=1))])
    await mundo.procesar(consumidor)
    assert (await mundo.codigos())["instagram:ig1:message:400"] == ("simulated", "")
    await mundo.store.guardar_eventos([ev(500 + n, t=ultimo + timedelta(hours=1, seconds=n)) for n in range(17)])
    await mundo.procesar(consumidor)
    nueva = await mundo.silenciadas_store.silenciada("instagram:ig1:u1")
    assert nueva["id"] == fila["id"] and nueva["episodio"] == 2 and len(mundo.telegram.mensajes) == 2


# --- El bucle del 21/12 ------------------------------------------------------------------------------


class OtroBot:
    """Contesta cada envío al instante, como el bot de la otra cuenta."""

    def __init__(self, store, reloj, contestar, maximo=80):
        self.store, self.reloj, self.contestar, self.maximo = store, reloj, contestar, maximo
        self.enviados = []

    async def enviar(self, usuario, mensaje):
        self.enviados.append(mensaje.texto)
        if len(self.enviados) < self.maximo:
            self.reloj[0] += timedelta(seconds=2)
            n = len(self.enviados)
            await self.store.guardar_eventos([ev(1000 + n, user=usuario, texto=self.contestar(mensaje.texto),
                                                 t=self.reloj[0] + timedelta(seconds=1))])
        return ResultadoEnvio("enviada", f"id{len(self.enviados)}")

    async def close(self):
        pass


async def _bucle(mundo, contestar, *, deteccion, limite_por_minuto=8):
    sesiones = SqlSessionStore(mundo.url)
    mundo.recursos.append(sesiones)
    agente, _, _ = armar(ScriptLLM(*[elegir("fuera_de_alcance")] * 200), RepoProgramas(), store=sesiones,
                         limits=Limits(max_mensajes_por_ventana=limite_por_minuto))
    bot = OtroBot(mundo.store, mundo.reloj, contestar)
    consumidor = mundo.consumidor(agente, {"instagram": bot}, mundo.servicio(deteccion=deteccion), enviar=True,
                                  sesiones=sesiones)
    await mundo.store.guardar_eventos([ev(1, texto=BOT, t=mundo.reloj[0])])
    await mundo.procesar(consumidor, limite=1000)
    return bot, await mundo.codigos()


async def test_bucle_con_un_bot_que_contesta_al_instante_el_aviso_de_limite_sale_una_vez_y_se_corta(mundo):
    # Antes del cambio, cada mensaje recibía una respuesta y el bucle seguía hasta el tope del doble (80 envíos).
    bot, codigos = await _bucle(mundo, lambda enviado: BOT + " ", deteccion=False)
    assert len(bot.enviados) == 9  # 8 respuestas dentro de la cuota y un solo aviso de límite
    assert sum(texto.startswith("Recibimos muchos mensajes seguidos") for texto in bot.enviados) == 1
    assert ("done", "rate_limited") in codigos.values()


async def test_bucle_con_deteccion_de_bots_se_silencia_antes_de_agotar_la_cuota_y_avisa_una_vez(mundo):
    bot, codigos = await _bucle(mundo, lambda enviado: BOT, deteccion=True)
    assert len(bot.enviados) <= 3
    assert ("done", "conversation_muted") in codigos.values()
    fila = await mundo.silenciadas_store.silenciada("instagram:ig1:u1")
    # El texto del otro bot es una pregunta: no cuenta como menú, pero igual junta dos señales.
    assert fila["motivo"] == "bot" and len(fila["senales"]["senales"]) >= 2
    assert len(mundo.telegram.mensajes) == 1 and BOT not in mundo.telegram.mensajes[0][0]


async def test_un_bot_que_nos_devuelve_nuestro_texto_se_silencia_a_la_primera(mundo):
    bot, _ = await _bucle(mundo, lambda enviado: "Hola! " + enviado, deteccion=True)
    assert len(bot.enviados) == 1
    fila = await mundo.silenciadas_store.silenciada("instagram:ig1:u1")
    assert fila["motivo"] == "bot" and "eco" in fila["senales"]["senales"]


async def test_una_persona_que_repite_hola_o_escribe_rapido_no_se_silencia(mundo):
    chat = ChatFicticio()
    consumidor = mundo.consumidor(chat, servicio=mundo.servicio(deteccion=True))
    saludos = [ev(n, texto="Hola", t=T0 + timedelta(seconds=n)) for n in range(6)]
    rapidos = [ev(50 + n, user="u2", texto=f"mensaje {n} de alguien escribiendo rapido sobre la maestria", t=T0 + timedelta(seconds=7 * n))
               for n in range(3)]
    await mundo.store.guardar_eventos([*saludos, *rapidos])
    await mundo.procesar(consumidor)
    assert mundo.telegram.mensajes == [] and await mundo.silenciadas_store.contar() == 0


async def test_reanudada_a_mano_lo_anterior_no_cuenta_para_la_rafaga(mundo):
    # Una persona que mandó 16 fotos seguidas, reanudada a mano, escribe enseguida: no se vuelve a silenciar.
    chat = ChatFicticio()
    consumidor, ultimo = await _silenciar(mundo, chat)
    fila = await mundo.silenciadas_store.silenciada("instagram:ig1:u1")
    assert await mundo.silenciadas_store.reanudar(fila["id"], fila["episodio"], "telegram:42", ultimo + timedelta(seconds=1))
    await mundo.store.guardar_eventos([ev(600, t=ultimo + timedelta(seconds=20))])
    await mundo.procesar(consumidor)
    assert (await mundo.codigos())["instagram:ig1:message:600"] == ("simulated", "")
    assert await mundo.silenciadas_store.contar() == 0


async def test_durante_la_pausa_una_silenciada_no_vuelve_sola(mundo):
    chat = ChatFicticio()
    consumidor, ultimo = await _silenciar(mundo, chat)
    consumidor.pausada = True
    await mundo.store.guardar_eventos([ev(700, t=ultimo + timedelta(minutes=50))])
    await mundo.procesar(consumidor)
    consumidor.pausada = False
    await mundo.store.guardar_eventos([ev(701, t=ultimo + timedelta(minutes=70))])
    await mundo.procesar(consumidor)
    assert (await mundo.codigos())["instagram:ig1:message:701"] == ("done", "conversation_muted")
