"""Piezas de prueba compartidas: un modelo guionado y repositorios simulados. Sin red."""

from dataclasses import replace
from datetime import date, datetime

from asistente.application.agent import Agent
from asistente.application.guardrails import Limits
from asistente.application.llm import LLMReply, Message, ToolCall, ToolSpec
from asistente.application.messages import IncomingMessage
from asistente.application.ports import SessionStore
from asistente.application.selector import Selector
from asistente.container import ensamblar_catalogo
from asistente.domain.consulta_informacion import ConsultaInformacion, ResultadoRegistro
from asistente.domain.eventos import Evento
from asistente.domain.institucional import Convenio, PreguntaFrecuente
from asistente.domain.programas import (
    Categoria,
    Cohorte,
    Convocatoria,
    Edicion,
    Foco,
    Oferta,
    ResumenPrograma,
    Seminario,
)
from asistente.infrastructure.storage.memory import InMemorySessionStore

HOY = date(2026, 11, 1)
CORREO = "inscripciones@flacso.edu.uy"

DATOS = {
    "nombre": "Lucía",
    "apellido": "Pérez",
    "correo": "Lucia@Example.org",
    "pais": "chile",
    "profesion": "Psicóloga",
    "nivel_academico": "Título universitario",
}


def elegir(respuesta: str, /, **args) -> dict:
    """Lo que el selector devolvería: qué respuesta usar y con qué parámetros."""
    return {"respuesta": respuesta, "args": args}


def redactar(texto: str) -> dict:
    """Lo que la IA devolvería al redactar la respuesta con los datos del catálogo."""
    return {"redaccion": texto}


def prehecha() -> dict:
    """La IA decide que la respuesta prehecha alcanza."""
    return {"redaccion": None}


def es_redaccion(tools: list[ToolSpec]) -> bool:
    return any(t.name == "usar_prehecha" for t in tools)


def interpretar(accion: str = "continuar", **campos) -> dict:
    """Lo que la interpretación devolvería dentro del proceso de pedir más información."""
    return {"interpretacion": {"accion": accion, **campos}}


class ScriptLLM:
    """Atiende las llamadas a la IA: elegir una respuesta, interpretar un dato y redactar."""

    def __init__(self, *guion: dict) -> None:
        self._guion = iter(guion)
        self.llamadas: list[tuple[str, str, list[Message]]] = []
        self.cerrado: int = 0

    @property
    def cantidad(self) -> int:
        return len(self.llamadas)

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
        forzar_herramienta: str | None = None,
        obligar_herramienta: bool = False,
    ) -> LLMReply:
        paso = next(self._guion)
        if isinstance(paso, BaseException):
            raise paso
        if es_redaccion(tools):
            assert "redaccion" in paso, f"se esperaba una redacción y llegó {paso}"
            self.llamadas.append(("redactar", system_prompt, list(history)))
            if paso["redaccion"] is None:
                return LLMReply(tool_calls=(ToolCall("usar_prehecha", {}),))
            return LLMReply(tool_calls=(ToolCall("responder", {"texto": paso["redaccion"]}),))
        if forzar_herramienta == "actualizar_consulta":
            assert "interpretacion" in paso, f"se esperaba una elección y llegó {paso}"
            self.llamadas.append(("interpretar", system_prompt, list(history)))
            return LLMReply(tool_calls=(ToolCall("actualizar_consulta", paso["interpretacion"]),))
        assert obligar_herramienta and "respuesta" in paso, f"se esperaba una interpretación y llegó {paso}"
        self.llamadas.append(("elegir", system_prompt, list(history)))
        return LLMReply(tool_calls=(ToolCall(paso["respuesta"], paso["args"]),))

    async def close(self) -> None:
        self.cerrado += 1


class RegistroFalso:
    def __init__(self, estado: str = "registrada") -> None:
        self.estado = estado
        self.consultas: list[ConsultaInformacion] = []
        self.cerrado: int = 0

    async def registrar(self, consulta: ConsultaInformacion) -> ResultadoRegistro:
        self.consultas.append(consulta)
        return ResultadoRegistro(self.estado)  # type: ignore[arg-type]

    async def close(self) -> None:
        self.cerrado += 1


# --- Datos de prueba ----------------------------------------------------------------


def resumen(id, nombre, tipo, url="", abreviacion="", alias=()) -> ResumenPrograma:
    categoria = Categoria.SEMINARIO if tipo == "seminario" else Categoria.OFERTA
    return ResumenPrograma(
        id,
        nombre,
        tipo,
        categoria,
        url or f"https://flacso.edu.uy/{id}/",
        abreviacion=abreviacion,
        alias=tuple(alias),
    )


def cohorte(abierta=True, inicio=date(2027, 4, 7), numero=3) -> Cohorte:
    return Cohorte(1, numero, inicio, None, "planificada", "Virtual", True, abierta, "https://pre.flacso.edu.uy/x")


