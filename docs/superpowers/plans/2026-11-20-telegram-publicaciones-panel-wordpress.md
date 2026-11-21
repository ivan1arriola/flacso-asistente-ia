# Plan (ultra, revisado por agy): moderación, vínculos de publicaciones, panel y WordPress

## 0. Contexto

**Ya hecho:** `eventos` explica cómo inscribirse y suma un botón por evento. Pasan los 904 tests.

**Pedidos**
- **A.** Telegram nunca preguntó por ocultar comentarios.
- **B.** Vincular cada publicación con 0..N posgrados, seminarios y eventos, preguntando por Telegram.
- **C.** El panel se entiende mal.
- **D.** Caché de WordPress y contrato ampliado con el plugin.

**Decisiones tuyas**
- Moderar aunque no se envíen DMs.
- Revisar publicaciones una vez por día, con disparo manual, y preguntar también ante un comentario o DM sobre una publicación sin etiquetar.
- Para el panel, ver las objeciones más abajo.

**Revisión adversaria (agy, solo lectura):** encontró 8 bloqueantes y 7 importantes, y verifiqué los centrales en el código. Cada corrección aparece abajo marcada **[agy n]**.

**Subagentes de Claude:**
- Sonnet implementa cada bloque.
- Haiku hace los tests mecánicos y los documentos.
- Opus revisa el diff de cada bloque.

**Orden:** A → D → B → C → E (reescritura de los tests del núcleo). Cada bloque cierra con `pytest -q` verde, cobertura de ramas global del 90% o más, y sus tests viejos reemplazados (ver T).

## Objeciones (ultra): qué recorto y por qué

| Recorte | Motivo |
|---|---|
| Sin reescritura del panel a Jinja2 | Tus quejas concretas se arreglan sin reescribir 2500 líneas, que arriesga regresiones de CSRF, CSP y roles. Si igual la querés, va en una tanda aparte. |
| Sin «aplicar en caliente» de la configuración **[agy 12]** | `Limits` y `PoliticaRetencion` son inmutables y están inyectadas en 5 objetos, y hay dos clientes LLM. Parchar en vivo deja estados inconsistentes. Se mantiene el reinicio, pero con **drenado ordenado**: se espera a que termine el mensaje en curso, así que nada cae a revisión. |
| Telegram sin selección por botones | Un toque confirma la sugerencia. La selección 0..N se hace en el panel. |
| Sin un «foco de evento» nuevo en la conversación **[agy 2]** | Sería migrar `Foco`, la serialización v2, el selector y las opciones. Alcanza con que la apertura desde la publicación muestre el o los eventos con su enlace de inscripción, y con guardar los títulos en el historial, para que la IA complete `eventos(consulta=<título>)` en la repregunta. |
| Sin store en memoria para publicaciones **[agy 16]** | `DisparadorStore` es solo SQL y los tests usan SQLite. |
| Contrato sin campos que nadie pidió | Quedan solo los que tapan huecos reales. |

## A. Moderación

```mermaid
flowchart TD
  S[(comentario pending)] --> V{¿dentro de la ventana?}
  V -- no --> X[expired]
  V -- sí --> M{¿moderación activa?}
  M -- sí --> CL[reglas → Gemini con tope propio]
  CL -->|Gemini vence| RG[veredicto de reglas]
  CL --> SO{¿sospechoso?}
  RG --> SO
  SO -- sí --> T[Telegram con botones]
  T -->|falla| AF[moderación: aviso_fallido · comentario: moderation/alert_failed]
  AF --> P[panel: Reintentar aviso · Ocultar · Eliminar · Falsa alarma]
  M -- no --> R
  SO -- no --> R[respuesta automática solo si meta_send_enabled]
```

**Cambios**
1. `interfaces/meta/comentarios.py:80`: moderar sin depender de `self.enviar`. La respuesta automática sigue atada a envíos. Ocultar o eliminar solo ocurre con un toque humano.
2. Timeout: el `wait_for` de 30 s de `moderacion.py:200` envuelve también a las reglas, y Gemini puede tardar unos 80 s (25 s × 3 intentos). Las reglas se evalúan primero y Gemini lleva su propio tope; si vence, vale el veredicto de reglas.
3. **[agy 9]** Si Telegram falla:
   - el aviso queda en estado `aviso_fallido`, en vez de borrarse;
   - el comentario se marca `moderation/alert_failed`, para que `recuperar_interrumpidos` no lo mande a `review`;
   - el panel permite reintentar el aviso o decidir directo.
4. **[agy 9]** `problemas_moderacion()` suma `meta_instagram_enabled` y `meta_instagram_access_token`. Sin token, ocultar da 401.
5. **[agy 9]** `MetaRuntime` guarda `webhook_telegram_ok` y su motivo. El panel muestra el estado real:
   - Telegram sin configurar;
   - webhook sin registrar;
   - sin token de Instagram;
   - «no llegan comentarios hace 24 h → revisá la suscripción `comments` en la app de Meta».
