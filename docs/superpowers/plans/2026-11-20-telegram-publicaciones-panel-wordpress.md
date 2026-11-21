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

### F.1 Moderación en modo ensayo con acciones reales (alta) — **decidido: opción b, solo acciones reversibles**

**Problema.** Al desatar la moderación de `meta_send_enabled` (A.1), un aviso llega con botones aunque `META_SEND_ENABLED=false`. Las decisiones de Telegram y del panel llaman al cliente real de Instagram: «Eliminar» en un ensayo borra un comentario real de forma irreversible. `docs/operacion.md` dice que en ensayo no se ofrecen esas decisiones.

**Choque con lo decidido.** Elegiste «moderar aunque no se envíen DMs». La propuesta mantiene esa decisión (los avisos siguen llegando) y limita lo que se puede tocar en Instagram:

| Opción | En ensayo |
|---|---|
| **a. Avisos informativos (propuesta de Codex)** | El aviso llega sin botones de acción; no se modifica nada en Instagram. |
| **b. Solo acciones reversibles (ELEGIDA)** | Se ofrecen «Ocultar», «Mostrar» y «Falsa alarma»; «Eliminar» desaparece. |
| c. Permiso propio | Nueva variable `META_MODERACION_ACCIONES_ENABLED`, independiente de los DMs, en la Zona de riesgo. |

**Decisión tomada: opción b.** En ensayo los avisos llevan «Ocultar» y «Falsa alarma» (y «Mostrar» donde corresponde), sin «Eliminar»; el panel también lo oculta. **Cambio.** El permiso de escritura se valida en el ejecutor compartido (`DecisionesModeracion.aplicar`), no solo al armar el aviso: así cubre Telegram, el panel y los avisos ya emitidos antes de cambiar la configuración. Una pulsación sobre una acción no permitida responde «En modo ensayo no se elimina en Instagram.» y no cambia el estado ni llama a Graph (`permite_eliminar` en `DecisionesModeracion`, que sigue a `META_SEND_ENABLED`).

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

## H. Errores conocidos sin arreglo

Lo que se sabe roto y **no** está implementado ni planeado en A–G. Fuentes: contraste de 105 conversaciones reales de Instagram (T001–T105, 2026-11-01 a 11-18) contra la rama, y pendientes de las revisiones. No repite lo que ya cubren F.1–F.4 (moderación en ensayo, cambio de cuenta, botón viejo, paginación) ni G (contexto y ecos). «Reproducido» = verificado en el código de esta rama; los hilos se citan solo por id. Ningún arreglo del 11-20 está validado con tráfico real (H.31).

