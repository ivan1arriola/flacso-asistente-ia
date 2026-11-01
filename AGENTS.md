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
| `application/` | `agent.py` (bucle mensaje → modelo → herramientas), `llm.py` (tipos neutrales), `ports.py` (`LLMClient`, `SessionStore`), `locks.py` (`KeyedLock`), `use_cases/`, `tools/`, `prompts.py`, `guardrails.py`. |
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
   error que el modelo explica. La única escritura del bot (registrar la consulta de precios)
   **no es una herramienta**: la dispara el código (`RegistrarConsultaPrecios`) después de que
   la persona confirma, nunca el modelo por su cuenta.
4. Una herramienta es un adaptador fino: valida con Pydantic, llama a un caso de uso,
   serializa, y puede emitir eventos que mueven la máquina de estados.
5. Los textos de WordPress se limpian con `infrastructure/wordpress/texto.py` antes de llegar
   al modelo.
6. Las intenciones son un conjunto **cerrado** (`domain/intenciones.py`). Cada turno la IA elige
   una (`ClasificadorIntencion`, herramienta forzada) y solo puede usar las herramientas que esa
   intención habilita (`RUTAS`). Para sumar una intención: agregarla al enum, a `_DESCRIPCIONES`
   y a `RUTAS`.
7. Los precios **nunca** se informan en el chat: se envían por correo. El proceso (`PRECIOS`) pide
   nombre, apellido, correo, país, profesión y nivel académico (los campos del formulario web
   «Más información»), resume, pide confirmación y registra la consulta en el puente
   `POST /flacso/v1/chatbot/consultas` del plugin; el correo lo manda Mautic desde el plugin.
   Los datos personales no quedan en el historial (se redactan) ni en los logs.

## Cómo correr

Python ≥ 3.12 (probado con 3.14). Docker disponible.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest -q                 # 109 tests, sin red
asistente-consola         # requiere GEMINI_API_KEY en .env
```

Con Docker: `docker compose run --rm consola`. PostgreSQL local:
`docker compose --profile db up -d db`, y en `.env`
`DATABASE_URL=postgresql+asyncpg://asistente:asistente@db:5432/asistente`.

Configuración en `.env` (ver `.env.example`; **nunca commitear `.env`**): `GEMINI_API_KEY`,
`GEMINI_MODEL`, `DATABASE_URL` (vacío = memoria), `WORDPRESS_BASE_URL`, `TIMEZONE`,
`INSCRIPCIONES_EMAIL`, `MAX_TOOL_ROUNDS`, `HISTORY_MAX_MESSAGES`, `FLACSO_INQUIRIES_TOKEN`
(mismo valor que `FLACSO_METABOT_INQUIRY_TOKEN` en `wp-config.php`; **vacío = modo prueba**: el
proceso de precios muestra lo que registraría pero no registra ni envía nada).

## Fuentes de datos (WordPress, solo GET, sin autenticación)

- Plugin propio `flacso/v1`: `/chatbot/catalogo`, `/ofertas/{id}`, `/cohortes`,
  `/seminarios/{id}`, `/ediciones`.
- Plugin propio `flacso-charlas/v1`: `/eventos`.
- REST estándar: `/wp/v2/pregunta-frecuente`, `/wp/v2/convenio`.
- `WordPressApi` cachea 5 min por proceso y sirve la última copia válida si el sitio falla.
- Verificado contra `https://flacso.edu.uy`: catálogo (66 programas), oferta con cohortes,
  eventos, 14 preguntas frecuentes y 46 convenios responden como espera el código.

## Estado actual

- Chat de punta a punta verificado por consola con `gemini-3.5-flash-lite`, `gemini-3.6-flash` y `gemini-3.5-flash`: búsqueda de
  programas, ficha con estado de inscripción, `/estado`, eventos. Tests pasando sin red.
- **Modelo:** El predeterminado es `gemini-3.5-flash-lite` con `GEMINI_THINKING_LEVEL=minimal`
  (1-2 s por consulta con herramientas, el más económico y con menor latencia). Como respaldo
  se usa `gemini-3.5-flash` (`GEMINI_FALLBACK_MODEL`). `gemini-3.8-flash` se colgaba por sobrecarga
  y `gemini-3.6-flash` tardó hasta 80 s o dio 504.
- **Intenciones y precios:** cada mensaje cuesta una llamada de clasificación más las de
  respuesta (3 o más), y los turnos del proceso de precios agregan una de interpretación. Con el
  plan gratuito (20 pedidos por día por modelo en las pruebas) se agota enseguida. Probado con
  Gemini real: la clasificación con herramienta forzada anda; el proceso completo se verificó con
  tests con modelo guionado, no con Gemini de punta a punta. El puente del plugin
  (`class-flacso-chatbot-inquiry-api.php`) se extendió con el canal `consola` y los campos país,
  profesión y nivel académico; hay que **desplegarlo** y configurar el token antes del registro real.
- **Ahorro de pedidos:** los mensajes que son solo un saludo, agradecimiento o despedida
  (`application/heuristicas.py`) se resuelven sin consultar al modelo para clasificar. Cualquier
  otra palabra manda el mensaje al clasificador.