6. **[agy 9]** `admin.py:457-470` reutiliza el `ModeracionStore` del runtime en vez de crear un segundo.
7. Fuera de alcance: los comentarios en hilo (`parent_id`) se siguen descartando, como hoy. Si querés moderarlos también, avisame.

**Casos y tests** (`tests/test_moderacion.py`, actualizando los tests de las líneas 404-415):

| Caso | Resultado |
|---|---|
| A-1 | Envíos apagados y comentario hostil: llega el aviso. |
| A-2 | Gemini cuelga: avisa con el veredicto de reglas. |
| A-3 | Telegram falla: queda `aviso_fallido`, el comentario no pasa a `review` al reiniciar, y en el panel se reintenta o se decide. |
| A-4 | Comentario normal: no se avisa. |
| A-5 | Moderación activa sin token de Instagram: problema de configuración visible. |

## B. Vinculación de publicaciones

### B.1 Tabla

Va en el archivo existente `infrastructure/meta/publicaciones.py`, junto a `codigo_de_publicacion`, y se crea con `create_all`. **[agy 3, 18]** Las columnas quedan cerradas desde el inicio, porque no hay Alembic.

| Columna | Nota |
|---|---|
| `publicacion_id` | PK, media id numérico |
| `enlace`, `epigrafe` | epígrafe de 300 caracteres |
| `fecha` | nula si Graph no la da |
| `programas`, `seminarios`, `eventos` | JSON list[int], **solo lo confirmado** |
| `sugerido_programas`, `sugerido_seminarios`, `sugerido_eventos` | JSON. Lo que se mostró en el aviso, que es lo que se confirma. |
| `estado` | `pendiente`, `avisando`, `preguntada`, `etiquetada` o `sin_vinculo` |
| `mensaje_id` | BigInteger nulo, para editar el aviso |
| `creado_en`, `actualizado_en`, `actualizado_por` | |

**Concurrencia [agy 3]:**
- Inserción idempotente: `INSERT … ON CONFLICT DO NOTHING`.
- Para avisar, primero se reclama: `UPDATE … SET estado='avisando' WHERE estado='pendiente'`. Solo quien lo logra envía, igual que `ModeracionStore.transicion`.
- Para confirmar o descartar: `UPDATE … WHERE estado IN ('preguntada','avisando')`.
- Así, 5 comentarios simultáneos generan un solo aviso, y dos toques simultáneos no se pisan.

```mermaid
stateDiagram-v2
  [*] --> pendiente: diaria · /publicaciones · panel · comentario/DM
  pendiente --> avisando: reclamo atómico
  avisando --> preguntada: aviso enviado (guarda mensaje_id)
  avisando --> pendiente: Telegram falló
  preguntada --> etiquetada: Confirmar sugerencia / guardar en el panel
  preguntada --> sin_vinculo: Sin vínculo
  etiquetada --> etiquetada: editar en el panel
  sin_vinculo --> etiquetada: editar en el panel
```

### B.2 Detección

- **Tarea diaria** en `MetaRuntime`, a las 09:00 en `ZoneInfo(settings.timezone)`, cerrada en `close()`. Llama a `MetaClient.listar_publicaciones`.
- **[agy 11]** La regla de antigüedad se aplica siempre, no solo en el primer arranque: las publicaciones de más de 30 días o sin fecha pasan a `sin_vinculo` sin preguntar.
- Tope de 10 avisos por corrida, con 1,5 s entre mensajes (Telegram admite 20 por minuto en un grupo). El resto queda `pendiente` para la próxima corrida.
- **Manual:**
  - Botón «Buscar nuevas ahora» en el panel: POST con CSRF.
  - Comando en Telegram: `/publicaciones` y `/publicaciones@<bot>`.
  - **[agy 4]** El comando exige el chat autorizado y, si está configurada, la lista de `telegram_usuarios_autorizados`. Responde 200 al instante y corre en segundo plano con un lock, para que no se solapen dos corridas.
- **Por interacción:** al llegar un comentario (`meta_container.py:113`) o un DM (`worker._resolver_referencia`) sobre una publicación o reel con media id numérico, se inserta como `pendiente` y se dispara el aviso en segundo plano. Las historias y anuncios sin media id quedan afuera. **[agy 4d]**

### B.3 Aviso en Telegram

```
📌 Publicación nueva
«Abrimos inscripciones a la Maestría en Educación, Sociedad y Política…»
https://instagram.com/p/XXXX
Sugerido: Maestría en Educación, Sociedad y Política · Investigar para comprender… (evento)

[✅ Confirmar sugerencia] [∅ Sin vínculo] [✏️ Editar en el panel]
```

**Sugerencia**
- Posgrados y seminarios: `clasificar_publicacion`.
- **[agy 10]** Eventos: `contiene_titulo(epigrafe, evento.titulo)` y, como respaldo, `puntaje_clave(evento.titulo, epigrafe) ≥ 0.75`, con al menos 2 palabras clave.
- Sin sugerencia, el botón «Confirmar» no se muestra.

**Botones y webhook [agy 4]**
- `callback_data`:
  - formato `p:c:<media_id>` y `p:n:<media_id>`;
  - se valida que ocupe 64 bytes o menos;
  - si se pasa, se usa el `rowid` de la tabla.
