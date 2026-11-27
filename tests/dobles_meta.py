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
