"""Dobles del flujo de moderación: Instagram, Telegram, clasificador y un consumidor armado sobre SQLite."""

from types import SimpleNamespace

from asistente.application.comentarios import AtenderComentario
from asistente.domain.moderacion import Veredicto
from asistente.infrastructure.meta.comentarios import ComentarioStore
from asistente.infrastructure.meta.models import ResultadoEnvio
from asistente.infrastructure.meta.moderacion import ModeracionStore
from asistente.infrastructure.telegram.client import secreto_de_webhook
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from asistente.interfaces.meta.moderacion import DecisionesModeracion, Moderacion
from dobles_comentarios import GENERO, ClienteFalso, RepoFijo, _comentario
from helpers import RepoProgramas, ScriptLLM, armar, oferta, resumen

SOSPECHOSO = Veredicto(True, "insulto", "alta", "Insulta a una docente.")
TOKEN = "123456:ABC-token-secreto"
CHAT = "-100123"
TEXTO_HOSTIL = "Sos un inútil, estafadores"



class Instagram(ClienteFalso):
    def __init__(self, resultado="enviada", **kw):
        super().__init__(**kw)
        self.acciones, self._resultado = [], resultado

    def _r(self):
        return ResultadoEnvio(self._resultado, codigo="" if self._resultado == "enviada" else "http_400:100")

    async def ocultar_comentario(self, comentario_id, ocultar=True):
        self.acciones.append(("ocultar" if ocultar else "mostrar", comentario_id))
        return self._r()

    async def eliminar_comentario(self, comentario_id):
        self.acciones.append(("eliminar", comentario_id))
        return self._r()

    async def detalle_comentario(self, comentario_id, publicacion_id):
        return "usuario_sospechoso", f"https://www.instagram.com/p/{publicacion_id}/"


class TelegramFalso:
    chat_id = CHAT
    secreto = secreto_de_webhook(TOKEN)

    def __init__(self, falla_envio=False, falla_edicion=False, webhook=(True, "")):
        self.mensajes, self.ediciones, self.respuestas, self.webhooks = [], [], [], []
        self.alertas, self.comandos = [], None
        self.falla_envio, self.falla_edicion, self.webhook = falla_envio, falla_edicion, webhook

    async def enviar_con_botones(self, texto, botones):
        if self.falla_envio:
            return None, "http_400:400"
        self.mensajes.append((texto, botones))
        return 1000 + len(self.mensajes), ""

    async def editar(self, mensaje_id, texto, botones=None):
        self.ediciones.append((mensaje_id, texto, botones))
        return (False, "http_400:400") if self.falla_edicion else (True, "")

    async def responder_pulsacion(self, pulsacion_id, texto="", alerta=False):
        self.respuestas.append((pulsacion_id, texto))
        self.alertas.append(alerta)
        return True, ""

    async def registrar_comandos(self, comandos):
        self.comandos = comandos
        return True, ""

    async def registrar_webhook(self, url):
        self.webhooks.append(url)
        return self.webhook


class Clasificador:
    def __init__(self, veredicto=None, falla=None):
        self.veredicto, self.falla, self.textos = veredicto, falla, []

    async def evaluar(self, texto):
        self.textos.append(texto)
        if self.falla:
            raise self.falla
        return self.veredicto(texto) if callable(self.veredicto) else self.veredicto


async def _correr(consumidor):
    while await consumidor.paso():
        pass


async def _armar(tmp_path, clasificador, telegram=None, instagram=None, enviar=True, autorizados=frozenset({"42"}), permite_eliminar=True):
    from asistente.infrastructure.storage.sql import SqlSessionStore

    url = f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"
    sesiones = SqlSessionStore(url)
    agente, _, _ = armar(ScriptLLM(), programas=RepoProgramas(
        [resumen(7, "Maestría en Género", "maestria", "https://flacso.edu.uy/m/")],
        ofertas=[oferta(7, "Maestría en Género", "maestria", True, url="https://flacso.edu.uy/m/")],
    ), store=sesiones)
    comentarios, avisos = ComentarioStore(url), ModeracionStore(url)
    telegram = telegram or TelegramFalso()
    instagram = instagram or Instagram()
    consumidor = ConsumidorComentarios(
        AtenderComentario(agente, RepoFijo(GENERO)), comentarios, {"instagram": instagram}, enviar=enviar,
        sesiones=sesiones, moderacion=Moderacion(clasificador, telegram, avisos, permite_eliminar),
    )
    decisiones = DecisionesModeracion(avisos, comentarios, instagram, telegram, autorizados, permite_eliminar)
    return SimpleNamespace(consumidor=consumidor, comentarios=comentarios, avisos=avisos, telegram=telegram,
                           instagram=instagram, decisiones=decisiones, sesiones=sesiones)


async def _cerrar(e):
    await e.sesiones.close()
    await e.comentarios.close()
    await e.avisos.close()


async def _sospechoso(tmp_path, **kw):
    e = await _armar(tmp_path, Clasificador(SOSPECHOSO), **kw)
    await e.comentarios.guardar([_comentario("c1", TEXTO_HOSTIL)])
    await _correr(e.consumidor)
    return e


def _pulsacion(dato, chat=CHAT, usuario=None, id_="cb1"):
    usuario = usuario or {"id": 42, "username": "ana"}
    return {"update_id": 1, "callback_query": {"id": id_, "from": usuario, "data": dato,
                                                "message": {"message_id": 1001, "chat": {"id": int(chat)}}}}