- `TelegramClient._teclado` acepta botones de tipo `url`. «Editar en el panel» solo aparece si `public_base_url` empieza con `https://`.
- El webhook de Telegram se desacopla de la moderación:
  - un despachador en `interfaces/meta/telegram.py` reparte por prefijo, `m:` a moderación y `p:` a publicaciones, y los mensajes van a los comandos;
  - el webhook se registra si la moderación **o** las publicaciones están activas;
  - las comprobaciones de chat y usuarios autorizados viven en un solo lugar, el despachador.
- Guardar desde Telegram o desde el panel edita el aviso usando `mensaje_id` y quita los botones: «✅ Vinculada por @usuario: …».

### B.4 Panel `/admin/publicaciones`

- Lista con los filtros pendientes / etiquetadas / sin vínculo, más «Buscar nuevas ahora».
- El editor tiene tres listas de casillas con un buscador del lado del navegador.
- **[agy 1]** Hace falta un `_leer_form_multiple` (`parse_qs` sin colapsar valores), que valida que los ids sean enteros positivos que existan en el catálogo o en los eventos, con un máximo de 50.
- **[agy 13]** Pueden entrar los roles admin y editor.

### B.5 Uso de las etiquetas

Prioridad: disparador con programa explícito → etiquetas → epígrafe → IA.

| Vínculos | Apertura desde un DM o comentario sobre la publicación |
|---|---|
| 1 posgrado o seminario | Foco directo y ficha sin IA, con el mecanismo de hoy. |
| Varios programas | Opciones de `plantilla="ficha_programa"`. |
| Eventos | Texto con el o los eventos y botón de enlace: «Inscribirme» si hay formulario, «Ver evento» si no. **[agy 17]** `corto="Inscribirme"`, con un botón por evento. El resumen del historial guarda los títulos. |
| Mixto | Las dos cosas: opciones de programa más botones de enlace de evento. |
| Ninguno o `sin_vinculo` | Lo de hoy. |

- **[agy 15]** El armado vive en `interfaces/meta/` y los textos en `vistas.py`. En `application/` solo queda lógica neutral, como la sugerencia sobre entidades de dominio, sin mencionar canales (`test_neutralidad_chat.py`).
- El aviso de moderación muestra las etiquetas de la publicación.

### B.6 Casos y tests (`tests/test_publicaciones.py`, con SQLite y Telegram, Graph y reloj falsos)

| Caso | Resultado |
|---|---|
| B-1 | 2 publicaciones nuevas a las 09:00: 2 avisos, que no se repiten. |
| B-2 | Un toque confirma lo que se mostró, aunque WordPress cambie después. |
| B-3 | Ciclo con 3 eventos y 1 posgrado: se edita en el panel con varias casillas y se guardan los 4. |
| B-4 | «Sin vínculo»: nunca más se pregunta. |
| B-5 | 5 comentarios concurrentes sobre una publicación sin etiquetar: un solo aviso. |
| B-6 | Usuario no autorizado (botón o comando): «No autorizado». |
| B-7 | 40 publicaciones históricas: ningún aviso por las viejas, 10 por corrida como máximo. |
| B-8 | Graph o Telegram fallan: la publicación vuelve a `pendiente` y el error se ve en el panel. |
| B-9 | Guardar en el panel edita el aviso de Telegram y quita los botones. |
| B-10 | Moderación apagada y publicaciones activas: el webhook se registra y responde. |

**Configuración:** solo `META_PUBLICACIONES_ENABLED`. La hora, la antigüedad y el tope quedan como constantes con comentario `shortcut:`.

## C. Panel: arreglos puntuales

| Problema | Arreglo |
|---|---|
| `/` devuelve JSON | `/` → 302 a `/admin`, y **se agrega `GET /admin`** → `/admin/estado`, que sin sesión lleva a entrar. **[agy 5]** Se actualiza `test_meta_http_worker.py:127`. |
| Reinicio por cada guardado | Se mantiene, con **drenado ordenado** en `ConsumidorMeta.close()` y `ConsumidorComentarios.close()`: espera hasta 10 s a que termine el paso en curso. Aviso previo en el formulario. **[agy 12]** |
| Opciones peligrosas mezcladas | «Zona de riesgo» con `meta_send_enabled`, `retention_purge_enabled`, `retention_expiration_enabled` y `flacso_inquiries_token`. **[agy 13]** Se oculta al rol editor. CONFIRMAR se valida en el backend, en `ConfiguracionViva.aplicar`, ante cualquier cambio efectivo, incluido «restaurar al .env». `flacso_inquiries_token` pasa a `SecretStr`. Se actualiza `test_admin_configuracion.py`. |
| `public_base_url` en el grupo Telegram | Nueva sección «Servidor», junto a `meta_verify_token`, con la advertencia de que debe coincidir con Meta. |
| La cookie `secure` rompe el login local | **[agy 7]** `secure = entorno == "produccion" or request.url.scheme == "https"`. `delete_cookie` recibe los mismos flags. |
| CSS y JS en strings | **[agy 6]** Pasan a `interfaces/static/admin.{css,js}`, servidos por las **mismas rutas** de `admin.py` (con `exigir_panel_activo`, `Cache-Control` y CSP), leídos con `importlib.resources`. Se declara `package-data` en `pyproject.toml` y se verifica con `docker build`. |
| Retención editable a medias | `meta_review_retention_days` pasa a ser editable. |
| `type("SesionVista", (), s)()` repetido | Una dependencia `sesion_actual`. |

