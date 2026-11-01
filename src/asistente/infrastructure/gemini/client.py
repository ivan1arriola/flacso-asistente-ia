import base64

from google import genai
from google.genai import types

from asistente.application.llm import LLMReply, Message, ToolCall, ToolSpec


# Por pedido; con los reintentos, una respuesta fallida tarda como máximo ~80 s.
_TIMEOUT_MS = 25_000


def _to_content(message: Message) -> types.Content:
    if message.role == "tool":
        return types.Content(
            role="user",
            parts=[
                types.Part.from_function_response(name=r.name, response=r.data)
                for r in message.tool_results
            ],
        )
    parts: list[types.Part] = []
    if message.text:
        parts.append(types.Part(text=message.text))
    for call in message.tool_calls:
        signature = call.extra.get("thought_signature")
        parts.append(
            types.Part(
                function_call=types.FunctionCall(name=call.name, args=call.args, id=call.id),
                # Gemini exige recibir de vuelta la firma de razonamiento.
                thought_signature=base64.b64decode(signature) if signature else None,
            )
        )
    return types.Content(role="model" if message.role == "assistant" else "user", parts=parts)


def _to_reply(response: types.GenerateContentResponse) -> LLMReply:
    if not response.candidates or not response.candidates[0].content:
        return LLMReply()
    text: list[str] = []
    calls: list[ToolCall] = []
    for part in response.candidates[0].content.parts or []:
        if part.function_call:
            fc = part.function_call
            extra = (
                {"thought_signature": base64.b64encode(part.thought_signature).decode()}
                if part.thought_signature
                else {}
            )
            calls.append(ToolCall(fc.name or "", dict(fc.args or {}), fc.id, extra))
        elif part.text and not part.thought:
            text.append(part.text)
    return LLMReply(text="".join(text), tool_calls=tuple(calls))


class GeminiClient:
    """Implementa el puerto LLMClient con el SDK oficial google-genai.

    Las opciones propias de Gemini (temperatura, grounding, caché, razonamiento)
    se configuran acá y no salen de esta carpeta.
    """

    def __init__(self, api_key: str, model: str) -> None:
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(
                    attempts=3,
                    initial_delay=1.0,
                    max_delay=8.0,
                    http_status_codes=[429, 503],
                ),
            ),
        )
        self._model = model

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
    ) -> LLMReply:
        declarations = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.parameters
            )
            for t in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
            temperature=0.3,
            # El bucle de herramientas lo controla Agent, con límites propios.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        response = await self._client.aio.models.generate_content(
            model=self._model, contents=[_to_content(m) for m in history], config=config
        )
        return _to_reply(response)
