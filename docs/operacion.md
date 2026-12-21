# Operación

Configuración, puesta en marcha, conexión con WordPress, pruebas y problemas frecuentes.

## Puesta en marcha

Python 3.12 o superior (probado con 3.14).

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy .env.example .env      # completar GEMINI_API_KEY
asistente-consola
```

Con Docker (perfiles en `docker-compose.yml`):

```bash
docker compose run --rm consola                 # chat por consola
docker compose --profile tests run --rm tests   # pruebas
docker compose --profile db up -d db            # PostgreSQL local
```

Para PostgreSQL local, en `.env`:
`DATABASE_URL=postgresql+asyncpg://asistente:asistente@db:5432/asistente`.

> **Restricción de despliegue (un solo proceso):** `KeyedLock` y `LimitadorFrecuencia` viven en la
> memoria del proceso. El servicio debe ejecutarse con **un solo worker y una sola réplica** (por
> ejemplo, `uvicorn ... --workers 1`). Escalar a múltiples procesos requiere bloqueo transaccional
> en PostgreSQL (`SELECT … FOR UPDATE` o advisory locks) y estado compartido.

## Configuración

Para usar la consola, copiá `.env.example` y completá `GEMINI_API_KEY`. Guardá en `.env` solo los
valores que necesites definir o cambiar respecto de los predeterminados. También podés usar variables
de entorno. **Nunca commitees `.env`.**

Para editar la configuración desde el panel, usá `DATABASE_URL` con una base persistente. Si todavía
no hay usuarios activos, configurá `ADMIN_TOKEN` para el primer acceso. Con el panel habilitado podés
cargar desde ahí los valores de Gemini, Meta y Telegram, además de ajustar límites y retención.

| Variable | Por defecto | Qué hace |
|---|---|---|
| `GEMINI_API_KEY` | — | Clave de Google AI. Obligatoria. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Modelo principal. |
| `GEMINI_THINKING_LEVEL` | `minimal` | Razonamiento: `minimal`, `low`, `medium` o `high`. Más bajo = menos latencia y costo. Un valor inválido hace fallar el arranque. |
| `IA_REDACTA_RESPUESTAS` | `false` | En las respuestas informativas (fichas, preguntas frecuentes, convenios, eventos), la IA elige la respuesta prehecha o redacta una nueva con sus datos (una llamada más por turno). Si el texto no pasa la verificación, se envía la prehecha. Editable en el panel. |
| `GEMINI_FALLBACK_MODEL` | vacío | Modelo de respaldo, con cuota propia, si el principal da 429, 5xx o timeout. Vacío = sin respaldo. |
| `DATABASE_URL` | vacío | Vacío = sesiones en memoria (se pierden al reiniciar). En producción, PostgreSQL. |
| `WORDPRESS_BASE_URL` | `https://flacso.edu.uy` | Sitio del que se leen los datos. |
| `TIMEZONE` | `America/Montevideo` | Para fechas y eventos. |
| `INSCRIPCIONES_EMAIL` | vacío | Correo general de contacto. Sin él, no hay correo general al derivar. |
| `FLACSO_INQUIRIES_TOKEN` | vacío | Token del puente de consultas del plugin. **Vacío = modo prueba.** |
| `HISTORY_MAX_MESSAGES` | `30` | Mensajes que se conservan de cada conversación. |

### Parámetros propuestos de límites y retención (pendientes de aprobación)

Los valores por defecto en `config.py`, `guardrails.py` y `retencion.py` son **propuestas técnicas
configurables** (no decisiones cerradas). Conviene distinguir cuatro planos:

1. **Defaults del código (`.env.example` y `Settings`):** los tres interruptores
   (`RATE_LIMIT_ENABLED`, `RETENTION_EXPIRATION_ENABLED` y `RETENTION_PURGE_ENABLED`) están en
   `false` por defecto. Cambiar un plazo o una cuota numérica no activa la política por sí solo.
2. **Overrides versionados en `deploy/compose.production.yml`:** el bloque `environment:` del
   servicio `api` fija explícitamente `RATE_LIMIT_ENABLED: "true"`,
   `RETENTION_EXPIRATION_ENABLED: "true"` y `RETENTION_PURGE_ENABLED: "true"`, sin redefinir
   ningún plazo ni cuota numérica.
3. **Efecto efectivo al desplegar `deploy/compose.production.yml`:** en Docker Compose, el bloque
   `environment:` sobrescribe los valores de `.env` para esos tres indicadores. Por lo tanto, al
   desplegar este compose (y salvo que exista un ajuste posterior guardado desde
   `/admin/configuracion` en `configuracion_panel`), la API arranca con límites de frecuencia,
   expiración lógica al cargar sesiones y purga física periódica de la tabla `sesiones` activos,
   usando los umbrales del `.env` del servidor o, si se omiten, los defaults de la tabla siguiente
   (8 mensajes/60 s, margen 4, 120 llamadas de IA, 4 turnos en cola; opciones 1 h, confirmación
   2 h, pedido incompleto 24 h, inactividad 180 días, conciliación 30 días, purga tras 30 días
   cada hora; el caso más sensible es `SESSION_OPTIONS_TTL_SECONDS`: con opciones vencidas, un
   número suelto se resuelve contra el menú inicial fijo si ya hubo conversación, en vez de pedir
   «Elija una opción»). La purga periódica solo elimina filas inactivas de `sesiones` (preservando
   `registro_incierto=True` dentro de su ventana); no purga las tablas Meta.
4. **Estado de aprobación institucional:** los plazos de retención, expiración y límites siguen
   **pendientes de definición y aprobación institucional**. Que `deploy/compose.production.yml`
   active esas banderas no constituye aprobación institucional ni existe registro de aprobación
   para esos valores; tampoco implica aprobación para la retención de las bandejas y tablas de
   Meta. Hasta contar con definición institucional formal, no debe asumirse que esos valores
   estén aprobados.

