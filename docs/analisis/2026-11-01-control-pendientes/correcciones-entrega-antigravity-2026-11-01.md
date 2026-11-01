# Correcciones de la entrega de Antigravity — 01/11/2026

Implementadas en `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia`, preservando los cambios anteriores. Meta sigue aplazada. No se hizo commit, push ni despliegue.

## Resultado

- **R1:** `.env.example` y `docs/operacion.md` usan nombres canónicos iguales a los campos de `Settings`. Todos los plazos `SESSION_*_TTL_SECONDS` están expresados en segundos; `SESSION_RETENTION_DAYS` usa días. Un test comprueba que cada variable del ejemplo existe y otro carga las políticas con valores distintos de sus predeterminados para detectar variables ignoradas.
- **R2:** `build_application` construye la tarea periódica sin iniciarla. `Aplicacion.start()` la inicia dentro del loop; la CLI lo ejecuta dentro del `try/finally` que cierra la aplicación. El contexto `async with app` también inicia y cierra. Repetir `start` no duplica tareas; intentar iniciar una aplicación cerrada falla explícitamente.
- **R3:** `RATE_LIMIT_ENABLED=false`, `RETENTION_EXPIRATION_ENABLED=false` y `RETENTION_PURGE_ENABLED=false` son tres decisiones independientes, desactivadas por defecto. Modificar cuotas o plazos no activa políticas. Sin expiración, cargar y volver a guardar una sesión antigua conserva la identidad del pedido incierto, tanto en memoria como en SQL. El recorte del historial permanece independiente del límite de frecuencia.
- Se eliminó el reintento de purga ante `TypeError` que podía omitir el argumento de protección de pedidos inciertos. Un error interno se propaga y no lanza una segunda purga con menos protección.

## Configuración vigente

Las propuestas se mantienen sin activar: 8 mensajes/60 segundos, margen activo de 4, tope global de 120 llamadas lógicas y 4 turnos activos/en espera por conversación. Opciones 1 hora; confirmación 2 horas; pedido pendiente 24 horas; sesión 180 días; conciliación de inciertos 30 días; retención para purga física 30 días.

Los nombres publicados inicialmente que no eran leídos se reemplazaron por los campos reales:

| Nombre anterior | Nombre vigente |
|---|---|
| `RATE_LIMIT_ACTIVE_ORDER_BONUS` | `RATE_LIMIT_ACTIVE_ORDER_MARGIN` |
| `RATE_LIMIT_MAX_GLOBAL_LLM` | `RATE_LIMIT_GLOBAL_MAX_LLM_CALLS` |
| `MAX_PENDING_PER_CONVERSATION` | `RATE_LIMIT_MAX_QUEUED_PER_SESSION` |
| `RETENTION_CONFIRMATION_TTL_HOURS` | `SESSION_CONFIRMATION_TTL_SECONDS` |
| `RETENTION_PENDING_ORDER_TTL_HOURS` | `SESSION_PENDING_ORDER_TTL_SECONDS` |
| `RETENTION_SESSION_TTL_DAYS` | `SESSION_IDLE_TTL_SECONDS` |
| `RETENTION_UNCERTAIN_REGISTRATION_TTL_DAYS` | `SESSION_UNCERTAIN_RECONCILIATION_TTL_SECONDS` |

Convertir horas/días a segundos al trasladar valores. `RATE_LIMIT_GLOBAL_LLM_WINDOW_SECONDS` se eliminó: el límite global comparte `RATE_LIMIT_WINDOW_SECONDS`. No se modificó el `.env` real ni se activó ninguna política sobre datos reales. La purga física, si se habilita explícitamente, puede borrar filas aunque la expiración lógica permanezca apagada; revisar ambos plazos antes de activarla.

## Evidencia

Se escribieron y ejecutaron primero regresiones que fallaban por las causas identificadas. Luego se corrigió la implementación.

- Suite completa: **276 passed in 8.56s** (`python -m pytest -q -p no:cacheprovider`).
- Regresiones añadidas: contrato de nombres y carga de configuración; activación de cuotas; políticas apagadas por defecto; conservación del pedido incierto en memoria/SQLite con carga y guardado tras 200 días; arranque de CLI con purga habilitada; inicio idempotente y rechazo tras cierre; cierre ante error de inicio; purga sin reintento inseguro.
- Los tests anteriores de expiración ahora activan explícitamente la política que prueban.
- Revisión acotada por **Claude Haiku mediante Claude CLI**, exclusivamente lectura: revisión del diseño y revisión final de las correcciones. Resultado final: sin bloqueantes en R1/R2/R3. Se aisló además el helper de los tests de cierre con `_env_file=None`.
- Pruebas con dependencias ficticias, reloj controlado y SQLite temporal. No se enviaron registros, correos ni mensajes reales; no se usaron Gemini o WordPress en vivo para validar estos cambios.

## Límites del alcance

Se conserva la restricción de un proceso. Los contadores de IA limitan llamadas lógicas; no son una medición de cada reintento HTTP o consumo facturable. El informe anterior describe la entrega inicial: este documento registra las correcciones posteriores. Los plazos definitivos siguen pendientes de decisión antes de habilitar las políticas.
