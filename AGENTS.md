# AGENTS.md — Asistente FLACSO Uruguay

Bot conversacional que responde con datos de WordPress (ofertas académicas, convenios,
eventos, preguntas frecuentes) usando function calling. Hoy: consola + Gemini.
Objetivo: conectarlo a Meta (Messenger, Instagram, WhatsApp) y/o WordPress, con PostgreSQL
en producción y posibilidad de cambiar de proveedor de IA.

Responder siempre en español rioplatense (voseo) al usuario final y en los textos del bot.

## Arquitectura (hexagonal)

```text
interfaces/ → application/ → domain/        infrastructure/ implementa los puertos
```

| Carpeta (`src/asistente/`) | Qué hay |
|---|---|
| `domain/` | Entidades, reglas de inscripción (`reglas.py`), máquina de estados de la conversación (`conversacion.py`), puertos de datos (`ports.py`). Sin librerías externas. |
| `application/` | `agent.py` (bucle mensaje → modelo → herramientas), `llm.py` (tipos neutrales), `ports.py` (`LLMClient`, `SessionStore`), `use_cases/`, `tools/`, `prompts.py`, `guardrails.py`. |
| `infrastructure/` | `gemini/client.py`, `wordpress/*` (REST), `storage/` (`memory.py`, `sql.py`, `serialization.py`). |
| `interfaces/` | `cli.py` (único canal hoy). |
| `container.py` | Única raíz de composición. |

### Reglas que no se rompen

1. `application/` y `domain/` **no importan ningún SDK de proveedor**. `google.genai` solo
   aparece en `infrastructure/gemini/client.py`. Hablan con el modelo mediante `Message`,
   `ToolCall`, `ToolResult`, `ToolSpec` y `LLMReply` (`application/llm.py`).
2. Datos que solo entiende un proveedor viajan en `ToolCall.extra` (JSON serializable).
   Gemini guarda ahí la firma de razonamiento (`thought_signature`, base64) y exige
   recibirla de vuelta.
3. Las herramientas son **solo lectura** y nunca lanzan: `ToolRegistry.execute` devuelve un
   error que el modelo explica.
4. Una herramienta es un adaptador fino: valida con Pydantic, llama a un caso de uso,
   serializa, y puede emitir eventos que mueven la máquina de estados.
5. Los textos de WordPress se limpian con `infrastructure/wordpress/texto.py` antes de llegar
   al modelo.

## Cómo correr

Python ≥ 3.12 (probado con 3.14). Docker disponible.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest -q                 # 10 tests, sin red
asistente-consola         # requiere GEMINI_API_KEY en .env
```

Con Docker: `docker compose run --rm consola`. PostgreSQL local:
`docker compose --profile db up -d db`, y en `.env`
`DATABASE_URL=postgresql+asyncpg://asistente:asistente@db:5432/asistente`.

Configuración en `.env` (ver `.env.example`; **nunca commitear `.env`**): `GEMINI_API_KEY`,
`GEMINI_MODEL`, `DATABASE_URL` (vacío = memoria), `WORDPRESS_BASE_URL`, `TIMEZONE`,
`INSCRIPCIONES_EMAIL`, `MAX_TOOL_ROUNDS`, `HISTORY_MAX_MESSAGES`.

## Fuentes de datos (WordPress, solo GET, sin autenticación)

- Plugin propio `flacso/v1`: `/chatbot/catalogo`, `/ofertas/{id}`, `/cohortes`,
  `/seminarios/{id}`, `/ediciones`.
- Plugin propio `flacso-charlas/v1`: `/eventos`.
- REST estándar: `/wp/v2/pregunta-frecuente`, `/wp/v2/convenio`.
- `WordPressApi` cachea 5 min por proceso y sirve la última copia válida si el sitio falla.
- Verificado contra `https://flacso.edu.uy`: catálogo (66 programas), oferta con cohortes,
  eventos, 14 preguntas frecuentes y 46 convenios responden como espera el código.

## Estado actual

- Chat de punta a punta verificado por consola con `gemini-3.6-flash` y `gemini-3.5-flash`: búsqueda de
  programas, ficha con estado de inscripción, `/estado`, eventos. 10 tests pasan.
- **Modelo:** `gemini-2.5-flash` ya no está disponible para cuentas nuevas. El
  predeterminado es `gemini-3.5-flash` (8-13 s por consulta con herramientas). Al probar,
  `gemini-3.8-flash` se colgaba por sobrecarga y `gemini-3.6-flash` tardó hasta 80 s o dio 504:
  la latencia de Gemini varía mucho, conviene medirla antes de fijar un modelo.
- **Resiliencia:** el cliente de Gemini tiene tiempo máximo de 25 s por pedido y 3 intentos
  para 429 y 503 (`_TIMEOUT_MS` y `HttpRetryOptions` en `gemini/client.py`).
- **Plan gratuito:** 5 pedidos/min por modelo. Cada mensaje del usuario gasta 2 o más
  pedidos, así que 3-4 preguntas seguidas dan 429. Producción necesita plan pago.
- Si el proveedor falla, `Agent` registra el error y responde `FALLBACK_REPLY`.

## Pendientes, en orden sugerido

1. **Bloqueo por conversación:** dos mensajes simultáneos de la misma persona leen el mismo
   historial y el último en guardar pisa al otro. Necesario antes de abrir canales
   (asyncio.Lock por `session_key` si hay un solo proceso; bloqueo en la base si hay varios).
2. **Interfaz para Meta** en `interfaces/`: FastAPI con webhooks (Messenger/Instagram
   `/meta/webhook`, WhatsApp `/whatsapp/webhook`), validar `X-Hub-Signature-256` con el
   secreto de la app, responder 200 de inmediato y procesar en segundo plano. Normalizar a
   `IncomingMessage(channel, user_id, text)` y llamar `app.agent.reply(...)`.
3. **Interfaz para WordPress** (widget/endpoint) con el mismo patrón.
4. **Retención:** `SqlSessionStore.purge_older_than(fecha)` existe pero nada lo programa.
   Definir cuánto tiempo se guardan las conversaciones.
5. **Migraciones:** hoy `create_all` crea la tabla `sesiones`. Pasar a Alembic si el esquema
   crece.
6. **Verificar** los campos de `/flacso/v1/cohortes` y `/ediciones` contra el sitio (la
   regla de inscripción depende de `estado`, `estado_publicacion` y `preinscripcion`).
7. Definir `INSCRIPCIONES_EMAIL` en `.env`: sin él, la derivación no tiene correo general.
8. Sumar tests de herramientas y repositorios (hoy: agente con `FakeLLM`, mapeo de Gemini y
   el store SQL con SQLite).

## Cómo agregar cosas

- **Herramienta:** caso de uso en `application/use_cases/`, clase en `application/tools/`
  (hereda de `Tool`: `name`, `description`, `Input`, `run`), registrarla en `container.py`,
  test en `tests/`.
- **Proveedor de IA:** `infrastructure/<proveedor>/client.py` con una clase que cumpla
  `LLMClient` (traducir `Message`/`ToolSpec`/`LLMReply` al SDK) y elegirla en `container.py`.
- **Canal:** `interfaces/<canal>.py` que normalice a `IncomingMessage` y llame al agente.

## Convenciones

- Código y comentarios en español, como el resto del repo. Sin comentarios que repitan el código.
- Tests con pytest y `asyncio_mode = "auto"`; el agente se prueba con un `FakeLLM`, sin red.
- No agregar dependencias de proveedor fuera de `infrastructure/`.
