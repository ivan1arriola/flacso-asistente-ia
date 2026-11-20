"""Mide la petición del selector con una conversación de ejemplo, sin consultar WordPress."""

import asyncio
import json
from datetime import date

import httpx

from asistente.application.llm import LLMReply, Message, ToolSpec
from asistente.application.selector import Selector
from asistente.config import get_settings
from asistente.container import build_catalogo
from asistente.domain.conversacion import EstadoConversacion
from asistente.domain.programas import Categoria, Foco
from asistente.infrastructure.wordpress.api import WordPressApi
from asistente.infrastructure.wordpress.consultas import SimuladorRegistroConsultas


def serializar(valor) -> str:
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":"))


class Medidor:
    async def generate(
        self, history: list[Message], system_prompt: str, tools: list[ToolSpec],
        *, obligar_herramienta: bool,
    ) -> LLMReply:
        assert obligar_herramienta and history[-1].role == "user" and tools
        settings = get_settings()
        declaraciones = [
            {"name": t.name, "description": t.description, "parametersJsonSchema": t.parameters}
            for t in tools
        ]
        contenidos = [
            {"role": "model" if m.role == "assistant" else m.role, "parts": [{"text": m.text}]}
            for m in history
        ]
        herramientas = [{"functionDeclarations": declaraciones}]
        medidas = {
            "Sistema": len(system_prompt),
            f"Herramientas ({len(tools)})": len(serializar(herramientas)),
            f"Historial y mensaje actual ({len(history)})": sum(len(m.text) for m in history),
        }
        for nombre, cantidad in medidas.items():
            print(f"{nombre}: {cantidad} caracteres")
        print(f"Total: {sum(medidas.values())} caracteres")
        pedir = next(h for h in declaraciones if h["name"] == "pedir_informacion")
        print(f"  pedir_informacion: {len(serializar(pedir))} caracteres")

        clave = settings.gemini_api_key.get_secret_value()
        if clave:
            modelo = f"models/{settings.gemini_model.removeprefix('models/')}"
            async with httpx.AsyncClient(timeout=25) as cliente:
                try:
                    respuesta = await cliente.post(
                        f"https://generativelanguage.googleapis.com/v1beta/{modelo}:countTokens",
                        headers={"x-goog-api-key": clave},
                        json={"generateContentRequest": {
                            "model": modelo,
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "tools": herramientas,
                            "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
                            "contents": contenidos,
                        }},
                    )
                    respuesta.raise_for_status()
                    print(f"Gemini ({modelo}): {respuesta.json()['totalTokens']} tokens")
                except httpx.HTTPStatusError as error:
                    print(f"Gemini countTokens no disponible (HTTP {error.response.status_code}).")
                except httpx.RequestError as error:
                    print(f"Gemini countTokens no disponible ({type(error).__name__}).")
        else:
            print("Gemini countTokens omitido: GEMINI_API_KEY vacía.")
        return LLMReply()


async def main() -> None:
    settings = get_settings()
    api = WordPressApi(settings.wordpress_base_url)
    try:
        medidor = Medidor()
        catalogo, _ = build_catalogo(settings, medidor, SimuladorRegistroConsultas(), api)
        historial = [
            Message(role="user", text="¿Qué diplomas ofrecen?"),
            Message(role="assistant", text="Encontramos dos diplomas. Elija una opción para ver su información."),
            Message(role="user", text="Quiero ver la información de «Diploma en Género»"),
            Message(role="assistant", text="Diploma en Género. Inscripciones abiertas. Modalidad virtual."),
            Message(role="user", text="¿Y los requisitos?"),
        ]
        estado = EstadoConversacion(foco=Foco(Categoria.OFERTA, 1, "Diploma en Género"))
        await Selector(medidor, catalogo).elegir(historial, estado, date(2026, 11, 20))
    finally:
        await api.close()


if __name__ == "__main__":
    asyncio.run(main())