### H.1 Conversación y pedido de información
| Id | Sev. | Evidencia | Reproducido | Arreglo mínimo | Test |
|---|---|---|---|---|---|
| H.1 | media | T072, T012. `proceso_informacion.py:304` agrega «Puede enviarlos todos juntos…» al pedir solo el nivel; la profesión nunca se nombra y «Docente» se rechaza | Sí (**Hecho; 4af6def**) | Si `faltantes == ["nivel_academico"]`, omitir la frase y decir «Si quiere, indíquenos también su profesión» | `test_proceso_informacion.py`: texto exacto sin la frase; «Docente» en esa etapa se guarda como profesión |
| H.2 | media | T036, T079, T005, T006, T075. `proceso_informacion.py:176` y `:239` devuelven `TEXTO_ELEGIR_PROGRAMA` sin opciones, en bucle | Sí (**Hecho; 4af6def**) | Acompañar con opciones («Ver posgrados», «Qué abre pronto», «Cancelar»); en la 2.ª vuelta, mostrar los tipos | `test_proceso_ramas.py`: dos respuestas sin programa seguidas → la segunda trae opciones y una cancela |
| H.3 | media | T070, T049. Al registrar se pierde el contacto: un segundo programa vuelve a pedir los 6 datos; «los tres» no se entiende | Sí | Conservar `DatosContacto` del pedido cerrado durante `ttl_pedido_pendiente` y ofrecer «Usar los mismos datos» (se siguen redactando del historial) | `test_proceso_informacion.py`: registrar A, pedir B → resumen directo con `id_proceso` nuevo |
| H.4 | alta | T017, T041, T055, T090, T092, T100 (menú numerado vencido). Con la expiración activa en producción las opciones vencen a la hora; el comentario invita a responder horas después; hoy contesta «Elija una opción del menú» | Sí (**Hecho: sin opciones guardadas, con conversación previa y sin pedido, la referencia se resuelve contra `MENU_INICIAL` sin IA; 2394965**) | Sin opciones guardadas y con el saludo del comentario en el historial, resolver 1–4 contra `MENU_INICIAL` (estático); alternativa `SESSION_OPTIONS_TTL_SECONDS=86400` | `test_menu_instagram.py`: caso `vencido=True`, «1» → lista de tipos sin IA |
| H.5 | media | T004, T013, T029, T035, T075, T077. Cada evento es un turno: «gracias» cierra con una pregunta pendiente; «Sí, enviar» sale duplicado (ya anotado en AGENTS.md, pendiente 1) | Sí | En el worker, juntar eventos `pending` de la misma conversación con ≤3 s de diferencia y descartar uno idéntico al anterior en 5 s | `test_meta_cola.py`: «pregunta» + «gracias» en el mismo segundo → un turno; «Sí, enviar» ×2 → una respuesta |
| H.6 | media | T057. Mensaje prearmado de un formulario o anuncio («Todavía no sé») va a la IA como búsqueda | Sí | Heurística en `heuristicas.py` que extrae la respuesta del patrón | `test_agent.py`: texto prearmado → lista de tipos con `llm.cantidad == 0` |
| H.7 | baja | T026, T038. «Hola información» se toma como solo saludo; errores de tipeo caen en fuera de alcance | Depende de la IA | Saludo + «info/consulta» sin más → menú o `pedir_informacion` sin programa, sin IA | `test_agent.py`: `llm.cantidad == 0` |
| H.8 | baja | T095, T056. «Master» y «carrera» sin resultados (`PALABRAS_DE_CATALOGO`, `busqueda.palabras_aproximadas`) | Sí | «carrera(s)» al catálogo; «master/magister» → «maestria» | `test_busqueda_y_consultas_caminos.py` |
| H.9 | baja | T035, T067. Menú del comentario enviado dos veces: `ComentarioStore.ya_atendido` filtra por persona y publicación | Sí | Ignorar si la persona recibió un privado en los últimos 30 min, de cualquier publicación | `test_consumidor_comentarios.py`: dos publicaciones con 1 min de diferencia → un privado |
| H.10 | baja | T035, T074, T079. Teléfono o correo suelto en la confirmación → «¿Qué dato desea corregir?» | Sí | Volver al resumen aclarando que el teléfono no es necesario | `test_proceso_ramas.py` |
| H.11 | baja | T066. Convenio buscado literal (`PlantillaConvenios`, `puntaje == 1.0`) deriva al correo | Sí | Usar `palabras_clave` y sugerir los más cercanos | `test_plantillas_ramas.py` |
| H.12 | baja | T076, T088, T090. El precio se pasa al correo sin explicar por qué no se informa en el chat | Sí | Frase fija en `vistas.py` | test de texto exacto |

### H.2 Mensajes sin texto, adjuntos y anuncios
| Id | Sev. | Evidencia | Reproducido | Arreglo mínimo | Test |
|---|---|---|---|---|---|
| H.13 | alta | ~17 hilos (T085 ×7 en 9 días, T039 ×3, T046, T018, T028, T037, T064…). Imagen, archivo o audio sin texto → silencio total: `eventos.py::_procesar_item` descarta. Contradice CU-02 de `docs/analisis/2026-10-31-instagram` y lo que dice AGENTS.md («adjunto sin texto abre la ficha») | Sí (**Hecho: adjunto sin texto → aviso fijo + menú una vez por historial (sin IA); sin el aviso al equipo de H.15; 90f4a62**) | Normalizar el adjunto sin texto a evento de texto vacío y responder **una vez por sesión** con texto fijo en `vistas.py` + `MENU_INICIAL`; desde la 2.ª vez, aviso al equipo (H.15) | `test_eventos_caminos.py`: imagen sin texto → evento; `test_meta_cola.py`: dos imágenes → una respuesta |
| H.14 | alta | T022, T023, T027, T045, T040, T070. Anuncio con solo `referral`: `docs/meta-mensajes-privados.md` («sin generar un turno») → nadie responde | Sí (**Hecho: el anuncio sin mensaje pasa a turno a los 10 s (ficha por disparador o aclaración + menú); 90f4a62**) | Si el referral no se reclama en 10 s: ficha si hay vínculo (bloque B) o saludo con `MENU_INICIAL` | `test_referencias_en_mensajes_directos.py`: referral solo, ventana vencida → un turno |