| Variable | Propuesta por defecto | Qué regula |
|---|---|---|
| `RATE_LIMIT_ENABLED` | `false` | Habilita las cuotas por conversación, el tope global de IA y el tope de cola. El recorte de historial sigue vigente aunque esté desactivado. |
| `RATE_LIMIT_MAX_MESSAGES` | `8` | Mensajes admitidos por conversación en la ventana normal (contempla escritura fragmentada en 2–4 mensajes). |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Ventana en segundos del límite por conversación. |
| `RATE_LIMIT_ACTIVE_ORDER_MARGIN` | `4` | Margen adicional en la misma ventana con un pedido activo. Cancelar se procesa sin consumir IA. |
| `RATE_LIMIT_GLOBAL_MAX_LLM_CALLS` | `120` | Tope de llamadas lógicas al modelo por proceso; comparte `RATE_LIMIT_WINDOW_SECONDS`. Los reintentos HTTP y el respaldo no son llamadas lógicas adicionales de este contador. |
| `RATE_LIMIT_MAX_QUEUED_PER_SESSION` | `4` | Tope de turnos activos o esperando el bloqueo de una conversación. |
| `RETENTION_EXPIRATION_ENABLED` | `false` | Habilita la caducidad al cargar; puede recortar datos que se persistirán en el siguiente guardado. No habilita la purga. |
| `SESSION_OPTIONS_TTL_SECONDS` | `3600` | Vigencia de opciones guardadas: 1 hora. |
| `SESSION_IDLE_TTL_SECONDS` | `15552000` | Expiración lógica tras 180 días de inactividad. |
| `SESSION_CONFIRMATION_TTL_SECONDS` | `7200` | Vigencia del resumen: 2 horas. Un «sí» posterior exige revisar el resumen de nuevo. |
| `SESSION_PENDING_ORDER_TTL_SECONDS` | `86400` | Pedido incompleto inactivo: 24 horas. |
| `SESSION_UNCERTAIN_RECONCILIATION_TTL_SECONDS` | `2592000` | Conserva la identidad de un pedido incierto durante 30 días de inactividad. |
| `SESSION_RETENTION_DAYS` | `30` | Umbral de inactividad para la purga física. |
| `RETENTION_PURGE_ENABLED` | `false` | Activa o desactiva `TareaPurgaPeriodica` (`PurgarSesionesVencidas`). **Dejar en `false` hasta aprobar la política.** |
| `RETENTION_PURGE_INTERVAL_SECONDS` | `3600` | Intervalo de ejecución de la tarea de purga cuando está habilitada. |

La purga es independiente: `RETENTION_PURGE_ENABLED=true` permite borrar filas aun cuando la
expiración lógica esté apagada. Revisar también el plazo de conciliación antes de activarla.
No activar ninguno de los tres indicadores solo para probar la consola sobre datos reales.

**Corrección de configuración del 01/11/2026:** los nombres publicados en la primera entrega
(`RATE_LIMIT_ACTIVE_ORDER_BONUS`, `RATE_LIMIT_MAX_GLOBAL_LLM`, `MAX_PENDING_PER_CONVERSATION`
y `RETENTION_*_TTL_HOURS/DAYS`) no eran leídos por `Settings`. Reemplazarlos por los nombres de
esta tabla, convirtiendo horas/días a segundos donde corresponda. Se eliminó
`RATE_LIMIT_GLOBAL_LLM_WINDOW_SECONDS`: ambos contadores comparten `RATE_LIMIT_WINDOW_SECONDS`.
El `.env` real no fue modificado por esta corrección.

La construcción con `build_application` no inicia tareas. La CLI llama a `await app.start()`
dentro del loop y siempre ejecuta `await app.close()` al salir. Otros canales pueden usar
`async with app`; `start()` es idempotente mientras la aplicación esté abierta y rechaza una
aplicación ya cerrada.

## Configuración desde el panel web (`/admin/configuracion`)

Los usuarios con rol `admin` pueden ajustar variables operativas directamente desde el panel sin recrear el contenedor:
- **Gemini:** clave de API, modelo principal, modelo de respaldo y nivel de razonamiento. Se ejecuta una sonda mínima a Gemini antes de aplicar cualquier cambio; si Google rechaza la clave o el modelo, no se guarda nada y se mantiene la configuración anterior.
- **Instagram y Facebook (Messenger):** cada canal tiene su bloque con su interruptor, ID de cuenta o página, token de acceso y secreto de la app. La versión de Graph y el token de verificación del webhook son comunes y están en «Meta: datos comunes». WhatsApp figura como «en proceso», sin campos.
- **Respuestas automáticas, retención y avanzado:** pausa, límite por persona y freno de bucles arriba de todo; luego retención de datos y, plegados en «Avanzado», vigencias, tiempos de espera y capacidad. Los tiempos se muestran en minutos, horas o días (se siguen guardando en segundos) y cada ajuste trae su efecto y su valor por defecto. «Envíos reales» (modo prueba si está apagado) queda en la zona de riesgo.
- **Registro institucional (`FLACSO_INQUIRIES_TOKEN`):** token para registrar pedidos de información reales que disparan correos en Mautic.
- **Envíos reales (`META_SEND_ENABLED`):** solo un administrador puede encenderlo, marcando obligatoriamente una casilla de confirmación explícita.

Elegí «Redefinir» o «Definir» para habilitar un campo. «Cancelar» descarta lo escrito en ese campo.
Los cambios se guardan al pulsar «Aplicar cambios».

