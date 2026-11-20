"""Dobles compartidos de los tests de comentarios: disparadores fijos, cliente de Meta y consumidor armado sobre SQLite."""

from datetime import UTC, datetime, timedelta

from asistente.application.comentarios import AtenderComentario
from asistente.domain.comentarios import Disparador
from asistente.infrastructure.meta.comentarios import ComentarioMeta, ComentarioStore
from asistente.infrastructure.meta.models import ResultadoEnvio
from asistente.infrastructure.storage.sql import SqlSessionStore
from asistente.interfaces.meta.comentarios import ConsumidorComentarios
from helpers import RepoProgramas, ScriptLLM, armar, oferta, resumen
from helpers import RepoProgramas, ScriptLLM, armar, oferta, resumen


GENERO = Disparador("genero", ("género", "Genero e infancias"), "ficha_programa",
                    {"programa": "Maestría en Género"})
INFANCIAS = Disparador("infancias", ("infancias",), "ficha_programa", {"programa": "Diploma en Infancias"})
SALUD = Disparador("salud", ("salud mental",), "buscar_programas", {"consulta": "salud mental"})
POR_DEFECTO = Disparador("post-1", (), "ficha_programa", {"programa": "Maestría en Género"}, publicacion="P1")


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


PROPUESTAS = ["Infancias y Adolescencias desde los derechos humanos", "Salud Mental, Subjetividad y Trabajo",
              "Herramientas de IA para la Enseñanza", "Género, interseccionalidad y derechos humanos"]
LISTA_INAU = Disparador("inau", (), "elegir_programa", {"programas": PROPUESTAS}, publicacion="P1")


def _programas_inau():
    tipos = ["diploma", "diplomado", "seminario", "especializacion"]
    return RepoProgramas([resumen(i + 1, n, t) for i, (n, t) in enumerate(zip(PROPUESTAS, tipos))])