### H.3 Derivación a una persona
| Id | Sev. | Evidencia | Reproducido | Arreglo mínimo | Test |
|---|---|---|---|---|---|
| H.15 | alta | T004, T014, T015, T034, T048, T059, T061, T066, T077. Requisitos, certificados, «no me llegó el correo», horarios → «No encontramos…» o correo, sin persona (CU-11/CU-12 «sin transferencia humana»; no figura en Pendientes de AGENTS.md). Abandono en T059, T061, T077 | Sí | Puerto `AvisoEquipo` sobre el notificador de Telegram existente; ante «sin respuesta», insistencia o pedido explícito, avisar con id de conversación (sin datos personales) y decir que el equipo responde por este medio | `test_catalogo_respuestas.py`: FAQ sin coincidencia → un aviso en el doble, sin texto personal |

### H.4 Resiliencia, proveedor y WordPress
| Id | Sev. | Evidencia | Reproducido | Arreglo mínimo | Test |
|---|---|---|---|---|---|
| H.16 | alta | T025, T040, T051, T052, T058: 8 `FALLBACK_REPLY` entre 11-08 y 11-10 (~55 h, facturación vencida, `98657ef`). `agent.py:27` no ofrece menú ni correo real | Sí (**Hecho: `texto_fallo_proveedor` con correo de Inscripciones y `MENU_INICIAL`; 90f4a62**) | `FALLBACK_REPLY` con `MENU_INICIAL` y el correo de Inscripciones (el menú ya funciona sin IA) | `test_agent_caminos.py`: LLM lanza → `opciones == MENU_INICIAL` y el texto trae el correo; luego «1» sin IA |
| H.17 | alta | Misma caída. `llm_respaldo.py` solo conmuta ante `ProveedorNoDisponible` (429/5xx/timeout, `gemini/client.py:134-137`); facturación llega como 402/403 y el respaldo usa la misma clave | Sí | Tratar 402/403 como no disponible y permitir clave o cuenta propia para `GEMINI_FALLBACK_MODEL`; aviso a Telegram cuando el principal falla N veces | `test_llm_respaldo.py`: 403 → conmuta; el aviso sale una sola vez |
| H.18 | media | T041, T067: «No pudimos consultar el sitio». La copia de `360adc5` está solo en esta rama y no se validó contra el sitio real | Corregido en la rama | Mergear y validar con el sitio caído en el ensayo de despliegue | `caso_a…con_cache` (existe); falta la prueba manual |

### H.5 Configuración y documentación
| Id | Sev. | Evidencia | Reproducido | Arreglo mínimo | Test |
|---|---|---|---|---|---|
| H.19 | alta | AGENTS.md dice límites y expiración «desactivados por defecto, pendientes de aprobación»; `deploy/compose.production.yml:34-35` activa `RATE_LIMIT_ENABLED` y `RETENTION_EXPIRATION_ENABLED` desde el 11-02. Rigen valores no aprobados (origen de H.4) | Sí (**Hecho: se documenta la verdad (código apagado, producción encendido con valores por defecto, aprobación sin registro); no se cambió el comportamiento; 2394965**) | Decidir: aprobar y documentar los TTL vigentes, o desactivarlos; corregir AGENTS.md y `docs/operacion.md` | `tests/config`: compose de producción y documento coinciden |
| H.20 | media | AGENTS.md: «adjunto sin texto abre la ficha» y «Verificado con Gemini real: elige bien» frente a H.13, H.6, H.7 | Sí | Reescribir esas frases con lo cierto tras H.13 | revisión de docs |
| H.21 | media | 8 hilos (T027, T039, T044, T045, T063, T085, T098, T103; solo 11-01 y 11-02) con voseo y textos que no existen en ningún commit del repo (`git log -S` vacío) | n/a | Confirmar que ninguna otra automatización responde desde la cuenta; no es código | checklist operativo |
| H.22 | baja | `config.py::get_settings()` sin test | Sí | Test con entorno controlado (caché y variables) | `tests/config/test_settings.py` |