**Prioridad y persistencia:**
1. Los valores guardados desde el panel se persisten en la tabla `configuracion_panel` de la base y tienen prioridad sobre la configuración base, que reúne las variables del entorno, el `.env` y los valores predeterminados.
2. Para quitar un valor guardado en el panel, tildá «Usar el valor de la configuración base» en el campo correspondiente.
3. Se mantiene una bitácora de auditoría en la tabla `configuracion_cambios` visible en pantalla («Últimos cambios»), que registra fecha UTC, usuario responsable, nombre de variable y acción (`cambio` o `restaurar`), sin registrar nunca valores ni secretos.
4. Las variables de infraestructura crítica (`DATABASE_URL`, `ADMIN_TOKEN`, `ADMIN_SESSION_SECRET`, `ENTORNO`, `WORDPRESS_BASE_URL`, `TIMEZONE`, `INSCRIPCIONES_EMAIL`) se modifican por SSH en el servidor.
5. Los usuarios con rol `editor` únicamente pueden consultar el estado de la configuración en modo de solo lectura.

## Cambiar la configuración de Gemini (`asistente-config`)

Para cambiar la clave, el modelo, el respaldo o el nivel de razonamiento sin editar el `.env` a mano.
Se usa por SSH, en la carpeta del proyecto. Solo permite esas 4 variables; **nunca muestra una clave
completa** (solo sus últimos 4 caracteres). Diseño y motivos:
[`docs/superpowers/specs/2026-11-01-cli-configuracion-design.md`](superpowers/specs/2026-11-01-cli-configuracion-design.md).

```bash
asistente-config status                              # qué configuración hay, sin secretos
asistente-config set --modelo gemini-3.5-flash --razonamiento low
asistente-config set --clave                         # pide la clave sin mostrarla
asistente-config show                                # qué cambiaría + una huella
asistente-config apply 4cfbf9495659                  # aplica SOLO lo que revisaste
```

`set` solo **prepara** (`.env.pendiente`): no cambia nada activo ni reinicia. `apply` exige la huella
que mostró `show` y entonces: valida con el mismo `Settings` del servicio, **prueba Gemini** con la
configuración nueva, respalda el `.env`, lo reescribe, recrea **solo** el servicio de la API y comprueba
su salud. Si no queda sano, restaura el `.env` anterior. Opciones útiles: `--sin-respaldo` (quita el
modelo de respaldo), `--clave-stdin`, `--omitir-sonda` (sin red), `--sin-reinicio` (solo escribe el
archivo; recrear el servicio queda a mano) y `descartar`.

Se adapta al servidor con `--env` / `ASISTENTE_ENV_FILE`, `--servicio` / `ASISTENTE_SERVICIO` (por
defecto `meta`), `--perfil` / `ASISTENTE_PERFIL` (`meta`), `--directorio` / `ASISTENTE_COMPOSE_DIR` (donde
está `docker-compose.yml`) y `--url` / `ASISTENTE_URL` (`http://127.0.0.1:8000`).

**Archivos** que deja junto al `.env` (todos privados): `.env.pendiente`, los últimos 5 respaldos
`.env.bak.<fecha>` (copias exactas; **guardan claves viejas**: protegé la carpeta), `.env.cambios.log`
(quién, cuándo y qué variables, nunca valores) y `.env.lock`.

**Si algo sale mal:** un error de la sonda o de validación no cambia nada. Si falló la salud, el comando
ya restauró el `.env` y lo dice; el pendiente sigue guardado. Si ni la reversión levantó el servicio, el
mensaje indica el respaldo: copiarlo sobre `.env` y recrear el servicio a mano. Un `.env.lock` huérfano
(tras un corte) se borra a mano.

> Aplicar con Meta activo recrea la API y deja trabajos en curso en «revisión»: conviene hacerlo sin
> actividad. `status` muestra el estado del **archivo**, no el de un contenedor ya en ejecución.

## Arranque en producción y backups

Para un despliegue nuevo con `deploy/compose.production.yml`, definí `ENTORNO=produccion`,
`POSTGRES_PASSWORD`, `RELEASE_ID`, `DATABASE_URL` y `GEMINI_API_KEY` en el `.env` del servidor.
Agregá `ADMIN_TOKEN` si necesitás habilitar el primer acceso al panel.

Con `ENTORNO=produccion` el servicio **no arranca** si falta `GEMINI_API_KEY`, si `DATABASE_URL` no es
PostgreSQL, o si se habilitan envíos reales (`META_SEND_ENABLED=true`) sin `FLACSO_INQUIRIES_TOKEN` o
sin `RATE_LIMIT_ENABLED` (`Settings.problemas_produccion`; el mensaje nunca incluye valores).
`deploy/compose.production.yml` fija `RATE_LIMIT_ENABLED`, `RETENTION_EXPIRATION_ENABLED` y
`RETENTION_PURGE_ENABLED` en `"true"` por encima de `.env` (por lo que al desplegarlo quedan activos
con los umbrales de `.env` o los defaults del código, salvo override desde `/admin/configuracion`).
Esto **no** implica aprobación institucional: los plazos y cuotas siguen pendientes de definición, y
esa purga alcanza solo a `sesiones` (no a las bandejas ni tablas de Meta).

Backup de PostgreSQL: `deploy/backup-db.sh` (volcado comprimido y verificado, rotación de 14 días por
defecto, `BACKUP_DIR`/`BACKUP_DIAS`). Programarlo con cron en el servidor y **probar una restauración**
antes de confiar en él. Los tests corren en CI (`.github/workflows/tests.yml`).

## Comentarios públicos de Instagram (palabras clave)

Un comentario con una palabra clave («género», «salud mental») abre un mensaje privado con una
respuesta del catálogo (ficha, lista, eventos…) y, **solo si el privado salió bien**, el bot responde en el
comentario. Decide el código, no la IA. Sin palabra clave, un pedido genérico («info», «costos») usa el
programa asociado a la publicación o pregunta sobre qué quiere consultar; felicitaciones y debates no abren nada.

