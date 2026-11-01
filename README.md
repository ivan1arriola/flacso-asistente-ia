# Asistente FLACSO Uruguay

Bot conversacional para mensajes directos (Instagram y Messenger) que responde con datos de
WordPress (posgrados, seminarios, eventos, convenios, preguntas frecuentes) y recibe pedidos de
más información (fechas, precios, etc.) que se envía por correo. La IA solo elige qué respuesta de un catálogo corresponde y
completa sus parámetros; el texto lo arma el código con datos reales, así que es siempre el mismo
para los mismos datos. Usa Gemini y funciona por consola; la capa de mensajes privados Meta
está preparada y probada localmente, desactivada hasta configurar y verificar las cuentas.

```text
Interfaz (consola / Meta) → IncomingMessage → Agent → Selector ⇄ LLMClient (Gemini)
                                                │        «elegí una respuesta y sus parámetros»
                                                ▼
                              Catálogo de respuestas → casos de uso → WordPress
                                                │
                                                ▼
                       Respuesta neutral → Presentador del canal → mensajes (texto, botones, listas)
```

## Documentación

Está en [`docs/`](docs/README.md): [arquitectura](docs/arquitectura.md),
[conversación y catálogo de respuestas](docs/conversacion.md),
[canales y presentación](docs/canales-y-presentacion.md) y
[operación](docs/operacion.md) (configuración y `asistente-config`, modo prueba, pruebas, problemas frecuentes y
pendientes). Las instrucciones para agentes de código están en [`AGENTS.md`](AGENTS.md).

## Capas

| Carpeta (`src/asistente/`) | Responsabilidad |
|---|---|
| `domain/` | Entidades, reglas y puertos de datos (`ports.py`). Sin dependencias externas. |
| `application/` | Agente, selector, catálogo, proceso de información y casos de uso neutrales. Define los puertos `LLMClient` y `SessionStore` y no identifica canales. |
| `infrastructure/` | Implementaciones: `gemini/`, `wordpress/`, `storage/` y `meta/` (seguridad, cliente y bandejas persistentes). |
| `interfaces/` | Consola, HTTP Meta, presentación por medio y atribución externa. |
| `container.py`, `meta_container.py` | Composición del núcleo y del adaptador de mensajería, respectivamente. |

La regla: `application` y `domain` no importan SDK de ningún proveedor.
`google.genai` solo aparece en `infrastructure/gemini/`.

## Proveedor de IA

El agente habla con `LLMClient` usando `Message`, `ToolCall`, `ToolResult` y `ToolSpec`
(`application/llm.py`), tipos propios y serializables. El historial guardado no depende
de ningún SDK.

- Las opciones propias de Gemini (nivel de razonamiento, reintentos, herramienta forzada,
  grounding, caché) se configuran dentro de `infrastructure/gemini/client.py` y no salen de ahí.
- Con `GEMINI_FALLBACK_MODEL`, un segundo cliente toma el relevo si el principal no está
  disponible (`LLMConRespaldo`).
- Los datos que solo entiende el proveedor viajan en `ToolCall.extra` (Gemini guarda ahí
  la firma de razonamiento que exige recibir de vuelta).
- Para sumar otro proveedor: crear `infrastructure/<proveedor>/client.py` con una clase
  que cumpla `LLMClient` y elegirla en `container.py`.

## Ejecutar

La capa de mensajes privados de Instagram/Messenger está preparada y desactivada por defecto.
Instalar `pip install -e ".[dev,meta]"` y ejecutar `asistente-meta`; ver
[configuración, capas y pruebas locales](docs/meta-mensajes-privados.md). No está conectada a
cuentas reales. El núcleo recibe claves opacas y texto, sin saber qué interfaz lo invocó.

```bash
cp .env.example .env            # completar GEMINI_API_KEY
docker compose run --rm consola # chatear por consola
docker compose --profile tests run --rm tests
```

Sin Docker: `pip install -e ".[dev]"`, `asistente-consola` y `pytest`. Sin
`FLACSO_INQUIRIES_TOKEN` el chat corre en **modo prueba**: no registra consultas ni envía
correos. `asistente-consola --como messenger|texto` simula otro medio. Sin
`FLACSO_INQUIRIES_TOKEN` el chat corre en **modo prueba**: no registra consultas ni envía
correos. `asistente-consola --como messenger|texto` simula otro medio.

## Agregar una respuesta

1. Una clase en `application/respuestas/` que herede de `Plantilla`: `name`, `description`,
   `Params` (Pydantic) y `ejecutar`, que devuelve la `Salida` (texto y opciones).
2. El texto, en `respuestas/vistas.py`.
3. Registrarla en `container.ensamblar_catalogo` y agregar su test con el texto exacto.

## Agregar un canal

Declarar las capacidades de su medio y registrar su presentador (`interfaces/presentacion.py`);
crear `interfaces/<canal>.py` que normalice cada mensaje a `IncomingMessage`, llame a
`app.agent.responder(...)`, pase la respuesta por `presentador_de(canal)` y traduzca los
mensajes resultantes al formato del medio. Para Meta, validar `X-Hub-Signature-256` con el
secreto de la app y responder 200 de inmediato. Detalle en
[canales y presentación](docs/canales-y-presentacion.md).
