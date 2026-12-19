"""Dobles del vínculo de publicaciones: Telegram, Instagram, reloj y un servicio armado sobre SQLite."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from asistente.domain.eventos import Evento
from asistente.infrastructure.meta.models import PublicacionMeta
from asistente.infrastructure.meta.publicaciones import PublicacionStore
from asistente.infrastructure.telegram.client import secreto_de_webhook
from asistente.interfaces.meta.publicaciones import Publicaciones
from helpers import RepoEventos, RepoProgramas, resumen

TOKEN = "123456:ABC-token-secreto"
CHAT = "-100123"
AHORA = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)
MAESTRIA = "Maestría en Educación, Sociedad y Política"
SEMINARIO = "Políticas de inclusión educativa"
CHARLA = "Investigar para comprender la desigualdad"


class TelegramFalso:
    chat_id = CHAT
    secreto = secreto_de_webhook(TOKEN)

    def __init__(self, falla_envio=False, falla_edicion=False):
        self.mensajes, self.textos, self.ediciones, self.respuestas, self.webhooks = [], [], [], [], []
        self.falla_envio, self.falla_edicion = falla_envio, falla_edicion
        self.alertas, self.comandos = [], None

    async def enviar(self, texto):
        self.textos.append(texto)
        return True, ""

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
        return True, ""


class InstagramFalso:
    def __init__(self, publicaciones=(), error=""):
        self.publicaciones, self.error, self.pedidos = list(publicaciones), error, 0
        self.por_id = {}

    async def listar_publicaciones(self, *args, **kw):
        self.pedidos += 1
        if isinstance(self.error, Exception):
            raise self.error
        return ([], self.error) if self.error else (list(self.publicaciones), "")

    async def obtener_publicacion(self, identificador, *, por_codigo=False):
        return self.por_id.get(identificador)


class CatalogoCaido:
    async def listar(self):
        raise RuntimeError("sitio caído")


class EventosCaidos:
    async def listar(self, **kw):
        raise RuntimeError("sitio caído")


def publicacion(id, titulo="", dias=1, fecha=None):
    fecha = fecha if fecha is not None else (AHORA - timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    return PublicacionMeta(str(id), titulo, f"https://www.instagram.com/p/COD{id}/", "IMAGE", fecha)


def evento(id=50, titulo=CHARLA, url="https://flacso.edu.uy/e/50/", inscripcion="https://flacso.edu.uy/e/50/insc"):
    return Evento(id, titulo, AHORA + timedelta(days=5), "virtual", 90, "", "", "", url,
                  inscripcion_url=inscripcion, inscripcion_abierta=bool(inscripcion))


def catalogo():
    return RepoProgramas([resumen(1, MAESTRIA, "maestria", abreviacion="MESYP"), resumen(2, "Diploma en Género", "diploma"),
                          resumen(3, SEMINARIO, "seminario")])


def armar_servicio(tmp_path, *, instagram=None, telegram=None, eventos=None, programas=None):
    store = PublicacionStore(f"sqlite+aiosqlite:///{tmp_path / 'pub.db'}")
    telegram = telegram or TelegramFalso()
    instagram = instagram or InstagramFalso()
    pausas = []

    async def dormir(segundos):
        pausas.append(segundos)

    servicio = Publicaciones(
        store, telegram, instagram, programas if programas is not None else catalogo(),
        eventos if eventos is not None else RepoEventos([evento()]), zona=ZoneInfo("America/Montevideo"),
        ahora=lambda: AHORA, dormir=dormir,
    )
    return SimpleNamespace(servicio=servicio, store=store, telegram=telegram, instagram=instagram, pausas=pausas)


async def cerrar(e):
    await e.servicio.close()
    await e.store.close()