**Tres tipos de publicación** (programa por defecto de la publicación, con palabras clave vacías y su ID):
una propuesta → `ficha_programa`; varias propuestas (p. ej. un convenio) → `elegir_programa`, con los títulos separados
por `;`, y el privado las lista numeradas («Responda con el número»); una categoría («Seminarios de noviembre») →
`proximas_convocatorias` con el tipo. Quien vuelve a comentar la misma publicación no recibe otro privado, y los correos o
teléfonos que la gente escribe en el comentario se enmascaran antes de guardarse.

**Publicación de cada regla:** el panel ya no administra palabras clave; se indica el ID de la publicación con `--publicacion` en `asistente-palabras` (ver más abajo).

**Panel web** en `https://ia.flacso.edu.uy/admin` (abre en «Probar chat»). Requiere base persistente. Si `ADMIN_TOKEN`
está vacío y no hay usuarios activos, responde 404. Para el primer acceso con la cuenta `admin`,
se puede configurar `ADMIN_TOKEN` (mínimo 32 caracteres, `openssl rand -hex 32`). El panel pide
cambiar esa clave inicial. La sesión usa una cookie firmada de 8 h, HttpOnly, Secure y SameSite
estricta, con protección CSRF. El panel permite probar el chat, atender la moderación y ajustar la configuración; las palabras clave se gestionan solo con la CLI `asistente-palabras`.

Para conservar las sesiones del panel entre reinicios, configurá `ADMIN_SESSION_SECRET` en el `.env`
con un valor independiente de `ADMIN_TOKEN`, generado con `openssl rand -hex 32`. Si lo dejás
vacío, cada arranque genera su propia clave de firma. Al actualizar a este esquema de firma o rotar
la clave, las personas que usan el panel tienen que volver a entrar.

Al cambiar tu clave, el panel renueva la sesión de ese navegador y cierra las anteriores de
tu cuenta. Al reiniciar la clave de otra cuenta o desactivarla, sus sesiones quedan revocadas,
incluso si se la reactiva con la misma clave.

Activar: `META_COMENTARIOS_ENABLED=true` (requiere Instagram habilitado y suscribir el campo `comments` en Meta; para Facebook, ver la sección siguiente a la moderación).
Con `META_SEND_ENABLED=false` todo es ensayo. Palabras clave por SSH (única vía; el panel ya no las gestiona):

```sh
asistente-palabras agregar genero --palabras "género,genero e infancias" --respuesta ficha_programa --param programa="Maestría en Género"
asistente-palabras agregar post-123 --respuesta ficha_programa --param programa="Maestría en Género" --publicacion 123   # programa por defecto de esa publicación
asistente-palabras listar | probar "Género!" --publicacion 123 | quitar genero
```

**Verificado el 02/11/2026 contra la documentación de Meta** (detalle en
`docs/analisis/2026-11-02-comentarios/verificacion-meta.md`): la respuesta privada admite un mensaje por comentario,
solo texto, dentro de los 7 días (`META_COMENTARIOS_VENTANA_HORAS=144` deja un día de margen).
**Sigue sin verificar** que `from.id` del comentario coincida con el remitente del DM posterior: probarlo con una cuenta de prueba.

## Moderación de comentarios (Telegram)

El sistema **detecta comentarios sospechosos** (insulto, odio, amenaza, spam o estafa) con **dos capas independientes** (reglas propias
y la IA de Gemini) y los manda a un chat de Telegram **con tres botones**: 🙈 Ocultar · 🗑 Eliminar · ✅ Falsa alarma. **Nunca actúa por su cuenta**: decide una persona.

- **Ocultar** usa `POST /{comentario}?hide=true`: no borra, el comentario solo lo ve quien lo escribió. El mensaje queda con un botón
  «👁 Mostrar de nuevo» (`hide=false`).
- **Eliminar** (`DELETE /{comentario}`) es definitivo: el primer toque pide una segunda confirmación.
- **Falsa alarma** no toca Instagram y devuelve el comentario al flujo normal (p. ej. un pedido de información que la IA marcó de más).
- Un comentario oculto no recibe respuesta (Instagram no permite responder a uno oculto).
- Se marca solo lo hostil con confianza alta o media; lo dudoso no se marca. Si Telegram falla, el comentario sigue su curso normal.
  Los pedidos simples («info», «me interesa») y los que solo traen emojis no gastan una llamada a la IA.

**Capas de detección** (se marca si **cualquiera** lo detecta; el aviso dice cuál: «reglas», «IA» o ambas, y si coinciden sube la confianza)
- **Reglas propias** (`domain/reglas_moderacion.py`, sin dependencias ni IA): un puntaje con señales explicables. Insultos por intensidad,
  odio, amenazas, spam (enlaces ajenos, «ganá dinero», bitcoin, muchas menciones) y, solo sumando, mayúsculas, signos repetidos y que el insulto
  apunte a alguien. Entiende `p3lotudo` y `pelotudooo`, busca por palabra completa (`computadora` no dispara nada) y no marca críticas
  («pésimo servicio»), muletillas («puta madre») ni correos. 4 puntos = media, 8 = alta; una amenaza explícita es alta. **Siguen funcionando si
  Gemini cae o no está configurado.** Si las reglas ya son contundentes no se gasta una llamada a la IA.
- **IA (Gemini)**: entiende contexto, ironía y lo que las reglas no ven. Es opcional.
- **Listas editables** (Configuración, bloque de Instagram): «palabras extra a marcar» y «palabras que nunca se marcan», separadas por coma.
  Una palabra permitida también sirve para permitir un dominio (por ejemplo `instagram.com`; el de `flacso.edu.uy` ya está permitido).
- **Cómo afinar**: la pantalla Moderación muestra, por capa, cuántos avisos fueron aciertos (ocultar o eliminar) y cuántos falsas alarmas
  (falsa alarma o volver a mostrar). Si una capa marca de más, se agrega la palabra a «permitidas»; si se escapan hostiles, a «extra».