**Documento:** `docs/panel-auditoria.md` con los hallazgos, lo arreglado y la propuesta de reescritura con Jinja2, por si querés hacerla después.

**Casos:**

| Caso | Resultado |
|---|---|
| C-1 | `/` lleva al panel. |
| C-2 | Cambiar una cuota no deja mensajes en revisión. |
| C-3 | Activar envíos o restaurar la purga sin escribir CONFIRMAR: rechazado. |
| C-4 | El login local por HTTP funciona; en producción la cookie siempre es `Secure`. |
| C-5 | Un editor no ve Usuarios ni la Zona de riesgo. |
| C-6 | La imagen Docker sirve `admin.css`. |

## D. WordPress

**Caché (`infrastructure/wordpress/api.py`)**
- **[agy 14]** Una sola `WordPressApi` compartida por `Aplicacion`, `MetaRuntime` y el panel (hoy hay 4).
- **[agy 8]** Reloj de pared UTC para la copia persistida. El `reloj` monotónico sigue para la memoria y los tests.
- Lógica:
  - **Fresca** (5 min o menos): se usa.
  - **Vencida:** se va al sitio.
  - **Sitio falla:** copia de memoria o de la base, si tiene 24 h o menos.
  - **Sin copia:** `FuenteNoDisponible`.
- Después de un fallo, durante 60 s se usa la copia sin volver a esperar al sitio.
- Tabla `wordpress_cache(clave, cuerpo, obtenido_en)`, solo con `DATABASE_URL`.
- **[agy 14]** En la base no se guardan claves con `search`, porque llevan texto libre de la persona. Las filas de más de 24 h se podan al escribir.
- `desde` de eventos pasa a `%Y-%m-%dT00:00`.
- **Paginación:** `get_json_paginado(path, params, max_paginas=10)` lee `X-WP-TotalPages` si viene, y consolida y cachea la lista completa. **[agy 14]** Se usa en `/ofertas`, `/cohortes` y `/ediciones`.

**Contrato (lectura tolerante)**

| Endpoint | Campo | Uso |
|---|---|---|
| `/flacso-charlas/v1/eventos` | `inscripcion: {abierta, url}` | Botón «Inscribirme» directo. Sin el campo, el texto de hoy. |
| | `estado`, `gratuito` | Filtrar cancelados; decir si es gratuito. |
| `/chatbot/catalogo` | `abreviacion` siempre presente (aunque vacía) | **[agy 16]** El bot ya la lee. Se corrige `programas.py:84` para que la presencia de la clave, y no su valor, evite la llamada a `/ofertas`. |
| `/ofertas`, `/cohortes`, `/ediciones` | header `X-WP-TotalPages` | Paginación. |
| `/cohortes` | `link_preinscripcion` | Mismo criterio que ediciones. |

**Robustez:** se reemplazan los accesos sin guardia por `.get` en `eventos.py:31`, `institucional.py:18-20,29-30` y `programas.py:27,42,91-92`. Un ítem malformado se descarta y se registra.

**Entregable:** `docs/contrato-plugin-wordpress.md`.

**Casos y tests** (`tests/test_wordpress_cache.py`):

| Caso | Resultado |
|---|---|
| D-1 | Reinicio con el sitio caído: copia de la base. |
| D-2 | Sitio sano con copia de 6 h en la base: se va al sitio, no se sirve la vieja. |
| D-3 | Sitio caído: un pedido por minuto como máximo, compartido entre el chat, Meta y el panel. |
| D-4 | Una búsqueda con texto no se persiste. |
| D-5 | Copia de más de 24 h: «no disponible». |

## T. Batería de tests nueva (decisión tuya: reemplazar todos los viejos, por etapas, con un umbral global)

### T.0 Reglas
- **Un camino del código, un test.** Cada `if`/`else`, `try`/`except`, salida temprana y estado de una máquina tiene al menos un test que lo recorre, nombrado por el comportamiento:
  - `test_<qué>_<cuando>_<entonces>`;
  - por ejemplo, `test_revisar_cuando_gemini_vence_usa_veredicto_de_reglas`.
- **Medición:**
  - `pytest-cov` en `[project.optional-dependencies].dev`;
  - en `pyproject.toml`: `addopts = "--cov=asistente --cov-branch --cov-report=term-missing:skip-covered --cov-fail-under=90"`;
  - el umbral es global, sobre ramas, y la suite falla por debajo del 90%.
  - Excluidos con `# pragma: no cover`, cada uno con su motivo: los `main()` de consola y `if __name__`.
