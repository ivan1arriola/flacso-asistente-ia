import base64
import logging

import httpx
from google import genai
from google.genai import errors, types

from asistente.application.llm import LLMReply, Message, ProveedorNoDisponible, ToolCall, ToolSpec

log = logging.getLogger(__name__)

_TRANSITORIOS = {429, 500, 502, 503, 504}

# Por pedido; con los reintentos, una respuesta fallida tarda como máximo ~80 s.
_TIMEOUT_MS = 25_000


def _to_content(message: Message) -> types.Content:
    if message.role == "tool":
        return types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        name=r.name, response=r.data, id=r.call_id
                    )
                )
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
        motivo = response.candidates[0].finish_reason if response.candidates else "sin candidatos"
        log.warning("Gemini devolvió una respuesta sin contenido (motivo: %s)", motivo)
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

    def __init__(self, api_key: str, model: str, thinking_level: str = "low") -> None:
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(
                    attempts=3,
                    initial_delay=1.0,
                    max_delay=8.0,
                    http_status_codes=[429, 500, 502, 503, 504],
                ),
            ),
        )
        self._model = model
        niveles = {"MINIMAL", "LOW", "MEDIUM", "HIGH"}
        if thinking_level.upper() not in niveles:
            # El enum del SDK acepta cualquier valor con solo un aviso: se valida acá.
            raise ValueError(f"Nivel de razonamiento inválido: {thinking_level!r}")
        self._thinking_level = types.ThinkingLevel(thinking_level.upper())

    async def generate(
        self,
        history: list[Message],
        system_prompt: str,
        tools: list[ToolSpec],
        forzar_herramienta: str | None = None,
        obligar_herramienta: bool = False,
    ) -> LLMReply:
        declarations = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.parameters
            )
            for t in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            # Alcanza para la respuesta redactada (hasta ~1000 caracteres) más el razonamiento.
            max_output_tokens=1024,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
            tool_config=(
                types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(
                        mode=types.FunctionCallingConfigMode.ANY,
                        # Sin nombres, puede elegir cualquiera de las funciones ofrecidas.
                        allowed_function_names=[forzar_herramienta] if forzar_herramienta else None,
                    )
                )
                if forzar_herramienta or obligar_herramienta
                else None
            ),
            # Menos razonamiento = menos latencia en un bucle de varias llamadas por turno.
            thinking_config=types.ThinkingConfig(thinking_level=self._thinking_level),
            # Las funciones las ejecuta el código del asistente, no el SDK.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        try:
            response = await self._client.aio.models.generate_content(
                model=self._model, contents=[_to_content(m) for m in history], config=config
            )
        except errors.APIError as error:
            if error.code in _TRANSITORIOS:
                raise ProveedorNoDisponible(f"Gemini {error.code}") from error
            raise
        except httpx.HTTPError as error:
            raise ProveedorNoDisponible(type(error).__name__) from error
        return _to_reply(response)

    async def close(self) -> None:
        await self._client.aio.aclose()
