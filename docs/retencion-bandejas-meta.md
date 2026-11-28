# Inventario de retención y bandejas Meta

Este inventario describe el esquema y las políticas que implementa el repositorio. Es una nota técnica, no una aprobación de retención ni una recomendación de plazos. Los plazos actualmente configurados son propuestas técnicas; los nuevos plazos y su activación requieren aprobación formal pendiente.

## Datos persistidos y claves

- `meta_inbox` y `meta_outbox` (`src/asistente/infrastructure/meta/store.py`) sostienen los mensajes privados. Inbox guarda texto entrante, `user_id`, `account_id`, `event_id`, canal, fecha, estado/código y referencias de anuncio; `event_key` es la clave única de idempotencia/deduplicación. Outbox guarda el JSON del mensaje saliente, estado de envío y `remote_id`, con clave compuesta `(event_key, parte)`. El texto entrante y payloads de salida son contenido, no claves.
- La bandeja vacía cuerpos en estados terminales y al pasar elementos a revisión en las rutas correspondientes. En revisión, inbox conserva texto enmascarado; outbox puede quedar en `{}`. Los envíos `sending` interrumpidos pasan a `uncertain` y su inbox a revisión; esa incertidumbre y sus códigos/IDs deben poder conciliarse antes de retirar la fila.
- `meta_comentarios` (`infrastructure/meta/comentarios.py`) guarda texto de comentario y respuestas privada/pública, más IDs de comentario, cuenta, usuario, publicación, estado y tiempos. `comentario_id` es único para deduplicar; `user_id` y texto son datos de contenido/identidad. `meta_disparadores` guarda reglas y parámetros operativos, no eventos personales.
- `meta_moderacion` (`infrastructure/meta/moderacion.py`) conserva texto enmascarado, categoría, motivo y aviso junto al ID de comentario/publicación, estado, autor y tiempos de decisión. El ID de comentario es clave primaria; el estado permite seguimiento de la decisión.
- `meta_publicaciones` (`infrastructure/meta/publicaciones.py`) conserva enlace, epígrafe, sugerencias/etiquetas y estado de publicaciones, con `publicacion_id` como clave primaria. No es la bandeja de mensajes personales.
- `sesiones` (`infrastructure/storage/sql.py`) contiene la sesión serializada, incluida la identidad opaca de sesión y estado conversacional. Las sesiones del pedido de información redactan los mensajes personales; los estados inciertos retienen `id_proceso` para conciliación. La clave de sesión identifica la fila; no es contenido de mensaje.

Para una futura auditoría de ciclo de vida, registrar como mínimo: tabla/categoría de dato, finalidad operativa, clave de deduplicación o correlación, campos de contenido/PII, estado terminal o incierto, fecha de creación/última actividad, condición verificable de borrado o vaciado y versión de esquema/política aplicada. No registrar cuerpos ni secretos en esa auditoría.

## Inicialización del esquema

El almacenamiento usa SQLAlchemy `create_all` al abrir cada store (sesiones, inbox/outbox, comentarios, moderación, publicaciones y configuración). `meta_inbox` además agrega por compatibilidad columnas de referencia faltantes y sanea referencias según estado. No hay migraciones versionadas de Alembic para estas tablas; `create_all` no documenta por sí mismo una estrategia de cambio/retroceso de datos.

## Retención configurada hoy

Los defaults del código están apagados para expiración lógica (`RETENTION_EXPIRATION_ENABLED=false`) y purga automática de sesiones (`RETENTION_PURGE_ENABLED=false`). Los defaults técnicos incluyen opciones 3600 s, confirmación 7200 s, pedido incompleto 86400 s, inactividad 15552000 s, reconciliación incierta 2592000 s, purga tras 30 días e intervalo 3600 s. `meta_review_retention_enabled` también tiene default `false` y `meta_review_retention_days` default 7; es una configuración técnica distinta para revisión Meta.

`deploy/compose.production.yml` activa expiración y purga de sesiones (y límites) sin redefinir sus valores. `docs/operacion.md` indica que la aprobación formal sigue pendiente; la afirmación del compose por sí sola no constituye evidencia de aprobación. La purga de sesiones no equivale a una política aprobada para inbox/outbox, comentarios, moderación o publicaciones. No inferir ni asignarles plazos nuevos en este inventario.

## Condiciones para migración y ensayo PostgreSQL

Antes de proponer o desplegar una migración: inventariar columnas, restricciones e índices existentes desde el código; definir con responsables la finalidad y aprobación escrita por categoría; mapear explícitamente claves de idempotencia, estados activos/terminales/inciertos y tratamiento de contenido; preparar migración versionada, reversible cuando sea viable, con conteos/validaciones antes y después; y documentar recuperación ante fallo. La ejecución de `create_all` no reemplaza ese plan.

Un ensayo verificable debe usar una base PostgreSQL aislada y descartable, esquema vacío y copia sintética sin datos reales ni secretos. Confirmar que cada store inicializa sus tablas, que las restricciones únicas/composite impiden duplicados, que los estados inciertos permanecen conciliables, que el vaciado de contenido conserva los campos mínimos de seguimiento y que la migración puede aplicarse desde la versión de esquema de origen. Registrar versión de código/esquema, comandos, resultado y conteos sintéticos. No activar ni ejecutar purga como parte de este ensayo.

Fuentes: `src/asistente/infrastructure/meta/store.py`, `comentarios.py`, `moderacion.py`, `publicaciones.py`, `src/asistente/infrastructure/storage/sql.py`, `configuracion.py`, `src/asistente/config.py`, `deploy/compose.production.yml` y `docs/operacion.md`.

## Compatibilidad de la entrega

- La columna `meta_inbox.tipo_entrada` es aditiva, tiene default vacío y es compatible con el escritor de la versión anterior; se puede volver a esa versión sin exigir que conozca la columna.
- Una sesión legada del proceso de consulta refresca el resumen antes de continuar si no se puede determinar el origen de la opción.
- Las cookies de sesión `v1` requieren un nuevo inicio de sesión. Configurá `ADMIN_SESSION_SECRET` independiente, de al menos 32 caracteres; si se omite, las sesiones nuevas no persisten entre reinicios.
- `TELEGRAM_USUARIOS_AUTORIZADOS` acepta IDs positivos separados por comas. Vacío mantiene avisos y modo de prueba, pero bloquea las acciones.