- **Formato:**
  - pytest con `asyncio_mode=auto`;
  - sin red;
  - SQLite temporal para las tablas;
  - dobles falsos y deterministas (`ScriptLLM`, un Telegram y un Graph falsos que registran las llamadas, un WordPress falso y relojes inyectables);
  - textos exactos donde el bot responde texto fijo (regla de AGENTS.md).
- **Estructura nueva:** `tests/<capa>/<módulo>/test_*.py`, más `tests/conftest.py` con los dobles compartidos. Absorbe `tests/helpers.py` y `fixtures/`.
- **Reemplazo por etapas:** cada bloque borra los archivos viejos de su área **en el mismo commit** en que agrega los nuevos. La suite nunca queda sin cubrir un área.
- Al cerrar cada bloque, Haiku saca de `--cov-report=term-missing` la lista de ramas no cubiertas del área, Sonnet escribe los tests que faltan, y Opus revisa que cada test afirme el comportamiento y no solo la ejecución.

### T.1 Bloque A: reemplaza `test_moderacion.py`, `test_moderacion_panel.py`, `test_reglas_moderacion.py` y `test_comentarios.py` (parte de consumo)

Caminos con test cada uno:

**Consumidor de comentarios**
- fuera de la ventana → `expired`;
- moderación apagada → responder;
- moderación encendida con envíos apagados → avisa y no responde;
- moderación encendida con envíos encendidos → avisa y responde según el disparador;
- comentario propio o en hilo → descartado.

**Clasificador mixto**
- reglas: hostil alta, hostil media, limpia;
- Gemini: hostil, no hostil, timeout → reglas, excepción → reglas;
- texto corto o emoji → no evalúa.

**`revisar`**
- no sospechoso → nada;
- sospechoso → aviso;
- Telegram falla → `aviso_fallido` + `alert_failed`;
- reintento con éxito;
- reintento que vuelve a fallar.

**Decisiones**
- ocultar con éxito y con 401;
- eliminar con doble confirmación, y su cancelación;
- falsa alarma;
- mostrar;
- decisión sobre un aviso ya resuelto (carrera);
- chat no autorizado y usuario no autorizado.

**Configuración**
- `problemas_moderacion`: cada condición faltante (Telegram, chat, URL https, Instagram activo, token) por separado, y todo correcto.

**Estado en el panel**
- sin Telegram;
- webhook caído;
- sin token;
- 0 comentarios en 24 h;
- todo bien.

**Reglas**
- cada patrón de `reglas_moderacion` con su positivo y su falso positivo, y las palabras extra y permitidas.

### T.2 Bloque D: reemplaza `test_wordpress_api.py`, `test_wordpress_contrato.py` y `test_registro_wordpress.py`

**Caché**
- memoria fresca;
- vencida y el sitio responde;
- vencida y el sitio falla → copia de memoria de 24 h o menos;
- sin memoria → copia de la base;
- copia de la base vieja con el sitio sano → se usa el sitio;
- copia de más de 24 h → `FuenteNoDisponible`;
- 404 → `None`;
- enfriamiento de 60 s (dentro y fuera de la ventana);
- clave con `search` no se persiste;
- poda de filas viejas;
- instancia compartida.

**Paginación**
- con `X-WP-TotalPages`;
- sin el header;
- tope de 10 páginas;
- falla en la página 2 → copia consolidada anterior.

**Lectura de cada endpoint**
- campo nuevo presente o ausente (`inscripcion`, `estado`, `gratuito`, `link_preinscripcion`, `abreviacion` vacía o ausente);
- ítem malformado → descartado y registrado;
- `estado_publicacion` faltante.

**Registro de consultas**
- `ok`, `duplicate`, error con código;
- timeout y 5xx → `no_disponible`;
- modo prueba sin token.

**Plantilla de eventos**
- sin eventos con y sin tema;
- con y sin `inscripcion.url`;
- cancelado filtrado;
- gratuito;
- `corto="Inscribirme"` con un solo evento.

### T.3 Bloque B: reemplaza `test_clasificacion_publicaciones.py`, `test_admin_publicaciones.py`, `test_meta_referencias.py` y `test_comentarios.py` (parte de disparadores)

**Store**
- inserción nueva y duplicada;
- reclamo `pendiente → avisando`, ganado y perdido;
- aviso enviado, aviso fallido;
- confirmar desde `preguntada`, desde `avisando` y desde un estado final (no-op);
- sin vínculo;
- edición posterior.

**Detección**
- tarea diaria: nuevas, ya conocidas, de más de 30 días, sin fecha, más de 10 (tope y remanente), Graph falla;
- `/publicaciones` y `/publicaciones@bot`: autorizado, otro chat, usuario no autorizado, corrida ya en curso (lock);
- comentario o DM sobre una publicación desconocida, conocida, una historia y un anuncio sin media id.

**Sugerencia**
- título contenido;
- `puntaje_clave` sobre y bajo el umbral;
- sin sugerencia (sin botón «Confirmar»);
- WordPress caído (sin sugerencia).

**Telegram**
- `callback_data` de 64 bytes o menos, y el fallback a `rowid`;
- botón de enlace con https y sin https;
- despachador: prefijo `m:`, prefijo `p:`, mensaje, prefijo desconocido;
- webhook con moderación apagada y publicaciones activas.