- **Respaldo de proveedor:** con `GEMINI_FALLBACK_MODEL`, `LLMConRespaldo` conmuta ante
  `ProveedorNoDisponible` (429, 5xx, timeout) y deja descansar al principal 60 s. **Sin verificar
  con la API real:** si Gemini rechaza las firmas de razonamiento de un modelo cuando las recibe
  otro, la conmutación a mitad de un turno con herramientas fallaría.
- **Listas y botones (Strategy por canal):** `Agent.responder` devuelve una `Respuesta` neutral
  (texto + `Opcion`es, `application/respuesta.py`) sin límites de ningún medio; `Agent.reply`
  devuelve solo el texto. Cada canal tiene una estrategia (`Presentador`, en
  `application/presentacion.py`) que la convierte en los mensajes que ese medio admite
  (`MensajeTexto`, `MensajeRespuestasRapidas`, `MensajeBotones`, `MensajeLista`) y degrada lo que no
  soporta: sin botones de enlace la URL pasa al texto, sin botones las opciones se escriben debajo.
  Los límites viven en `Capacidades` (largo del mensaje, cantidad y largo de botones, carrusel). Para
  un canal nuevo: declarar sus `Capacidades` y registrar su presentador en `PRESENTADORES`; el
  transporte solo traduce esos mensajes a su formato (consola hoy, API de Meta después) y no decide
  nada. Las opciones las generan las herramientas (`Resultado.opciones`, con datos reales) y el
  proceso de precios; elegir una equivale a escribir su `valor`. La consola simula un DM de Instagram;
  `asistente-consola --como instagram|messenger|texto` simula otro medio. Los límites de Instagram y
  Messenger (botones de 20 caracteres, carrusel de 10, plantilla de 3 botones) están tomados de la
  documentación de Meta que se conocía al escribirlos: **verificarlos contra la actual** al construir
  el adaptador.
- **Carta con UTM:** al registrar la consulta de precios, si el programa es una **oferta** con
  inscripción **abierta**, el chat muestra además el enlace a su carta (`<url>/carta`, como arma el
  plugin) con `utm_source=<canal>&utm_medium=dm&utm_campaign=asistente_ia&utm_content=carta`
  (`carta_con_utm`, en `domain/consulta_precios.py`). Lo agrega el código al final del texto y como
  botón «Ver carta»; el modelo no escribe la URL. Seminarios y ofertas cerradas no la llevan. La
  convención UTM es del asistente (el plugin no define una): confirmarla con quien lee las métricas.
- **Tipo antes de listar:** `buscar_programas` y `buscar_convocatorias` no mezclan tipos. Si la
  persona no dijo si busca maestrías, diplomas, diplomados, especializaciones o seminarios (los
  tipos del catálogo, `TIPOS` en `domain/programas.py`) y hay resultados de más de uno, la
  herramienta devuelve `necesita_elegir_tipo` con la cantidad por tipo y las opciones para elegir,
  en lugar de la lista. Con un solo tipo lista hasta 10, con título y fecha o tipo, sin enlaces
  (el enlace llega con la ficha). Lo hace el código, no el prompt.
- **Mensajes directos:** el bot está pensado para DM de Instagram y Messenger: texto plano
  (`a_texto_plano` quita el Markdown aunque el modelo lo use) y tope por mensaje
  (`dividir_mensajes`, con el tope de cada canal en su `Capacidades`). La consola simula un DM de hasta 1000 caracteres.
  Pendiente para el canal real: responder 200 al webhook y procesar aparte, agrupar mensajes
  seguidos de la misma persona y respetar la ventana de 24 h de Meta.
- **Resiliencia:** el cliente de Gemini tiene tiempo máximo de 25 s por pedido y 3 intentos
  para 429 y 503 (`_TIMEOUT_MS` y `HttpRetryOptions` en `gemini/client.py`).
- **Plan gratuito:** 5 pedidos/min por modelo. Cada mensaje del usuario gasta 2 o más
  pedidos, así que 3-4 preguntas seguidas dan 429. Producción necesita plan pago.
- Si el proveedor falla, `Agent` registra el error y responde `FALLBACK_REPLY`.

## Pendientes, en orden sugerido

1. **Interfaz para Meta** en `interfaces/`: FastAPI con webhooks (Messenger/Instagram
   `/meta/webhook`, WhatsApp `/whatsapp/webhook`), validar `X-Hub-Signature-256` con el
   secreto de la app, responder 200 de inmediato y procesar en segundo plano. Normalizar a
   `IncomingMessage(channel, user_id, text)` y llamar `app.agent.reply(...)`.
2. **Interfaz para WordPress** (widget/endpoint) con el mismo patrón.
3. **Retención:** `SqlSessionStore.purge_older_than(fecha)` existe pero nada lo programa.
   Definir cuánto tiempo se guardan las conversaciones.
4. **Migraciones:** hoy `create_all` crea la tabla `sesiones`. Pasar a Alembic si el esquema
   crece.
5. **Verificar** los campos de `/flacso/v1/cohortes` y `/ediciones` contra el sitio (la
   regla de inscripción depende de `estado`, `estado_publicacion` y `preinscripcion`).
6. Sumar tests de herramientas y repositorios (hoy: agente con `FakeLLM`, mapeo de Gemini y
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
