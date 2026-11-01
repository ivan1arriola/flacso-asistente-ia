# Asistente FLACSO Uruguay

Bot conversacional que responde con datos de WordPress (ofertas académicas,
convenios, eventos) mediante function calling. Hoy usa Gemini y funciona por consola.

```text
Interfaz (consola / Meta / WordPress) → IncomingMessage → Agent ⇄ LLMClient
                                                            │
                                                      ToolRegistry → casos de uso → repositorios → WordPress
```

## Capas

| Carpeta (`src/asistente/`) | Responsabilidad |
|---|---|
| `domain/` | Entidades, reglas y puertos de datos (`ports.py`). Sin dependencias externas. |
| `application/` | Agente, casos de uso, herramientas, prompt y límites. Define los puertos `LLMClient` y `SessionStore` (`ports.py`) y el vocabulario neutral del modelo (`llm.py`). |
| `infrastructure/` | Implementaciones: `gemini/`, `wordpress/`, `storage/`. |
| `interfaces/` | Un adaptador por canal. Hoy: `cli.py`. |
| `container.py` | Único lugar donde se conectan las piezas. |

La regla: `application` y `domain` no importan SDK de ningún proveedor.
`google.genai` solo aparece en `infrastructure/gemini/`.

## Proveedor de IA

El agente habla con `LLMClient` usando `Message`, `ToolCall`, `ToolResult` y `ToolSpec`
(`application/llm.py`), tipos propios y serializables. El historial guardado no depende
de ningún SDK.

- Las opciones propias de Gemini (temperatura, grounding, caché, razonamiento) se
  configuran dentro de `infrastructure/gemini/client.py` y no salen de ahí.
- Los datos que solo entiende el proveedor viajan en `ToolCall.extra` (Gemini guarda ahí
  la firma de razonamiento que exige recibir de vuelta).
- Para sumar otro proveedor: crear `infrastructure/<proveedor>/client.py` con una clase
  que cumpla `LLMClient` y elegirla en `container.py`.

## Ejecutar

```bash
cp .env.example .env            # completar GEMINI_API_KEY
docker compose run --rm consola # chatear por consola
docker compose --profile tests run --rm tests
```

Sin Docker: `pip install -e ".[dev]"`, `asistente-consola` y `pytest`.

## Agregar una herramienta

1. Crear el caso de uso en `application/use_cases/` y la clase en `application/tools/`
   (hereda de `Tool`: nombre, descripción, `Input` Pydantic, `run`).
2. Registrarla en `container.py`.
3. Agregar su test en `tests/`.

## Agregar un canal

Crear `interfaces/<canal>.py` que normalice cada mensaje a `IncomingMessage`, llame a
`app.agent.reply(...)` y envíe la respuesta. Para Meta, validar `X-Hub-Signature-256`
con el secreto de la app y responder 200 de inmediato.