**Panel**
- lista por filtro;
- editor: 0, 1 y N casillas por tipo;
- id inválido, id inexistente, más de 50;
- CSRF faltante;
- rol editor y rol admin;
- guardar edita el aviso, y sin `mensaje_id` no lo edita.

**Consumo de las etiquetas**
- un programa → ficha;
- varios → opciones;
- eventos → botones de enlace;
- mixto;
- `sin_vinculo` → lo de hoy;
- un disparador explícito gana sobre las etiquetas.

### T.4 Bloque C: reemplaza `test_admin_login.py`, `test_admin_configuracion.py`, `test_admin_palabras.py`, `test_admin_chat.py`, `test_meta_http_worker.py` (parte HTTP) y `test_deploy.py`

**HTTP**
- `/` → `/admin`;
- `/admin` con sesión y sin sesión;
- panel inactivo → 404;
- `/health`;
- `/ready` (ok, sin integración, base caída, consumidor caído);
- cabeceras CSP y `no-store`.

**Estáticos**
- CSS y JS desde `importlib.resources`, con `Cache-Control`, y 404 con el panel inactivo.

**Login**
- correcto, incorrecto, usuario inexistente;
- throttling por IP y por usuario;
- arranque con `ADMIN_TOKEN` y cambio de clave obligatorio;
- cookie `secure` en producción por HTTP, en desarrollo por HTTP y por HTTPS;
- salir, con los mismos flags.

**Configuración**
- cambio normal con drenado;
- error al construir → reversión;
- falla la prueba de Gemini;
- Zona de riesgo: con y sin CONFIRMAR, «restaurar al .env» con y sin CONFIRMAR;
- el editor no la ve y su POST se rechaza;
- `SecretStr` nunca aparece en el HTML.

**Drenado**
- el consumidor termina su paso dentro de 10 s;
- pasa los 10 s → cancela y el mensaje va a `review`.

**Palabras clave y usuarios**
- crear, editar, alternar, quitar;
- CSRF;
- roles.

**Chat de prueba**
- sin clave de Gemini;
- con clave, en modo prueba.

**Docker**
- `package-data` incluye los estáticos (test que inspecciona la distribución construida).

### T.5 Bloque E (nuevo, al final): reescritura de los tests del núcleo con el mismo criterio

Reemplaza:
- `test_agent.py`, `test_respuestas.py`, `test_informacion.py`;
- `test_seleccion.py`, `test_opciones.py`, `test_siglas.py`;
- `test_modalidad_busqueda.py`, `test_convocatorias.py`, `test_faq.py`;
- `test_formato.py`, `test_presentacion.py`, `test_menu_instagram.py`;
- `test_limites_y_retencion.py`, `test_config_politicas.py`, `test_sql_store.py`;
- `test_resiliencia.py`, `test_salud_ia.py`, `test_cierre_recursos.py`;
- `test_operacion_config.py`, `test_meta_cola.py`, `test_meta_extremos.py`;
- `test_meta_transporte.py`, `test_postgres_comentarios.py`.

`test_neutralidad_chat.py` se conserva tal cual: es una regla de arquitectura, no un camino.

Cómo se hace:
- Por módulo de `application/` y `domain/`, primero se listan los caminos con el informe de cobertura y después se escribe un test por camino.
- Se conservan los textos exactos que hoy verifican los tests viejos: se migran, no se inventan de nuevo.
- Se borra cada archivo viejo solo cuando el módulo nuevo alcanza el 100% de ramas del área y la suite completa sigue en 90% o más.

Paralelismo: 2 o 3 subagentes Sonnet por grupos de módulos, con Haiku para el armado mecánico.

## F. Revisión adversarial de Codex (posterior a la implementación)

Codex revisó la rama contra `main` y pidió frenar el despliegue hasta corregir estos cuatro puntos. Cada uno lleva su test y entra antes de fusionar. Orden: F.1 → F.2 → F.4 → F.3.

### F.1 Moderación en modo ensayo con acciones reales (alta) — **decisión pendiente**

**Problema.** Al desatar la moderación de `meta_send_enabled` (A.1), un aviso llega con botones aunque `META_SEND_ENABLED=false`. Las decisiones de Telegram y del panel llaman al cliente real de Instagram: «Eliminar» en un ensayo borra un comentario real de forma irreversible. `docs/operacion.md` dice que en ensayo no se ofrecen esas decisiones.

**Choque con lo decidido.** Elegiste «moderar aunque no se envíen DMs». La propuesta mantiene esa decisión (los avisos siguen llegando) y limita lo que se puede tocar en Instagram:

| Opción | En ensayo |
|---|---|
| **a. Avisos informativos (propuesta de Codex)** | El aviso llega sin botones de acción; no se modifica nada en Instagram. |
| b. Solo acciones reversibles | Se ofrecen «Ocultar», «Mostrar» y «Falsa alarma»; «Eliminar» desaparece. |
| c. Permiso propio | Nueva variable `META_MODERACION_ACCIONES_ENABLED`, independiente de los DMs, en la Zona de riesgo. |

