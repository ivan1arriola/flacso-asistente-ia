# AGENTS.md — Asistente FLACSO Uruguay

Bot conversacional para mensajes directos que responde con datos de WordPress (ofertas
académicas, convenios, eventos, preguntas frecuentes). **La IA solo elige qué respuesta de un
catálogo corresponde y completa sus parámetros; el texto lo arma el código.** Consola + Gemini,
con adaptadores de mensajes privados Instagram/Messenger preparados y desactivados por defecto.
Objetivo: conectarlo a Meta (Messenger, Instagram, WhatsApp) y/o WordPress, con PostgreSQL
en producción y posibilidad de cambiar de proveedor de IA.

Responder siempre en español rioplatense (voseo) al usuario final y en los textos del bot.

## Arquitectura (hexagonal)

```text
interfaces/ → application/ → domain/        infrastructure/ implementa los puertos
```

| Carpeta (`src/asistente/`) | Qué hay |
|---|---|
| `domain/` | Entidades, reglas de inscripción (`reglas.py`), búsqueda y siglas (`busqueda.py`), estado de la conversación (`conversacion.py`), datos y validación del proceso de pedir más información (`consulta_informacion.py`), tipos de programa (`programas.py`), puertos de datos (`ports.py`). Sin librerías externas. |
| `application/` | `agent.py` (mensaje → respuesta del catálogo), `selector.py` (la única llamada a la IA), `respuestas/` (el catálogo: `base.py`, `vistas.py` con **todos los textos**, una plantilla por respuesta), `proceso_informacion.py`, `retencion.py` (políticas de expiración y purga), `respuesta.py`, `heuristicas.py`, `llm.py` (tipos neutrales), `ports.py`, `locks.py`, `use_cases/`, `prompts.py`, `guardrails.py`. |
| `infrastructure/` | `gemini/client.py`, `wordpress/*` (REST; `consultas.py` registra la consulta), `storage/` (`memory.py`, `sql.py`, `serialization.py`). |
| `interfaces/` | `cli.py`, `meta/http.py` y `meta/worker.py`, `presentacion.py` y `atribucion.py`. `infrastructure/atribucion.py` declara el origen externo del registro. |
| `operacion/` | `asistente-config` (`cli.py`): ver y cambiar la configuración de Gemini por SSH. `variables.py` (lista cerrada y validación), `archivo_env.py` (leer/escribir el `.env` de forma atómica), `pendiente.py`, `aplicar.py` (con `Entorno` inyectable). Fuera de `domain/` y `application/`. |
| `container.py`, `meta_container.py` | Composición del núcleo y del adaptador Meta. |

### Reglas que no se rompen

El núcleo recibe `IncomingMessage(conversation_id, user_id, text)` con identidad opaca y devuelve
`Respuesta`. No decide canales ni importa adaptadores. La presentación, UTM, firmas, Graph y
destinatarios quedan fuera de `application/` y `domain/`. Ver `docs/meta-mensajes-privados.md`.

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
pytest -q                 # suite sin red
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
datos personales en los logs), más los parámetros propuestos de límites (`RATE_LIMIT_*`,
`RATE_LIMIT_ENABLED=false`) y retención (`SESSION_*`, `RETENTION_EXPIRATION_ENABLED=false`, `RETENTION_PURGE_ENABLED=false`
por defecto).

## Fuentes de datos (WordPress, solo GET, sin autenticación)

- Plugin propio `flacso/v1`: `/chatbot/catalogo`, `/ofertas` (para enriquecer `abreviacion` oficial de
  ofertas publicadas en el catálogo), `/ofertas/{id}`, `/cohortes`, `/seminarios/{id}`, `/ediciones`.
- Plugin propio `flacso-charlas/v1`: `/eventos`.
- REST estándar: `/wp/v2/pregunta-frecuente`, `/wp/v2/convenio`.
- `WordPressApi` cachea 5 min por proceso y sirve la última copia válida si el sitio falla (hasta 1 h).
- Verificado contra `https://flacso.edu.uy`: catálogo (66 programas), oferta con cohortes y
  `abreviacion` (`MEDUTIC` → `24160`), eventos, 14 preguntas frecuentes y 46 convenios responden
  como espera el código.

## Estado actual

- Chat de punta a punta verificado por consola con `gemini-3.5-flash-lite`, `gemini-3.6-flash` y `gemini-3.5-flash`: búsqueda de
  programas, ficha con estado de inscripción, `/estado`, eventos. Suite de tests sin red.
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
  `interfaces/presentacion.py`) que la convierte en los mensajes que ese medio admite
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
- **Configuración de Gemini con `asistente-config`:** solo 4 variables (`GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL`, `GEMINI_THINKING_LEVEL`), lista cerrada y formato estricto (sin saltos de línea ni `=`). `set` prepara, `show` da una huella, `apply <huella>` valida, **prueba Gemini**, respalda, escribe, recrea solo la API y comprueba la salud, o revierte. Nunca muestra ni registra un valor; `gemini_api_key` es `SecretStr`. No cambia Meta, la base ni el token de consultas. Diseño: `docs/superpowers/specs/2026-11-01-cli-configuracion-design.md`. Probar sus cambios siempre en carpetas temporales, nunca con el `.env` real.
- **Respuestas deterministas:** casi todo lo que se dice es texto fijo con datos reales: fichas,
  listas, eventos, preguntas frecuentes (la respuesta del sitio, tal cual), convenios, contacto y
  todo el pedido de más información. Mismos datos, mismo texto: se prueba con textos exactos. Un cambio de
  redacción se hace en `vistas.py` o `proceso_informacion.py` y en su test.
