# AGENTS.md — Asistente FLACSO Uruguay

Bot conversacional para mensajes directos que responde con datos de WordPress (ofertas
académicas, convenios, eventos, preguntas frecuentes). **La IA solo elige qué respuesta de un
catálogo corresponde y completa sus parámetros; el texto lo arma el código.** Hoy: consola + Gemini.
Objetivo: conectarlo a Meta (Messenger, Instagram, WhatsApp) y/o WordPress, con PostgreSQL
en producción y posibilidad de cambiar de proveedor de IA.

Responder siempre en español rioplatense (voseo) al usuario final y en los textos del bot.

## Arquitectura (hexagonal)

```text
interfaces/ → application/ → domain/        infrastructure/ implementa los puertos
```

| Carpeta (`src/asistente/`) | Qué hay |
|---|---|
| `domain/` | Entidades, reglas de inscripción (`reglas.py`), estado de la conversación (`conversacion.py`), datos y validación del proceso de pedir más información (`consulta_informacion.py`), tipos de programa (`programas.py`), puertos de datos (`ports.py`). Sin librerías externas. |
| `application/` | `agent.py` (mensaje → respuesta del catálogo), `selector.py` (la única llamada a la IA), `respuestas/` (el catálogo: `base.py`, `vistas.py` con **todos los textos**, una plantilla por respuesta), `proceso_informacion.py`, `presentacion.py` (estrategia por canal), `respuesta.py`, `heuristicas.py`, `llm.py` (tipos neutrales), `ports.py`, `locks.py`, `use_cases/`, `prompts.py`, `guardrails.py`. |
| `infrastructure/` | `gemini/client.py`, `wordpress/*` (REST; `consultas.py` registra la consulta), `storage/` (`memory.py`, `sql.py`, `serialization.py`). |
| `interfaces/` | `cli.py` (único canal hoy). |
| `container.py` | Única raíz de composición (`ensamblar_catalogo`). |

### Reglas que no se rompen

1. `application/` y `domain/` **no importan ningún SDK de proveedor**. `google.genai` solo
   aparece en `infrastructure/gemini/client.py`. Hablan con el modelo mediante `Message`,
   `ToolCall`, `ToolResult`, `ToolSpec` y `LLMReply` (`application/llm.py`).
2. Datos que solo entiende un proveedor viajan en `ToolCall.extra` (JSON serializable).
   Gemini guarda ahí la firma de razonamiento (`thought_signature`, base64) y exige
   recibirla de vuelta.
3. **La IA elige y completa; el código ejecuta y redacta.** En cada mensaje el `Selector` le
   ofrece al modelo el catálogo de respuestas como funciones y lo obliga a llamar a una
   (`obligar_herramienta`); sus parámetros son lo único que el modelo aporta. La respuesta la
   ejecuta una `Plantilla` (`application/respuestas/`): consulta el sitio, valida y arma texto y
   opciones con **datos reales**. Los textos viven en `respuestas/vistas.py` (y los del pedido de
   más información, en `proceso_informacion.py`). Trato de usted, tono institucional.
4. Las respuestas son de **solo lectura** y nunca lanzan: `Catalogo.ejecutar` convierte parámetros
   inválidos, una respuesta inexistente, un sitio caído o un fallo en un texto fijo. La única
   escritura del bot (registrar la consulta de precios) **no es una respuesta elegible**: la
   dispara el código (`RegistrarConsultaInformacion`) después de que la persona confirma, nunca el
   modelo por su cuenta.
5. Los textos de WordPress se limpian con `infrastructure/wordpress/texto.py` antes de mostrarse.
6. El catálogo es **cerrado** (`container.ensamblar_catalogo`). Para sumar una respuesta: una
   `Plantilla` con `name`, `description` (guía al modelo), `Params` (Pydantic) y `ejecutar`;
   registrarla en `ensamblar_catalogo`; su texto en `vistas.py`; su test. Los saludos
   (`heuristicas.py`) se resuelven sin IA.
7. Los precios **nunca** se informan en el chat: se envían por correo. La respuesta `pedir_informacion`
   inicia el proceso (`ProcesoInformacionFlow`), que pide nombre, apellido, correo, país, nivel académico
   (un enum, `NivelAcademico`) y profesión (opcional: si no la dan se registra «No responde»), los
   campos del formulario web «Más información»; resume, pide confirmación y
   registra la consulta en `POST /flacso/v1/chatbot/consultas` del plugin; el correo lo manda
   Mautic. Dentro del proceso, la IA solo **interpreta** lo que escribe la persona; todo lo que se
   le contesta es texto fijo. Los datos personales no quedan en el historial (se redactan) ni en
   los logs.

