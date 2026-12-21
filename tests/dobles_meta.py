"""Dobles compartidos de los tests de Meta: un chat y un transporte falsos que registran las llamadas."""

from asistente.application.respuesta import Respuesta
from asistente.infrastructure.meta.models import ResultadoEnvio


class ChatFicticio:
    def __init__(self, texto='Hola desde el chat neutral'):
        self.llamadas = []
        self.texto = texto

    async def responder(self, mensaje, *, preparar):
        self.llamadas.append(mensaje)
        await preparar(Respuesta(self.texto), None)


class TransporteFicticio:
    def __init__(self, *estados):
        self.estados = list(estados)
        self.enviados = []

    async def enviar(self, usuario, mensaje):
        self.enviados.append((usuario, mensaje))
        estado = self.estados.pop(0) if self.estados else 'enviada'
        return ResultadoEnvio(estado, 'id-ficticio' if estado == 'enviada' else '')

    async def close(self):
        pass


class TelegramFalso:
    """Telegram que registra lo que se manda: avisos con botones, ediciones y respuestas a pulsaciones."""

    chat_id = '-100123'
    secreto = 'secreto'

    def __init__(self, falla_envio=False, falla_edicion=False):
        self.textos, self.mensajes, self.ediciones, self.respuestas = [], [], [], []
        self.falla_envio, self.falla_edicion = falla_envio, falla_edicion

    async def enviar(self, texto):
        self.textos.append(texto)
        return True, ''

    async def enviar_con_botones(self, texto, botones):
        if self.falla_envio:
            return None, 'http_400:400'
        self.mensajes.append((texto, botones))
        return 1000 + len(self.mensajes), ''

    async def editar(self, mensaje_id, texto, botones=None):
        self.ediciones.append((mensaje_id, texto, botones))
        return (False, 'http_400:400') if self.falla_edicion else (True, '')

    async def responder_pulsacion(self, pulsacion_id, texto='', alerta=False):
        self.respuestas.append((pulsacion_id, texto))
        return True, ''

    async def registrar_comandos(self, comandos):
        return True, ''

    async def registrar_webhook(self, url):
        return True, ''
