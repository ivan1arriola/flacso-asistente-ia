import asyncio
from typing import Any, ClassVar

from pydantic import BaseModel

from asistente.application.agent import FALLBACK_REPLY, Agent
from asistente.application.guardrails import Limits, trim_history
from asistente.application.llm import LLMReply, Message, ToolCall, ToolSpec
from asistente.application.messages import IncomingMessage
from asistente.application.ports import SessionStore
from asistente.application.tools.base import Resultado, Tool
from asistente.application.tools.registry import ToolRegistry
from asistente.infrastructure.gemini.client import _to_content, _to_reply
from asistente.infrastructure.storage.memory import InMemorySessionStore


class FakeLLM:
    """Responde con una lista fija de LLMReply y recuerda lo que recibió."""

    def __init__(self, replies: list[LLMReply]) -> None:
        self._replies = iter(replies)
        self.seen: list[list[Message]] = []

    async def generate(
        self, history: list[Message], system_prompt: str, tools: list[ToolSpec]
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
        llm, ToolRegistry([EcoTool()]), store or InMemorySessionStore(), "prompt", Limits()
    )


def _msg(text: str) -> IncomingMessage:
    return IncomingMessage(channel="test", user_id="1", text=text)


async def test_respuesta_directa():
    agent = _agent(FakeLLM([LLMReply(text="Hola")]))
    assert await agent.reply(_msg("hola")) == "Hola"


async def test_ejecuta_herramienta_y_devuelve_el_resultado_al_modelo():
    llm = FakeLLM(
        [
            LLMReply(tool_calls=(ToolCall("eco", {"valor": "x"}, "1"),)),
            LLMReply(text="Listo"),
        ]
    )
    assert await _agent(llm).reply(_msg("dale")) == "Listo"
    roles = [m.role for m in llm.seen[1]]
    assert roles == ["user", "assistant", "tool"]
    assert llm.seen[1][2].tool_results[0].data == {"valor": "x"}


async def test_respuesta_vacia_usa_fallback():
    assert await _agent(FakeLLM([LLMReply()])).reply(_msg("hola")) == FALLBACK_REPLY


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
            self, history: list[Message], system_prompt: str, tools: list[ToolSpec]
        ) -> LLMReply:
            self.turn += 1
            await asyncio.sleep(0.02)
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
            self, history: list[Message], system_prompt: str, tools: list[ToolSpec]
        ) -> LLMReply:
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
