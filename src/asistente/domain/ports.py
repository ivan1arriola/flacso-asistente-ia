"""Puertos: lo que el negocio necesita del mundo exterior.

El dominio los define; la capa de infraestructura los implementa.
"""

from datetime import datetime
from typing import Protocol

from asistente.domain.consulta_informacion import ConsultaInformacion, ResultadoRegistro
from asistente.domain.eventos import Evento
from asistente.domain.institucional import Convenio, PreguntaFrecuente
from asistente.domain.programas import Convocatoria, Oferta, ResumenPrograma, Seminario


class FuenteNoDisponible(Exception):
    """La fuente de datos no respondió y no hay copia previa utilizable."""


class ProgramasRepository(Protocol):
    async def listar(self) -> list[ResumenPrograma]: ...

    async def convocatorias(self) -> list[Convocatoria]: ...

    async def obtener_oferta(self, id: int) -> Oferta | None: ...

    async def obtener_seminario(self, id: int) -> Seminario | None: ...


class EventosRepository(Protocol):
    async def listar(
        self, *, texto: str | None, desde: datetime | None, limite: int
    ) -> list[Evento]: ...


class InstitucionalRepository(Protocol):
    async def preguntas_frecuentes(self) -> list[PreguntaFrecuente]: ...

    async def convenios(self) -> list[Convenio]: ...


class RegistroConsultas(Protocol):
    """Registra en el sitio una consulta de «Más información» (la única escritura del bot)."""

    async def registrar(self, consulta: ConsultaInformacion) -> ResultadoRegistro: ...
