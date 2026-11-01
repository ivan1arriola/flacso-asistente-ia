import asyncio
from typing import Any, ClassVar

from pydantic import BaseModel

from asistente.application.agent import FALLBACK_REPLY, Agent
from asistente.application.guardrails import Limits, trim_history
from asistente.application.intenciones import ClasificadorIntencion
from asistente.application.proceso_precios import ProcesoPreciosFlow
from asistente.application.use_cases.consultas import RegistrarConsultaPrecios
from asistente.infrastructure.wordpress.consultas import SimuladorRegistroConsultas
from asistente.application.llm import LLMReply, Message, ToolCall, ToolSpec
from asistente.application.messages import IncomingMessage
from asistente.application.ports import SessionStore
from asistente.application.tools.base import Resultado, Tool
from asistente.application.tools.registry import ToolRegistry
from asistente.infrastructure.gemini.client import _to_content, _to_reply
from asistente.infrastructure.storage.memory import InMemorySessionStore


def _clasifica(intencion: str) -> LLMReply:
    return LLMReply(tool_calls=(ToolCall("clasificar_intencion", {"intencion": intencion}),))


class FakeLLM:
    """Responde con una lista fija de LLMReply y recuerda lo que recibió.

    Cada mensaje del usuario empieza con una clasificación de intención: los tests
    la anteponen con `_clasifica(...)`.
    """

    def __init__(self, replies: list[LLMReply]) -> None:
        self._replies = iter(replies)
        self.seen: list[list[Message]] = []

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
        forzar_herramienta: str | None = None,
    ) -> LLMReply:
        self.seen.append(list(history))
        return next(self._replies)


class EcoTool(Tool):
    name: ClassVar[str] = "eco"
    description: ClassVar[str] = "Devuelve lo que recibe."

    class Input(BaseModel):
        valor: str

    async def run(self, args: Any) -> Resultado:
        return Resultado({"valor": args.valor})


def _agent(llm: Any, store: SessionStore | None = None) -> Agent:
    return Agent(
        llm,
        ToolRegistry([EcoTool()]),
        store or InMemorySessionStore(),
        "prompt",
        Limits(),
        clasificador=ClasificadorIntencion(llm),
        precios=ProcesoPreciosFlow(llm, RegistrarConsultaPrecios(SimuladorRegistroConsultas())),
    )


def _msg(text: str) -> IncomingMessage:
    return IncomingMessage(channel="test", user_id="1", text=text)


async def test_respuesta_directa():
    agent = _agent(FakeLLM([_clasifica("saludo"), LLMReply(text="Hola")]))
    assert await agent.reply(_msg("hola")) == "Hola"


async def test_ejecuta_herramienta_y_devuelve_el_resultado_al_modelo():
    llm = FakeLLM(
        [
            _clasifica("eventos"),
            LLMReply(tool_calls=(ToolCall("eco", {"valor": "x"}, "1"),)),
            LLMReply(text="Listo"),
        ]
    )
    agent = _agent(llm)
    assert await agent.reply(_msg("dale")) == "Listo"
    resultado = llm.seen[2][2].tool_results[0].data
    assert "error" in resultado  # fuera de las herramientas de la intención


async def test_respuesta_vacia_usa_fallback():
    llm = FakeLLM([_clasifica("saludo"), LLMReply()])
    assert await _agent(llm).reply(_msg("hola")) == FALLBACK_REPLY


def test_trim_history_no_empieza_con_resultado_de_herramienta():
    history = [
        Message(role="user", text="a"),
        Message(role="assistant", tool_calls=(ToolCall("eco", {}),)),
        Message(role="tool"),
        Message(role="assistant", text="b"),
    ]
    assert trim_history(history, 3) == []
    assert trim_history(history, 4) == history


def test_gemini_conserva_la_firma_de_razonamiento():
    from google.genai import types

    response = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(name="eco", args={"valor": "x"}),
                            thought_signature=b"firma",
                        )
                    ],
                )
            )
        ]
    )
    reply = _to_reply(response)
    assert reply.tool_calls[0].args == {"valor": "x"}

    content = _to_content(Message(role="assistant", tool_calls=reply.tool_calls))
    assert content.role == "model"
    assert content.parts[0].thought_signature == b"firma"