**Cambio (cualquiera de las tres).** El permiso de escritura se valida en el ejecutor compartido (`DecisionesModeracion.aplicar`), no solo al armar el aviso: así cubre Telegram, el panel y los avisos ya emitidos antes de cambiar la configuración. Una pulsación sobre una acción no permitida responde «En modo ensayo no se modifica Instagram.» y no cambia el estado.

**Tests.** Ensayo + pulsar «Eliminar» en Telegram → sin llamada a Graph; ídem desde el panel; aviso emitido con envíos activos y pulsado después de pasar a ensayo → rechazado; con envíos activos → la acción se ejecuta.

### F.2 Cambio de cuenta durante el recambio de configuración (alta)

**Problema.** Durante el drenado (C, [agy 12]) el webhook sigue guardando eventos de la cuenta anterior. Si el cambio trae otro ID de cuenta, el consumidor nuevo lee la misma bandeja sin filtrar por `account_id` y responde con las credenciales de la cuenta nueva: Meta lo rechaza y el mensaje, que ya recibió 200, termina en revisión.

**Cambio.**
- `MetaEventStore` filtra pendientes y preparados por `(channel, account_id)` de las cuentas configuradas en el runtime (`infrastructure/meta/store.py`, `ConsumidorMeta.paso`).
- Los eventos de una cuenta que ya no está configurada quedan en `review` con el motivo «cuenta ya no configurada», visibles en Estado, sin intentar enviarlos.
- Mismo criterio para `ComentarioStore` (comentarios de otra cuenta de Instagram).

**Tests.** Evento de la cuenta A pendiente + runtime con cuenta B → no se envía y queda en revisión con su motivo; evento de B → se procesa; recambio A→A (mismo ID, otro token) → se procesa normalmente.

### F.3 Botón viejo de Telegram confirma otra sugerencia (media)

**Problema.** Los botones identifican la publicación, no el intento de aviso. Si Telegram entrega el mensaje pero se pierde la respuesta HTTP, la publicación vuelve a `pendiente`; el siguiente intento recalcula y pisa `sugerido_*`. Pulsar «Confirmar» en el primer mensaje guarda vínculos que la persona no vio.

**Cambio.**
- Columna `intento` (entero) en `meta_publicaciones`, incrementada al reclamar (`pendiente → avisando`). Sin Alembic: se agrega con `ALTER TABLE … ADD COLUMN` idempotente al inicializar, documentado con un comentario `shortcut:`.
- `callback_data`: `p:c:<media_id>:<intento>` y `p:n:<media_id>:<intento>` (sigue por debajo de 64 bytes).
- `confirmar`/`descartar` exigen `intento` en el mismo `UPDATE … WHERE` que cambia el estado; si no coincide: «Ese aviso fue reemplazado por uno más nuevo.».
- Un mensaje de un intento reemplazado se cierra sin botones cuando se detecta.

**Tests.** Dos avisos de la misma publicación con sugerencias distintas → pulsar el primero se rechaza y no guarda; pulsar el segundo guarda lo que mostró; `callback_data` del caso más largo ≤ 64 bytes; fila creada antes de la columna nueva → se migra y funciona.

### F.4 Paginación parcial tomada como lista completa (media)

**Problema.** En `get_json_paginado`, desde la segunda página cualquier 400 o 404 (salvo `rest_no_route`) se toma como fin de la lista, aunque la primera página anunciara más páginas con `X-WP-TotalPages`. La lista parcial se cachea en memoria y en SQL como válida: puede faltar una cohorte o edición abierta y se pierde la copia completa.

**Cambio.**
- Con `X-WP-TotalPages`: cualquier fallo en una página ≤ total → `FuenteNoDisponible` (se conserva la última copia completa).
- Sin el header: el fin solo se reconoce por la respuesta del contrato de WordPress (400 con `code == "rest_post_invalid_page_number"`) o por una página corta / sin ítems nuevos; cualquier otro 400/404 → `FuenteNoDisponible`.
- Actualizar `docs/contrato-plugin-wordpress.md` con ese criterio.

**Tests.** Total 3 y la página 2 da 404 → se sirve la copia completa anterior; sin header y 400 `rest_post_invalid_page_number` → fin normal; sin header y 400 con otro código → no disponible y copia anterior.

### Verificación de F
- `pytest -q --cov-fail-under=97` verde.
- Opus revisa el diff de F; otra pasada de Codex adversarial sobre la rama.

## G. Contexto de la conversación: toda la conversación de Instagram, acotada por tiempo y cantidad

**Pedido.** Que el bot tenga en cuenta los mensajes anteriores de la conversación, incluso los de antes del bot y los que escribió una persona del equipo desde Instagram, sin que ese contexto sea infinito. Decisiones: **toda la conversación de Instagram**; límite **por tiempo y cantidad**.