- En ensayo (`META_SEND_ENABLED=false`) los avisos llegan igual, pero solo con acciones reversibles: **Ocultar**, **Mostrar** y **Falsa alarma**. **Eliminar** no se ofrece (ni en Telegram ni en el panel) y, si se pulsa un botón viejo o se envía desde el panel, se rechaza con «En modo ensayo no se elimina en Instagram.» sin llamar a Instagram. Con envíos reales activos, Eliminar funciona con doble confirmación.
- Lo marcado se ve también en el panel, **Moderación**, con las mismas acciones (por si Telegram falla). Quién decidió queda registrado.

**Puesta en marcha**
1. En Telegram, hablá con `@BotFather` → `/newbot` → guardá el **token**. Agregá el bot al chat o grupo donde se avisará
   (en un chat privado, escribile primero al bot).
2. Obtené el **ID del chat** (p. ej. escribile al bot y mirá `https://api.telegram.org/bot<TOKEN>/getUpdates`; los grupos llevan `-`).
3. En el panel, Configuración → **Telegram**: token, ID del chat, y la **dirección pública** del servicio (`https://ia.flacso.edu.uy`).
   Para operar desde Telegram, ingresá los IDs numéricos de los usuarios autorizados, separados por coma.
   Si la lista queda vacía, llegan los avisos y funciona el botón de prueba. Las decisiones de moderación y de
   vinculación de publicaciones y el comando /publicaciones requieren que el usuario figure en la lista.
   Las decisiones desde el panel siguen disponibles para los usuarios autorizados del panel.
   Aplicá y usá **«Enviar mensaje de prueba»**.
4. En el bloque de **Instagram** activá «Moderar comentarios» (requiere comentarios activos y lo anterior; la clave de Gemini es opcional).

**Qué se puede hacer desde Telegram** (solo usuarios autorizados; a los demás el bot les muestra su ID para pedir el alta en el panel)
- `/pendientes`: cuenta lo que espera una decisión y lo muestra de a uno, con «Siguiente». Al volver a mandar un aviso, el anterior
  queda sin botones.
- `/ver`: lista todas las publicaciones (pendientes, vinculadas y sin vínculo), de a 8. Un número abre la publicación; una ya resuelta se
  muestra como está y solo se reabre con «Vincular» o «Corregir». Pegar un enlace de Instagram abre esa publicación; si no estaba
  guardada, se busca entre las últimas 50 de la cuenta. Las de Facebook aparecen en la lista, pero no se abren por enlace.
- `/publicaciones`: busca publicaciones nuevas. `/estado`: Gemini, Meta, botones de Telegram y pendientes (solo lectura). `/ayuda`.
- **Vincular una publicación**: «Confirmar» acepta lo sugerido. «Elegir» permite marcar uno o varios posgrados, seminarios o eventos.
  También se puede responder al aviso con parte del nombre o la sigla. Nada queda vinculado hasta tocar «Confirmar».
- **Cambiar de idea**: «Corregir» reabre una publicación ya resuelta; hasta confirmarla de nuevo, el asistente no usa su vínculo.
  «Ocultar igual» oculta un comentario marcado como falsa alarma o vuelto a mostrar; no retira una respuesta ya enviada.
  Eliminar no se puede deshacer.

**Seguridad**: las pulsaciones llegan a `POST /telegram/webhook`, que exige el secreto que Telegram devuelve en cada llamada (derivado del
token, no se configura). Las acciones exigen el chat configurado y un usuario autorizado. Las decisiones de Telegram quedan asociadas al ID del operador. Cada comentario se decide una sola vez aunque haya varias pulsaciones.
El token no se registra en logs (el registro de URLs de `httpx` se silencia). El texto del comentario se guarda con correos y teléfonos
enmascarados.

**No verificado con cuentas reales**: cómo clasifican las reglas y Gemini los comentarios de FLACSO (la lista inicial es un punto de partida y se
completa mirando los primeros avisos), ni que Meta acepte ocultar/eliminar en todas las publicaciones (no funciona en transmisiones en vivo).

## Bucles con otros bots y freno de emergencia

El 21/12/2026 el asistente se respondió en bucle con el bot de otra cuenta de Instagram: 576 envíos en 20 minutos. Desde entonces hay tres frenos, siempre activos:

- **Aviso de límite único.** Si una persona supera el límite por minuto, recibe el aviso una sola vez. Los mensajes siguientes de esa ráfaga no se contestan ni llaman a la IA (`ignored`, `rate_limited`).
- **Freno de ráfagas.** Si una conversación manda más de `FRENO_MENSAJES` (15) mensajes en `FRENO_MINUTOS` (3), queda silenciada (`ignored`, `conversation_muted`). Vuelve sola tras `FRENO_REANUDAR_MINUTOS` (60) sin mensajes. Se cuenta en la base, así que un reinicio no lo borra.
- **Detección de bots** (`DETECCION_BOTS_ENABLED`). Silencia una conversación si nos devuelve nuestro texto, o si junta dos señales: contesta en menos de 3 segundos, repite el mismo texto, manda menús numerados, usa frases de respuesta automática o escribe a ritmo constante. Una sola señal débil no alcanza. No se guardan textos, solo huellas cortas en memoria.

Al silenciar una conversación llega **un aviso a Telegram**, sin textos ni datos de la persona, con «▶️ Reanudar» y «🔇 Silenciar siempre». Lo que mandó antes de reanudarla no cuenta para una ráfaga nueva. Una conversación silenciada siempre no vuelve sola.

**Qué hacer ante un bucle:**