- **Carta con UTM:** al registrar la consulta de precios, si el programa es una **oferta** con
  inscripción **abierta**, el chat muestra además el enlace a su carta (`<url>/carta`, como arma el
  plugin), limpio en el texto y con `utm_source=<canal>&utm_medium=dm&utm_campaign=asistente_ia&utm_content=carta`
  **solo en el botón «Ver carta»** (`carta_con_utm`, en `interfaces/atribucion.py`). El núcleo entrega la carta
  sin UTM (`enlace_de_carta`) al final del texto y como botón; cada interfaz atribuye el botón con
  `atribuir_respuesta(respuesta, origen)`; el modelo no escribe la URL. El núcleo recibe `IncomingMessage(conversation_id, user_id, text)`
  con una clave opaca; el `eventId` usa `conversation_id` (con `consola:local` es idéntico al formato anterior). Seminarios y ofertas cerradas no la llevan. La
  convención UTM es del asistente (el plugin no define una): confirmarla con quien lee las métricas.
- **Confirmación segura y conciliación:** `ProcesoInformacionFlow` solo registra si la persona confirma **sin
  correcciones en ese mensaje** y con la confirmación vigente (`confirmacion_expirada=False`); un dato
  distinto, inválido o una confirmación vencida tras horas de inactividad vuelve a mostrar el resumen, y «no, está
  mal» saca el pedido de la confirmación (un «sí» suelto no envía). Cada pedido tiene su
  `id_proceso` (entra en el `eventId`): reintentar el mismo pedido no se duplica en el sitio, un
  pedido nuevo meses después sí es otra consulta. Si el registro remoto da timeout/5xx
  (`no_disponible`), el pedido queda con `registro_incierto=True` y la política de retención preserva su
  `id_proceso` durante la ventana de conciliación. Si el primer mensaje ya trae datos de contacto, la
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
- **Tipo antes de listar y búsqueda por siglas:** `buscar_programas`, `proximas_convocatorias`,
  `ficha_programa` y `pedir_informacion` no mezclan tipos (`Diploma` y `Diplomado` nunca se fusionan).
  `BuscarProgramas.ejecutar` busca por: (1) título completo y en orden, (2) `abreviacion` oficial de
  WordPress (p. ej. `MEDUTIC` → oferta `24160`), (3) `alias` verificado, (4) todas las palabras en
  `nombre` + `tipo`, y (5) `siglas_derivadas` explícitas (p. ej. `MEIT`). Ante ambigüedad entre
  múltiples programas, `ResolverPrograma` pide aclaración con opciones antes de elegir.
- **Cierre coordinado de recursos:** `Aplicacion.close()` cierra la tarea de purga (si estuviera
  activa), `GeminiClient`/`LLMConRespaldo`, `WordPressApi`, `WordPressRegistroConsultas` y
  `SessionStore`. `cli.py` lo ejecuta dentro del `try ... finally` de `asyncio.run(...)` ante salida
  normal, interrupción o error, sin filtrar secretos ni datos personales en los logs.
- **Límites por persona y retención/expiración (propuestas configurables):** `LimitadorFrecuencia`
  (`application/guardrails.py`) y `PoliticaRetencion` (`application/retencion.py`) están implementados y
  probados con relojes inyectables. En el código (y en `.env.example`) las cuotas, la expiración lógica
  y la purga automática están **desactivadas por defecto** (`RATE_LIMIT_ENABLED=false`,
  `RETENTION_EXPIRATION_ENABLED=false`, `RETENTION_PURGE_ENABLED=false`), pero **producción
  (`deploy/compose.production.yml`) las activa las tres** sin redefinir plazos: rigen los valores por
  defecto (8 mensajes/60 s, opciones 1 h, resumen 2 h, pedido incompleto 24 h, inactividad 180 días,
  purga a 30 días). El compose afirma una aprobación del 02/11/2026 sin otro registro: esos valores
  siguen **pendientes de aprobación formal**. Cambiar valores no activa políticas. Ver nombres y unidades vigentes en `.env.example` y
  `docs/operacion.md`; los nombres de variables de la primera entrega fueron corregidos.
- **Restricción de un solo proceso:** `KeyedLock` y `LimitadorFrecuencia` operan en memoria del
  proceso. El despliegue está restringido explícitamente a **una sola instancia / `--workers 1`**
  hasta implementar bloqueo distribuido en PostgreSQL.