## Cómo correr

Python ≥ 3.12 (probado con 3.14). Docker disponible.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest -q                 # 241 tests, sin red
asistente-consola         # requiere GEMINI_API_KEY en .env
```

Con Docker: `docker compose run --rm consola`. PostgreSQL local:
`docker compose --profile db up -d db`, y en `.env`
`DATABASE_URL=postgresql+asyncpg://asistente:asistente@db:5432/asistente`.

Configuración en `.env` (ver `.env.example`; **nunca commitear `.env`**): `GEMINI_API_KEY`,
`GEMINI_MODEL`, `DATABASE_URL` (vacío = memoria), `WORDPRESS_BASE_URL`, `TIMEZONE`,
`INSCRIPCIONES_EMAIL`, `HISTORY_MAX_MESSAGES`, `FLACSO_INQUIRIES_TOKEN`
(mismo valor que `FLACSO_METABOT_INQUIRY_TOKEN` en `wp-config.php`; **vacío = modo prueba**: el
proceso de más información muestra qué programa se consultaría y aclara que no se envía nada, sin
datos personales en los logs).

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
  (1-2 s por consulta, el más económico y con menor latencia). Como respaldo
  se usa `gemini-3.5-flash` (`GEMINI_FALLBACK_MODEL`). `gemini-3.8-flash` se colgaba por sobrecarga
  y `gemini-3.6-flash` tardó hasta 80 s o dio 504.
- **Una llamada a la IA por mensaje:** el selector elige la respuesta y sus parámetros (antes
  eran 3 o más: clasificar, usar herramientas y redactar). Dentro del pedido de más información, una
  por mensaje para interpretar. Los saludos, agradecimientos y despedidas no gastan ninguna
  (`heuristicas.py`). Verificado con Gemini real (`gemini-3.5-flash-lite`): elige bien la
  respuesta y completa fechas y tipos; el recorrido de pedir más información funciona de punta a punta en
  modo prueba. El puente del plugin se extendió con el canal `consola` y los campos país,
  profesión y nivel académico: hay que **desplegarlo** y configurar el token antes del registro real.
- **Respaldo de proveedor:** con `GEMINI_FALLBACK_MODEL`, `LLMConRespaldo` conmuta ante
  `ProveedorNoDisponible` (429, 5xx, timeout) y deja descansar al principal 60 s. El historial
  guardado es solo texto (sin llamadas a herramientas ni firmas de razonamiento), así que el
  cambio de modelo en cualquier momento es seguro.
- **Listas y botones (Strategy por canal):** `Agent.responder` devuelve una `Respuesta` neutral
  (texto + `Opcion`es, `application/respuesta.py`) sin límites de ningún medio; `Agent.reply`
  devuelve solo el texto. Cada canal tiene una estrategia (`Presentador`, en
  `application/presentacion.py`) que la convierte en los mensajes que ese medio admite
  (`MensajeTexto`, `MensajeRespuestasRapidas`, `MensajeBotones`, `MensajeLista`) y degrada lo que no
  soporta: sin botones de enlace la URL pasa al texto, sin botones las opciones se escriben debajo.
  Los límites viven en `Capacidades` (largo del mensaje, cantidad y largo de botones, carrusel). Para
  un canal nuevo: declarar sus `Capacidades` y registrar su presentador en `PRESENTADORES`; el
  transporte solo traduce esos mensajes a su formato (consola hoy, API de Meta después) y no decide
  nada. Las opciones las generan las plantillas (`Salida.opciones`, con datos reales) y el
  proceso de más información; elegir una equivale a escribir su `valor`. La consola simula un DM de Instagram;
  `asistente-consola --como instagram|messenger|texto` simula otro medio. Los límites de Instagram y
  Messenger (botones de 20 caracteres, carrusel de 10, plantilla de 3 botones) están tomados de la
  documentación de Meta que se conocía al escribirlos: **verificarlos contra la actual** al construir
  el adaptador.
- **Respuestas deterministas:** casi todo lo que se dice es texto fijo con datos reales: fichas,
  listas, eventos, preguntas frecuentes (la respuesta del sitio, tal cual), convenios, contacto y
  todo el pedido de más información. Mismos datos, mismo texto: se prueba con textos exactos. Un cambio de
  redacción se hace en `vistas.py` o `proceso_informacion.py` y en su test.