1. Mandá `/pausa` al bot de Telegram y confirmá. El asistente deja de contestar mensajes y comentarios en todos los canales, y no usa la IA para responder. La moderación de comentarios sigue avisando por Telegram. Lo que llegue durante la pausa **no** se contesta después. Una confirmación de `/pausa` o `/reanudar` vence a los 15 minutos.
2. Revisá con `/silenciadas`, de a una con «Siguiente», si el freno ya silenció la conversación. Si no, avisá a quien mantiene el sistema.
3. Mandá `/reanudar` y confirmá. La pausa queda en el historial de cambios, como cualquier ajuste del panel.

En el panel, el aviso de estado de cada pantalla muestra si el asistente está respondiendo, en pausa o en modo prueba, y trae «Pausar respuestas» (sin confirmar) y «Reanudar respuestas» (pide confirmar), solo para el rol `admin`. La pantalla `/admin/silenciadas` lista las conversaciones silenciadas (filtro por motivo) y permite reanudarlas o silenciarlas siempre.

`/estado` muestra si hay pausa y cuántas conversaciones están silenciadas. «Envíos reales» (zona de riesgo) es el interruptor de modo prueba, no el freno: con él apagado el asistente sigue procesando y llamando a la IA.

## Comentarios de Facebook (Página y anuncios)

Con `META_COMENTARIOS_ENABLED=true` y la Página de Facebook habilitada (`META_MESSENGER_ENABLED`), los comentarios nuevos en
las publicaciones de la Página, anuncios incluidos, siguen el mismo recorrido que los de Instagram: mensaje privado
(Private Reply, uno por comentario y dentro de los 7 días), respuesta pública solo si el privado salió bien, y moderación con
una persona al mando (Telegram o panel; no oculta ni elimina nada por su cuenta). Se ignoran los comentarios de la propia
Página, las respuestas dentro de un hilo y los eventos que no son un comentario nuevo (`verb` distinto de `add`).

Si la publicación corresponde a **un solo programa** (por vínculo confirmado, por disparador de publicación o por el epígrafe)
y la persona hace una pregunta concreta («¿Podemos participar de otro país?»), el privado responde esa pregunta con el programa
en foco (p. ej. su modalidad) en lugar de la ficha general. Un pedido genérico («info») sigue abriendo la ficha.

**Configuración en Meta (no la hace el código):**

- Permisos del token de la Página: `pages_manage_metadata`, `pages_show_list`, `pages_read_engagement`,
  `pages_manage_engagement` (responder, ocultar y eliminar comentarios) y `pages_messaging` (Private Reply).
- **Si Meta rechaza un pedido por el token o sus permisos** (`http_403:200`, `http_403:10`, `http_401:190`), el asistente avisa por
  Telegram, una vez por red y de nuevo a las 24 h si sigue. Revisar los permisos en el depurador de tokens de Meta, generar otro token
  con una persona que pueda moderar la Página y cargarlo en el panel. `/estado` cuenta las respuestas a comentarios rechazadas en
  los últimos 7 días, y el motivo queda en la revisión del comentario (`privado_rejected:http_403:200`). **Esas respuestas no se reenvían solas.**
- Suscribir la Página al campo `feed`: `POST /{page-id}/subscribed_apps?subscribed_fields=feed` (junto con los campos de
  mensajería que ya tenga). Sin eso el webhook no recibe comentarios.
- **Sin verificar con una Página real:** que los comentarios de anuncios lleguen por `feed` en esta cuenta y que `from.id` coincida
  con quien escribe después por Messenger. Probarlo con una cuenta de ensayo (`META_SEND_ENABLED=false`) antes de enviar.

**Barrido diario de publicaciones** (`META_PUBLICACIONES_ENABLED`): además de las publicaciones de Instagram, con
`META_ADS_ACCESS_TOKEN` (solo `ads_read`) y `META_ADS_ACCOUNT_ID` (`act_…`) lista los anuncios **activos** de esa cuenta
publicitaria (`GET /{act_id}/ads`, campo `creative{effective_object_story_id}`) y pregunta por Telegram a qué programa
corresponde cada publicación. A los anuncios activos no se les aplica el corte de 30 días. El texto y el enlace se piden
después con el token de la Página. Si falla, el barrido de Instagram sigue igual y el panel muestra «Anuncios (código)».
Se eligió `ads_read` en lugar de `/{page-id}/ads_posts`, que exige `ads_management` (permite modificar campañas).

### Permisos del token de la Página

`/estado` consulta a Meta (`debug_token` del propio token) qué permisos tiene el token de la Página y avisa cuáles faltan y para qué sirven: `pages_messaging`, `pages_read_engagement`, `pages_manage_engagement` (responder, ocultar y eliminar comentarios), `pages_manage_metadata` y `pages_show_list`. También avisa si el token vence en menos de 7 días. Instagram no permite esta consulta. Si falta un permiso, generá un token nuevo con todos (mejor de un usuario del sistema, que no vence) y cargalo en el panel.

## Modo prueba

Sin `FLACSO_INQUIRIES_TOKEN`, el proceso de pedir más información **no registra ninguna consulta ni
envía ningún correo**: al confirmar muestra qué programa se consultaría (sin datos personales en
los logs) y aclara que no se envía nada. La consola lo avisa al iniciar. Es el estado seguro por
defecto: una prueba por consola no puede mandar un correo real por accidente.

## Conexión con el plugin de WordPress

La escritura se hace contra el puente del plugin `flacso-uruguay-plugin`
(`modules/consultas/includes/class-flacso-chatbot-inquiry-api.php`), que reutiliza el mismo
servicio que el formulario web de «Más información»: guarda primero y envía el correo después
por la cola transaccional de Mautic.

**Activar el registro real**

1. Desplegar el plugin con la ruta `POST /wp-json/flacso/v1/chatbot/consultas`. El puente se
   extendió para este asistente (canal `consola`, y los campos país, profesión y nivel
   académico): hasta desplegar esa versión, el sitio rechaza el canal `consola`.