def oferta(id, nombre, tipo="maestria", abierta=True, **campos) -> Oferta:
    base = dict(
        id=id, nombre=nombre, tipo=tipo, url=f"https://flacso.edu.uy/{id}/", correo="programa@flacso.edu.uy",
        abreviacion="", presentacion="Presentación del programa.", duracion_meses=24, carga_horaria=600,
        creditos=60, requisitos_ingreso="Título universitario.", perfil_ingreso="", reconocido_mec=True,
        cohortes=(cohorte(abierta),),
    )
    return Oferta(**{**base, **campos})


def seminario(id, nombre, **campos) -> Seminario:
    edicion = Edicion(1, "Edición 2026", 2026, "2", date(2026, 11, 4), None, "planificada", "Virtual", True, True, "https://pre.flacso.edu.uy/s")
    base = dict(
        id=id, nombre=nombre, url=f"https://flacso.edu.uy/{id}/", correo="", presentacion="Un seminario.",
        objetivo_general="", forma_aprobacion="", carga_horaria=30, creditos=3, acredita_maestria=False,
        acredita_doctorado=False, ediciones=(edicion,),
    )
    return Seminario(**{**base, **campos})


def convocatoria(categoria, programa_id, inicio, estado="planificada", abierta=True) -> Convocatoria:
    return Convocatoria(categoria, programa_id, "Edición", inicio, None, estado, "Virtual", True, abierta, "https://p/x")


class RepoProgramas:
    def __init__(self, catalogo=(), ofertas=(), seminarios=(), convocatorias=()) -> None:
        self._catalogo = list(catalogo)
        self._ofertas = {o.id: o for o in ofertas}
        self._seminarios = {s.id: s for s in seminarios}
        self._convocatorias = list(convocatorias)

    async def listar(self):
        resultado = []
        for p in self._catalogo:
            if not p.abreviacion and p.categoria is Categoria.OFERTA and p.id in self._ofertas:
                abrev = self._ofertas[p.id].abreviacion
                if abrev:
                    p = replace(p, abreviacion=abrev)
            resultado.append(p)
        return resultado

    async def convocatorias(self):
        return self._convocatorias

    async def obtener_oferta(self, id):
        return self._ofertas.get(id)

    async def obtener_seminario(self, id):
        return self._seminarios.get(id)


class RepoEventos:
    def __init__(self, eventos=()) -> None:
        self._eventos = list(eventos)

    async def listar(self, *, texto, desde, limite):
        return self._eventos[:limite]


class RepoInstitucional:
    def __init__(self, preguntas=(), convenios=()) -> None:
        self._preguntas = list(preguntas)
        self._convenios = list(convenios)

    async def preguntas_frecuentes(self):
        return self._preguntas

    async def convenios(self):
        return self._convenios


def evento(titulo, inicio=datetime(2026, 11, 12, 18, 30), url="https://flacso.edu.uy/e/") -> Evento:
    return Evento(1, titulo, inicio, "virtual", 90, "", "", "", url)


def pregunta(id, pregunta, respuesta) -> PreguntaFrecuente:
    return PreguntaFrecuente(id, pregunta, respuesta)


def convenio(id, nombre, descripcion="", url="") -> Convenio:
    return Convenio(id, nombre, descripcion, url)


# --- Armado -----------------------------------------------------------------------------


def armar(
    llm,
    programas: RepoProgramas | None = None,
    registro: RegistroFalso | None = None,
    eventos: RepoEventos | None = None,
    institucional: RepoInstitucional | None = None,
    correo: str = "",
    store: SessionStore | None = None,
    limits: Limits | None = None,
    reloj=None,
    redactor=None,
):
    """El asistente completo con repositorios simulados. Devuelve (agente, almacén, registro)."""
    registro = registro or RegistroFalso()
    store = store or InMemorySessionStore()
    catalogo, flujo = ensamblar_catalogo(
        programas or RepoProgramas(),
        eventos or RepoEventos(),
        institucional or RepoInstitucional(),
        llm,
        registro,
        hoy=lambda: HOY,
        ahora=lambda: datetime(2026, 11, 1, 12, 0),
        correo=correo,
    )
    kwargs = {"reloj": reloj} if reloj is not None else {}
    agente = Agent(
        store=store,
        catalogo=catalogo,
        selector=Selector(llm, catalogo),
        informacion=flujo,
        limits=limits or Limits(),
        hoy=lambda: HOY,
        correo=correo,
        redactor=redactor,
        **kwargs,
    )
    return agente, store, registro


def mensaje(texto: str, usuario: str = "u1", canal: str = "consola") -> IncomingMessage:
    return IncomingMessage(conversation_id=f"{canal}:{usuario}", user_id=usuario, text=texto)


async def con_foco(store: InMemorySessionStore, foco: Foco, usuario: str = "u1", canal: str = "consola"):
    """Deja a la persona hablando de un programa, como si ya hubiera consultado su ficha."""
    from asistente.application.ports import Sesion
    from asistente.domain.conversacion import EstadoConversacion

    await store.save(f"{canal}:{usuario}", Sesion(estado=EstadoConversacion(foco=foco)))


def sesion_de(store: InMemorySessionStore, usuario: str = "u1", canal: str = "consola"):
    return store.load(f"{canal}:{usuario}")