- **Carta con UTM:** al registrar la consulta de precios, si el programa es una **oferta** con
  inscripción **abierta**, el chat muestra además el enlace a su carta (`<url>/carta`, como arma el
  plugin) con `utm_source=<canal>&utm_medium=dm&utm_campaign=asistente_ia&utm_content=carta`
  (`carta_con_utm`, en `domain/consulta_informacion.py`). Lo agrega el código al final del texto y como
  botón «Ver carta»; el modelo no escribe la URL. Seminarios y ofertas cerradas no la llevan. La
  convención UTM es del asistente (el plugin no define una): confirmarla con quien lee las métricas.
- **Confirmación segura:** `ProcesoInformacionFlow` solo registra si la persona confirma **sin
  correcciones en ese mensaje**; un dato distinto o inválido vuelve a mostrar el resumen, y «no, está
  mal» saca el pedido de la confirmación (un «sí» suelto no envía). Cada pedido tiene su
  `id_proceso` (entra en el `eventId`): reintentar el mismo pedido no se duplica en el sitio, un
  pedido nuevo meses después sí es otra consulta. Si el primer mensaje ya trae datos de contacto, la
  IA los completa en `pedir_informacion` y no se vuelven a pedir.
- **Datos personales:** correos y teléfonos se enmascaran en lo que se guarda del mensaje de la
  persona (`enmascarar_datos_personales`); durante el pedido los mensajes se redactan por completo.
  El simulador de registro conserva a lo sumo 50 consultas en memoria (solo pruebas).
- **Elegir escribiendo:** «2», «la segunda» se resuelven en `application/seleccion.py` con las
  opciones guardadas en `Sesion.opciones`, antes de llamar a la IA.
- **Contrato de WordPress:** `texto.correo()` y `texto.booleano()` normalizan lo que entrega el
  sitio (los correos llegan como **lista**; las banderas, como `"1"`/`""`). La caché solo sirve copias
  de hasta una hora si el sitio cae (`max_stale_segundos`). Las preguntas frecuentes exigen que la
  **pregunta** contenga la mitad de las palabras clave de la consulta.
- **Tipo antes de listar:** `buscar_programas`, `proximas_convocatorias`, `ficha_programa` y `pedir_informacion` no mezclan tipos. Si la
  persona no dijo si busca maestrías, diplomas, diplomados, especializaciones o seminarios (los
  tipos del catálogo, `TIPOS` en `domain/programas.py`) y hay resultados de más de uno, la
  respuesta pregunta cuál (con la cantidad por tipo y botones para elegir) en lugar de listar. Con un solo tipo lista hasta 10, con título y fecha o tipo, sin enlaces
  (el enlace llega con la ficha). Lo hace el código, no el prompt.
- **Mensajes directos:** el bot está pensado para DM de Instagram y Messenger: texto plano
  (`a_texto_plano` quita el Markdown aunque el modelo lo use) y tope por mensaje
  (`dividir_mensajes`, con el tope de cada canal en su `Capacidades`). La consola simula un DM de hasta 1000 caracteres.
  Pendiente para el canal real: responder 200 al webhook y procesar aparte, agrupar mensajes
  seguidos de la misma persona y respetar la ventana de 24 h de Meta.
- **Resiliencia:** el cliente de Gemini tiene tiempo máximo de 25 s por pedido y 3 intentos
  para 429 y 503 (`_TIMEOUT_MS` y `HttpRetryOptions` en `gemini/client.py`).
- **Plan gratuito:** topes bajos por modelo y por día. Con una llamada por mensaje alcanza para
  probar, pero producción necesita plan pago.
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
6. Sumar tests de los repositorios de WordPress con respuestas reales grabadas.

## Cómo agregar cosas

- **Respuesta del catálogo:** ver la regla 6 (plantilla en `application/respuestas/`, texto en
  `vistas.py`, registro en `container.ensamblar_catalogo`, test en `tests/test_respuestas.py`).
- **Proveedor de IA:** `infrastructure/<proveedor>/client.py` con una clase que cumpla
  `LLMClient` (traducir `Message`/`ToolSpec`/`LLMReply` al SDK) y elegirla en `container.py`.
- **Canal:** `interfaces/<canal>.py` que normalice a `IncomingMessage` y llame al agente.

## Convenciones

- Código y comentarios en español, como el resto del repo. Sin comentarios que repitan el código.
- Tests con pytest y `asyncio_mode = "auto"`; el agente se prueba con `ScriptLLM` (`tests/helpers.py`),
  que devuelve qué respuesta elegir, sin red.
- No agregar dependencias de proveedor fuera de `infrastructure/`.