- **Mensajes directos:** el bot está pensado para DM de Instagram y Messenger: texto plano
  (`a_texto_plano` quita el Markdown aunque el modelo lo use) y tope por mensaje
  (`dividir_mensajes`, con el tope de cada canal en su `Capacidades`). La consola simula un DM de hasta 1000 caracteres.
  La capa Meta persiste antes del 200, procesa aparte y comprueba una ventana conservadora de
  24 h. Pendiente: agrupar mensajes seguidos y validar comportamiento con cuentas reales.
- **Resiliencia:** el cliente de Gemini tiene tiempo máximo de 25 s por pedido y 3 intentos
  para 429 y 503 (`_TIMEOUT_MS` y `HttpRetryOptions` en `gemini/client.py`).
- **Plan gratuito:** topes bajos por modelo y por día. Con una llamada por mensaje alcanza para
  probar, pero producción necesita plan pago.
- Si el proveedor falla, `Agent` registra el error y responde `FALLBACK_REPLY`.
- **Panel `/admin` y avisos:** El panel web local permite gestionar disparadores de palabras clave para comentarios y publicaciones de Instagram, moderar intervenciones, ajustar la configuración en caliente (credenciales, modelos y parámetros sin reiniciar), administrar cuentas y probar respuestas en un chat integrado. Además, cuenta con avisos por Telegram para alertas operativas y decisiones de moderación asistida.

- **Publicaciones, historias y anuncios de Meta:** `eventos.py` lee `reply_to.story`, adjuntos
  `ig_post`/`share`/`ig_reel`/`story_mention` y `referral` de anuncios Click-to-Message. El programa se
  resuelve por disparador del panel (historias y anuncios se cargan por id: no tienen epígrafe), por el
  epígrafe o por la media en Graph (con caché y 2,5 s de tope). Adjunto sin texto o pedido genérico abre
  la ficha sin IA; precios siempre van a `pedir_informacion`. Los cuerpos de la cola se vacían al
  terminar el evento. Campos confirmados con la documentación de Meta, **pendiente validar con
  tráfico real**. No agrupa mensajes partidos.
- **Búsqueda tolerante:** el paso por palabras ignora palabras vacías; sin resultados reintenta sin
  tipo y luego ordena por palabras en común (Diploma/Diplomado tolerados solo ahí). Una coincidencia
  aproximada siempre se confirma con la persona. Fichas y FAQ ocultan importes copiados de WordPress.
- **Vínculo de publicaciones (`META_PUBLICACIONES_ENABLED`):** tabla `meta_publicaciones` (`infrastructure/meta/publicaciones.py`); `interfaces/meta/publicaciones.py` detecta publicaciones nuevas (barrido diario 09:00, `/publicaciones`, «Buscar nuevas ahora» o un comentario/DM), sugiere programas, seminarios y eventos y avisa por Telegram (confirmar, sin vínculo o editar en `/admin/publicaciones`). `interfaces/meta/telegram.py` reparte el webhook (`m:` moderación, `p:` publicaciones, comandos). Las respuestas usan las etiquetas después del disparador explícito y antes del epígrafe y la IA (`vinculos_publicacion` para eventos).
- **Tokens:** elegir una opción por número o botón no llama a Gemini; el historial guarda resúmenes de
  fichas y listas; prefijo de system y herramientas estable (fecha y foco van en el último mensaje);
  `max_output_tokens=256`. Medir con `scripts/medir_prompt.py`.

## Pendientes, en orden sugerido

1. **Activar y verificar Meta con cuentas de prueba:** la capa de DMs Instagram/Messenger está
   implementada, sin despliegue ni mensajes reales. Endpoints `/meta/{canal}/webhook`, firma por
   cuenta, inbox/outbox SQL y consumidor único. Configuración en `docs/meta-mensajes-privados.md`.
   Comentarios y WhatsApp siguen fuera de alcance. No agrupa mensajes consecutivos todavía.
2. **Aprobar políticas de límites y retención:** revisar los valores propuestos en `.env.example` /
   `config.py` y decidir si se activa `RETENTION_PURGE_ENABLED=true`.
3. **Escalado multi-proceso:** bloqueo transaccional en PostgreSQL (`SELECT … FOR UPDATE` o advisory
   locks en `SqlSessionStore`) si se pasa de `--workers 1` a múltiples workers/réplicas.
4. **Incluir `abreviacion` en `/flacso/v1/chatbot/catalogo`** del plugin WordPress para prescindir
   de la consulta complementaria a `/flacso/v1/ofertas`.
5. **Interfaz para WordPress** (widget/endpoint) con el mismo patrón.
6. **Migraciones:** hoy `create_all` crea la tabla `sesiones`. Pasar a Alembic si el esquema
   crece.
7. **Verificar** los campos de `/flacso/v1/cohortes` y `/ediciones` contra el sitio (la
   regla de inscripción depende de `estado`, `estado_publicacion` y `preinscripcion`).
8. Sumar tests de los repositorios de WordPress con respuestas reales grabadas.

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