2. Generar un secreto de al menos 32 caracteres (`openssl rand -hex 32`) y definirlo en
   `wp-config.php` como `FLACSO_METABOT_INQUIRY_TOKEN`.
3. Poner el mismo valor en `FLACSO_INQUIRIES_TOKEN` del asistente. Si tiene menos de 32
   caracteres, el arranque falla.
4. Probar con una consulta controlada y revisar el registro en el módulo Consultas de WordPress.

**Qué se envía** (`Authorization: Bearer <token>`, JSON):

| Campo | Contenido |
|---|---|
| `eventId` | `metabot-` + SHA-256 de canal, usuario, programa, correo e `id_proceso`. Estable: reintentar el mismo pedido no duplica. |
| `channel` | `instagram`, `messenger` o `consola`. |
| `academic` | `{kind: offer\|seminar, id}` del programa. El servidor lo resuelve y lo valida (publicado y del tipo correcto). |
| `firstName`, `lastName`, `email` | Obligatorios; el correo se valida. |
| `country`, `profession`, `educationLevel` | El nivel debe ser uno de los cuatro del formulario web (`NivelAcademico`). Sin profesión se envía «No responde». |
| `message` | Texto fijo con el nombre del programa. |

**Consentimiento.** Para una **oferta**, el resumen que la persona confirma termina con «Al
confirmar, acepta recibir información de FLACSO Uruguay sobre este programa.» y el asistente envía
`marketingConsentGranted: true`; el plugin genera la evidencia (fecha, origen `asistente-ia-<canal>-<id>`,
versión del texto `2026-11-07`) y la consulta entra a la campaña de la oferta. Si se cambia ese aviso
(`AVISO_CONSENTIMIENTO`), hay que subir `ASSISTANT_CONSENT_TEXT_VERSION` en el plugin. Los
**seminarios** no muestran el aviso, no envían el campo y el plugin lo fija en `false` (no tienen campaña).
Respuestas: `200` con `ok` (y `duplicate` si ya existía), `422` por
datos inválidos, `401` por token incorrecto, `503` si el servicio o la base no están disponibles.
Un timeout (8 s) o un 5xx se informan a la persona como «no se pudo confirmar el registro» sin decir
que no se envió, y marcan `registro_incierto=True`.

## Cuotas y costos de Gemini

El plan gratuito de Google AI tiene topes bajos por modelo y por día (en las pruebas, 20 pedidos
por día en los modelos «flash» y 500 en «flash-lite»; los números cambian y se ven en AI Studio →
Límite de frecuencia). Cada mensaje gasta **un** pedido (cero si es un saludo o cancelación
determinista), pero **en producción hace falta plan pago**.

Qué ayuda a gastar menos:

- Una sola llamada a la IA por mensaje: elegir la respuesta (el texto lo arma el código).
- Los saludos, agradecimientos y despedidas no gastan ninguna.
- `LimitadorFrecuencia` frena ráfagas por conversación y topes globales antes de invocar al modelo.
- `GEMINI_THINKING_LEVEL=minimal` y un modelo «lite».
- `GEMINI_FALLBACK_MODEL` evita caer al mensaje de error cuando el principal se queda sin cuota.

## Pruebas

```bash
pytest -q        # 378 tests, sin red, sin clave de Gemini
```

El agente se prueba con un modelo guionado (`ScriptLLM`, en `tests/helpers.py`) que devuelve qué
respuesta elegir y qué interpretó; los repositorios de WordPress, con datos simulados; y el
registro de consultas, con un transporte HTTP simulado. Las pruebas verifican **textos exactos**.

| Archivo | Cubre |
|---|---|
| `test_agent.py` | El agente: elegir y ejecutar una respuesta, saludos sin IA, elecciones inválidas, fallos del proveedor y del sitio, bloqueo por conversación, utilidades de Gemini. |
| `test_respuestas.py` | Cada respuesta del catálogo: texto y opciones exactos con datos conocidos. |
| `test_informacion.py` | El proceso de pedir más información: datos, confirmación, cancelación, registro, textos finales, carta con UTM, serialización. |
| `test_siglas.py` | Búsqueda y resolución por abreviaciones oficiales (`MEDUTIC` → `24160`), siglas derivadas (`MEIT`), alias verificados, preservación de `Diploma != Diplomado` y aclaración ante ambigüedad. |
| `test_cierre_recursos.py` | Cierre coordinado e idempotente (`Aplicacion.close()`, `cli.main`) en salida normal, interrupción y error, sin filtrar secretos en logs. |
| `test_limites_y_retencion.py` | Límites por conversación y globales con reloj inyectable, margen para pedidos activos, expiración de confirmación (2 h), pedidos pendientes (24 h), sesiones (180 d) y preservación de `registro_incierto` en purga. |
| `test_convocatorias.py` | El caso de uso de fechas y su lectura desde el sitio. |
| `test_opciones.py` | Tocar una opción equivale a escribirla; dibujo de las opciones en consola. |
| `test_presentacion.py` | Estrategias por canal y sus límites. |
| `test_formato.py` | Texto plano y partición de mensajes. |
| `test_resiliencia.py` | Filtro de saludos, modelo de respaldo y lo que se le pide a Gemini. |
| `test_seleccion.py` | Elegir una opción escribiendo su número o posición; enmascarado de datos personales. |
| `test_faq.py` | Preguntas frecuentes: relevancia y umbral. |
| `test_wordpress_contrato.py` | Lectura de las fichas con el formato real de WordPress (correos en lista, banderas). |
| `test_wordpress_api.py` | Caché de WordPress y su antigüedad máxima. |
| `test_registro_wordpress.py` | El registro de la consulta en el puente del plugin. |
| `test_operacion_config.py` | `asistente-config`: lista cerrada, secretos que no se muestran, huella, respaldo exacto, reversión y bloqueo. |
| `test_sql_store.py` | Almacén SQL con SQLite. |