### H.6 Telegram, publicaciones y moderación
| Id | Sev. | Evidencia | Reproducido | Arreglo mínimo | Test |
|---|---|---|---|---|---|
| H.23 | media | `interfaces/meta/telegram.py:13` `_COMANDO = /publicaciones(?:@\w+)?`: `/publicaciones@otro_bot` también dispara este bot con la privacidad de grupo apagada | Sí | Comparar el sufijo con el usuario del bot (`getMe`, una vez) | `test_telegram.py`: `@otro_bot` ignorado, `@mi_bot` y sin sufijo aceptados |
| H.24 | media | `interfaces/meta/moderacion.py::_armar_aviso` no muestra programas ni eventos vinculados a la publicación (B.5 lo pedía) | Sí | Leer los vínculos de `meta_publicaciones` y listarlos en el aviso | `test_moderacion.py`: aviso con vínculos → aparecen sus títulos |
| H.25 | baja | `telegram.py:83` revisa `ocupado` antes de tomar el candado: `/publicaciones` y «Buscar nuevas ahora» pueden correr dos barridos seguidos | Sí | Tomar el candado y ahí decidir (no bloqueante) | `test_publicaciones.py`: dos disparos concurrentes → un barrido |
| H.26 | baja | `interfaces/meta/publicaciones.py:189` `sugerir` lista 50 eventos próximos; panel y vínculos usan 100 | Sí | Usar la misma constante | `test_publicaciones.py`: evento 51.º se sugiere |
| H.27 | media | `infrastructure/meta/comentarios.py:65` descarta los comentarios con `parent_id`: las respuestas en hilos nunca se moderan (decisión pendiente) | Sí | Decidir; si se moderan, quitar el filtro y evitar bucles con respuestas propias | `test_comentarios.py` |

### H.7 Tests y operación
| Id | Sev. | Evidencia | Reproducido | Arreglo mínimo | Test |
|---|---|---|---|---|---|
| H.28 | baja | Tests movidos sin reescribir: `tests/application/agent/test_agent.py` mezcla KeyedLock, Gemini y `trim_history`; `test_menu_instagram.py` tiene tests del consumidor de comentarios; muchos no siguen `test_<qué>_<cuando>_<entonces>` | Sí | Moverlos a su módulo y renombrar al cerrar T.5 | cobertura y recuento sin cambios |
| H.29 | alta | Nada se probó contra Telegram, Graph/Instagram ni WordPress reales | n/a | Prueba manual de «Verificación» con cuentas de prueba y registro del resultado | checklist de Verificación |
| H.30 | media | No hay registro de qué commit corría en producción antes del 11-17 | n/a | Tag o línea en `docs/operacion.md` por despliegue | n/a |
| H.31 | alta | Ningún fallo se observó después de su arreglo (todos son del 11-20) | n/a | Tras desplegar, repetir este contraste sobre las conversaciones del 11-21 en adelante | informe de contraste |

**Totales:** alta 9 (H.4, H.13–H.17, H.19, H.29, H.31) · media 12 (H.1–H.3, H.5, H.6, H.18, H.20, H.21, H.23, H.24, H.27, H.30) · baja 10 (H.7–H.12, H.22, H.25, H.26, H.28).

### Orden de trabajo (reconciliado con F y G)
1. **F.1 → F.2 → F.4 → F.3** (bloquean el despliegue, ya definidos).
2. **H.13 + H.14** (silencio ante imágenes y anuncios, ~20 hilos): bajo esfuerzo.
3. **H.16 + H.4 + H.19** (texto de respaldo con menú, menú vencido, TTL de producción): un cambio chico que explica varios abandonos.
4. **H.15** (derivación a una persona), apoyándose en el Telegram de A y B.
5. **H.17** (respaldo ante caída de cuenta) y **H.1 + H.2** (pedido de información).
6. **G** (contexto), después de lo anterior: depende de ecos y de permisos de Meta aún sin confirmar.
7. Despliegue, **H.29** y **H.31** (validar con tráfico real); luego H.5, H.3, H.6, H.9 y el resto de media/baja.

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