**Hoy.**
- La sesión guarda hasta 30 mensajes (`trim_history`, `HISTORY_MAX_MESSAGES`), recortados solo por cantidad.
- El selector manda al modelo los últimos 6 turnos de texto (`selector._solo_texto`), sin importar si son de hace 5 minutos o de hace 3 meses (la sesión vive 180 días).
- No entra nada que el bot no procesó: los ecos de lo que escribe la cuenta se descartan (`infrastructure/meta/eventos.py:151`) y no se lee la conversación previa.

```mermaid
flowchart LR
  G[Graph: conversación previa] -->|una vez, si no hay historial reciente| H[(historial de la sesión)]
  E[Eco de un mensaje del equipo] -->|webhook message_echoes| H
  P[Mensaje de la persona] --> H
  B[Respuesta del bot] --> H
  H -->|últimas 72 h y como máximo 12 turnos| S[Selector → Gemini]
```

### G.1 Límite por tiempo y cantidad (núcleo, sin canales)
- `Message` suma `momento: datetime | None` (UTC). Serialización tolerante: un mensaje guardado sin `momento` cuenta como viejo.
- Nuevas variables: `HISTORY_WINDOW_HOURS=72` y `HISTORY_MAX_TURNS=12` (en el panel, grupo Límites; en caliente no, como el resto).
- El selector toma los turnos de texto dentro de la ventana y, de esos, los últimos `HISTORY_MAX_TURNS`. El programa en foco se conserva aunque los turnos hayan vencido, para que la persona que vuelve no tenga que repetirlo.
- `trim_history` sigue acotando lo guardado (30) y además descarta lo que pasó la ventana.
- Los datos personales se siguen enmascarando antes de guardar (`enmascarar_datos_personales`).

### G.2 Mensajes del equipo (ecos)
- Suscribir `message_echoes` en la app de Meta (documentar en `docs/meta-mensajes-privados.md`).
- `normalizar_eventos` deja de descartar los ecos: un eco **sin el `app_id` de nuestra app** (lo escribió una persona desde Instagram) se guarda en el historial de esa conversación como turno de la cuenta, marcado «(equipo)», enmascarado y recortado a 300 caracteres. Los ecos de lo que mandó el propio bot se siguen ignorando.
- Un eco nunca dispara una respuesta del bot.
- Fuera de alcance (decisión aparte): que el bot se calle si el equipo respondió hace poco.

### G.3 Conversación previa desde Graph
- Puerto neutral en `application/ports.py`: `ContextoPrevio.mensajes(conversation_id, desde) -> list[Message]`. El núcleo no sabe que viene de Instagram.
- Implementación en `infrastructure/meta/historial.py` con `MetaClient`: busca la conversación del usuario y sus mensajes más recientes (Graph solo entrega el detalle de los ~20 últimos), filtra los de la ventana, enmascara y recorta los textos largos de la cuenta.
- Se llama **una sola vez por sesión**: cuando llega un mensaje y la sesión no tiene historial dentro de la ventana (persona nueva para el bot o que vuelve después). Tope de 2,5 s y caché; si falla, se sigue sin contexto previo y se registra solo el tipo de error.
- **Verificar contra la documentación actual de Meta** los endpoints, campos y permisos (`instagram_manage_messages` / `instagram_business_manage_messages`) antes de implementar.

### G.4 Casos y tests
| Caso | Resultado |
|---|---|
| G-1 | Turnos de hace 4 días → no van al modelo; el programa en foco sí. |
| G-2 | 20 turnos recientes → el modelo recibe los últimos 12. |
| G-3 | Mensaje guardado antes del cambio (sin `momento`) → se trata como vencido, sin error. |
| G-4 | Eco escrito por el equipo → queda en el historial como «(equipo)» y no genera respuesta. |
| G-5 | Eco de un mensaje del propio bot → se ignora. |
| G-6 | Primera vez que escribe una persona con conversación previa en Instagram → el historial arranca con los mensajes de las últimas 72 h, enmascarados. |
| G-7 | Graph tarda o falla → responde igual, sin contexto previo, y no reintenta en cada mensaje. |
| G-8 | Sesión con historial reciente → no se consulta Graph. |
| G-9 | Ningún correo ni teléfono del contexto previo llega a logs ni al historial sin enmascarar. |

**Pendiente del lado de Meta:** suscribir `message_echoes` y confirmar el permiso de lectura de conversaciones.

## Verificación
1. `pytest -q` verde por bloque, con la cobertura de ramas global en 90% o más (falla si baja) y el informe de ramas faltantes del área en 0.
2. `docker build` y prueba de que la imagen sirve `/admin/static/admin.css`.
3. `uvicorn` local:
   - login por HTTP;
   - «Enviar prueba» a Telegram;
   - «Buscar nuevas ahora» contra Graph real;
   - confirmar desde Telegram;
   - editar 0..N en el panel y ver cómo se edita el aviso.
4. `asistente-consola`: «¿cómo me inscribo a la charla?».
5. Opus revisa el diff completo, y otra pasada de agy en solo lectura.

**Pendiente de tu lado:**
- Suscribir `comments` en la app de Meta.
- Desplegar el plugin según `docs/contrato-plugin-wordpress.md`.
- Confirmar el chat de Telegram.