async def test_mensajes_concurrentes_mismo_usuario_no_se_pisan():
    class SlowLLM:
        def __init__(self) -> None:
            self.turn = 0

        async def generate(
            self,
            history: list[Message],
            system_prompt: str,
            tools: list[ToolSpec],
            forzar_herramienta: str | None = None,
        ) -> LLMReply:
            await asyncio.sleep(0.02)
            if forzar_herramienta:
                return _clasifica("saludo")
            self.turn += 1
            return LLMReply(text=f"Respuesta {self.turn}")

    store = InMemorySessionStore()
    agent = _agent(SlowLLM(), store=store)

    respuestas = await asyncio.gather(
        agent.reply(_msg("primero")),
        agent.reply(_msg("segundo")),
    )

    assert respuestas == ["Respuesta 1", "Respuesta 2"]
    sesion = await store.load("test:1")
    textos = [m.text for m in sesion.history]
    assert textos == ["primero", "Respuesta 1", "segundo", "Respuesta 2"]


async def test_mensajes_distintos_usuarios_se_procesan_en_paralelo():
    event = asyncio.Event()
    order = []

    class EventLLM:
        async def generate(
            self,
            history: list[Message],
            system_prompt: str,
            tools: list[ToolSpec],
            forzar_herramienta: str | None = None,
        ) -> LLMReply:
            if forzar_herramienta:
                return _clasifica("saludo")
            user = history[-1].text
            order.append(f"start_{user}")
            if user == "user1":
                await event.wait()
            elif user == "user2":
                event.set()
            order.append(f"end_{user}")
            return LLMReply(text=f"echo_{user}")

    agent = _agent(EventLLM())
    r1, r2 = await asyncio.gather(
        agent.reply(IncomingMessage("test", "user1", "user1")),
        agent.reply(IncomingMessage("test", "user2", "user2")),
    )
    assert r1 == "echo_user1"
    assert r2 == "echo_user2"
    assert "start_user1" in order
    assert "start_user2" in order
    assert order == ["start_user1", "start_user2", "end_user2", "end_user1"]


async def test_keyed_lock_limpieza_y_cancelacion():
    from asistente.application.locks import KeyedLock

    locks = KeyedLock()
    async with locks.acquire("k1"):
        assert "k1" in locks._locks
        assert locks._counts["k1"] == 1

    assert "k1" not in locks._locks
    assert "k1" not in locks._counts

    started = asyncio.Event()

    async def _holder():
        async with locks.acquire("k2"):
            started.set()
            await asyncio.sleep(1)

    t1 = asyncio.create_task(_holder())
    await started.wait()

    ctx = locks.acquire("k2")

    async def _waiter():
        async with ctx:
            pass

    t2 = asyncio.create_task(_waiter())
    await asyncio.sleep(0.01)
    assert locks._counts["k2"] == 2

    t2.cancel()
    try:
        await t2
    except asyncio.CancelledError:
        pass

    assert locks._counts["k2"] == 1

    t1.cancel()
    try:
        await t1
    except asyncio.CancelledError:
        pass

    assert "k2" not in locks._locks
    assert "k2" not in locks._counts


def test_gemini_devuelve_el_id_de_la_llamada_en_la_respuesta_de_herramienta():
    from asistente.application.llm import ToolResult

    content = _to_content(
        Message(role="tool", tool_results=(ToolResult("eco", {"valor": "x"}, "call-7"),))
    )
    respuesta = content.parts[0].function_response
    assert (respuesta.name, respuesta.id, respuesta.response) == ("eco", "call-7", {"valor": "x"})


def test_gemini_valida_el_nivel_de_razonamiento():
    import pytest

    from asistente.infrastructure.gemini.client import GeminiClient

    GeminiClient("clave", "modelo", "minimal")
    with pytest.raises(ValueError):
        GeminiClient("clave", "modelo", "enorme")