Lo que las pruebas **no** cubren: conversaciones reales con Gemini, el sitio real y PostgreSQL
real. Para eso, probar a mano por consola.

## Aviso de que la IA dejó de responder

El agente captura cualquier falla de Gemini y contesta con un texto de respaldo, así que `/health` y `/ready`
siguen en verde aunque el bot no pueda responder (pasó el 08/11/2026 por un saldo pendiente en la cuenta de Google).
`SaludIA` (`application/salud_ia.py`) registra cada llamada **real** al modelo —los saludos y respuestas sin IA no cuentan— y
clasifica la falla: `facturacion`, `clave`, `modelo`, `cuota`, `no_disponible` o `desconocido`.

| Canal | Qué hace |
|---|---|
| **Telegram** | Con `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` (panel → Telegram) manda un aviso al caer, un recordatorio cada 6 h si sigue caído y otro al recuperarse. Facturación, clave y modelo avisan desde el primer fallo; el resto, tras 3 seguidos. El texto es fijo por tipo: nunca incluye el error crudo. |
| **`/estado-ia`** | Público. 200 si Gemini responde o aún no hubo llamadas; **503 si falla**. No revela el motivo. Apuntar ahí un monitor externo (UptimeRobot, Better Stack) con aviso por correo: es el único canal que funciona aunque el servicio entero esté caído. |
| **Panel** | Cartel rojo en «Estado» y «Configuración» con el motivo y desde cuándo falla. `/ready` suma el campo `ia` sin cambiar su código de respuesta. |

El estado vive en memoria: al reiniciar o aplicar un cambio desde el panel vuelve a «sin datos» hasta la primera llamada.
Solo se vigila el chat; la moderación usa su propio cliente de IA. No hay sonda activa: si nadie escribe, no se detecta la
caída hasta el primer mensaje (una sonda gastaría tokens).

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| El bot contesta siempre «No pudimos completar su consulta» y `/health` está en verde | Gemini rechaza las llamadas. `/estado-ia` responde 503 y el panel muestra el motivo. `403 … outstanding balance` = saldo pendiente en https://aistudio.google.com/billing; `429` = cuota; `API key not valid` = clave. Ver «Aviso de que la IA dejó de responder». |
| «No pude completar la consulta ahora…» | Falló el proveedor. En la consola se ve la causa en una línea. Un `429 RESOURCE_EXHAUSTED` es cuota: esperar, cambiar `GEMINI_MODEL`, configurar `GEMINI_FALLBACK_MODEL` o activar facturación. |
| «[modo prueba…]» al iniciar | Falta `FLACSO_INQUIRIES_TOKEN`. Es lo esperado fuera de producción. |
| Falla el arranque con «Nivel de razonamiento inválido» | `GEMINI_THINKING_LEVEL` debe ser `minimal`, `low`, `medium` o `high`. |
| Falla el arranque con «FLACSO_INQUIRIES_TOKEN debe tener al menos 32 caracteres» | El token es más corto que el que exige el plugin. |
| Al confirmar dice que no se pudo confirmar el registro | El plugin no está desplegado o no tiene el token, o el sitio no respondió. Revisar `wp-config.php` y el log del sitio. El pedido conserva su `id_proceso` (`registro_incierto=True`) para que reintentar no duplique. |
| No aparecen botones | Se está simulando un medio sin botones (`--como texto`) o el canal no tiene presentador registrado. |
| Una búsqueda no encuentra un programa que existe | La búsqueda resuelve por título completo, abreviación oficial (`abreviacion` en WordPress, como `MEDUTIC`), alias verificado, todas las palabras del nombre/tipo o sigla derivada explícita (`MEIT`). No tolera errores de tipeo: probar con otras palabras del título o su sigla oficial. |
| Responde «No pudimos entender su consulta» a algo razonable | El modelo no eligió una respuesta válida o completó mal un parámetro. En la consola se ve la respuesta elegida; si pasa seguido con un tipo de pregunta, ajustar la `description` de esa respuesta o sumar una. |

## Pendientes

En orden sugerido:

1. **Activación de Meta:** la capa de DMs está preparada y probada localmente. Ver
   [configuración y recuperación](meta-mensajes-privados.md). Falta validar cuentas/permisos,
   HTTPS y comportamiento real con cuentas de prueba, aprobar retención de inbox/outbox y
   desplegar. No agrupa mensajes consecutivos ni procesa comentarios públicos.
2. **Aprobar políticas de límites y retención:** definir y aprobar institucionalmente los valores
   propuestos en `config.py` (`RATE_LIMIT_*`, `SESSION_*`, `RETENTION_*`) y decidir si mantener
   activos o desactivar en `deploy/compose.production.yml` (y en el panel `/admin/configuracion`, si
   hubiera overrides) los tres indicadores que hoy ese compose fuerza en `"true"` al desplegar.
3. **Bloqueo distribuido en la base** si se despliega más de un proceso (hoy `KeyedLock` y
   `LimitadorFrecuencia` son en memoria y exigen un solo worker/proceso): usar `SELECT … FOR UPDATE`
   o advisory locks en `SqlSessionStore`.
4. **Exponer `abreviacion` directo en `/wp-json/flacso/v1/chatbot/catalogo`** en el plugin de
   WordPress para evitar la lectura complementaria de `/wp-json/flacso/v1/ofertas` (hoy cacheada
   5 min por `WordPressApi`).
5. **Convención UTM** de la carta: confirmarla con quien lee las métricas.
6. **Interfaz para WordPress** (widget) con el mismo patrón que los demás canales.
7. **Migraciones** con Alembic si crece el esquema (hoy `create_all` crea la tabla `sesiones`).
