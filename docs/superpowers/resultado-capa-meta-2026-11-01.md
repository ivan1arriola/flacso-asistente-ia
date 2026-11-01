# Capa de mensajes privados Meta — resultado

Implementada en `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia` el 01/11/2026,
según el diseño aprobado. Primera etapa: mensajes privados Instagram y Facebook Messenger,
conexión directa en el asistente. No se desplegó ni se conectaron cuentas reales.

## Separación de capas

El chat recibe `IncomingMessage(conversation_id, user_id, text)` y devuelve `Respuesta` neutral.
No identifica consola, Meta ni WordPress como interfaz. Los presentadores y UTM se trasladaron
a `interfaces/`; el origen del registro se resuelve externamente, sin interpretar la clave
opaca de conversación. La compatibilidad de las sesiones y del eventId anterior está probada.

## Implementación

- `interfaces/meta/http.py`: verificación GET, firma sobre cuerpo original, límite de tamaño,
  normalización y commit del inbox antes de responder 200. El request no espera al LLM ni a Graph.
- `interfaces/meta/worker.py`: consumidor único, ejecución del chat con tiempo máximo, presentación
  externa, outbox por parte, comprobación de ventana y recuperación conservadora.
- `infrastructure/meta/`: modelos de cuenta/evento/resultado, firma y challenge, normalización,
  cliente Graph y bandejas SQL durables. Texto, quick replies y postbacks; filtrado de ecos y
  eventos fuera del alcance. Claves estables acotadas, separadas por cuenta y canal.
- `meta_container.py`: composición con cuentas configuradas explícitamente, persistencia obligatoria
  y ciclo de vida de recursos. En ensayo también desactiva el registro institucional real.
- `config.py` y `.env.example`: campos Meta con credenciales enmascaradas y tres interruptores
  inicialmente apagados: Instagram, Messenger y envío real.
- `asistente-meta`: servicio HTTP local y operaciones locales `estado` / `cerrar-revision`.
- Dockerfile/Compose: dependencias opcionales Meta y perfil local con un worker.

Una entrega repetida no vuelve a procesar el evento. Una parte confirmada no se reenvía por un
fallo posterior. Ante timeout o caída entre Meta y SQL se conserva resultado incierto/revisión;
no se promete exactamente una vez ante toda falla ni se reintenta a ciegas.

La revisión independiente detectó un atasco posible tras fallo de BD al guardar una confirmación
de envío; se reprodujo y corrigió, con prueba que verifica que otro evento continúa y el anterior
no se vuelve a enviar. También se corrigieron firmas no ASCII, confirmaciones Graph inválidas,
redirecciones, introducción de listas, títulos de botones y deduplicación de pulsaciones.

## Distribución del trabajo por CLI

| Participante | Trabajo |
|---|---|
| Claude Sonnet mediante Claude CLI | Desacople del núcleo, presentación/atribución externas y regresiones de identidad. |
| Antigravity con Gemini 3.8 Flash Medium mediante `agy` | Primera implementación de seguridad, normalizador, cliente y pruebas ficticias del transporte. |
| Claude Haiku mediante Claude CLI | Relevamiento y revisiones independientes de arquitectura/recuperación; revisión final del bloqueante corregido sin nuevos bloqueantes en ese alcance. |
| Codex | Contratos, integración, persistencia, interfaz HTTP, consumidor, regresiones adicionales, correcciones, documentación y ejecución de pruebas. |

Los implementadores externos no ejecutaron comandos ni enviaron mensajes reales. Sus resultados
se contrastaron con el código y las pruebas locales, no se aceptaron como evidencia de ejecución.

## Verificación final

- **324 passed in 14.79s** con `python -m pytest -q -p no:cacheprovider`: 48 pruebas más que la
  base de 276, incluyendo transporte, cola, HTTP/consumidor, extremos y neutralidad del chat.
- `git diff --check`: correcto.
- `asistente-meta --help`: correcto.
- `docker compose --profile meta config --no-env-resolution --no-interpolate -q`: correcto.
- No se ejecutó construcción/arranque Docker ni PostgreSQL en vivo; las pruebas de persistencia
  usan SQLite temporal y los envíos HTTP se simulan.

## Uso y límites

Desde el repo: `pip install -e ".[dev,meta]"` y `asistente-meta`.
Los endpoints son `/meta/instagram/webhook` y `/meta/messenger/webhook`, con GET/POST.
La guía de operación completa está en `docs/meta-mensajes-privados.md`.

Instagram usa Instagram Login nativo; no se intercambia automáticamente con Facebook Login.
Falta verificar app/cuentas/permisos/suscripciones, versión Graph y HTTPS con cuentas de prueba
antes de activar envíos. El servicio exige una base persistente cuando hay adaptadores habilitados.

Siguen fuera de alcance comentarios públicos, WhatsApp y widget WordPress. Se conserva una sola
instancia/consumidor; no hay agrupación de mensajes consecutivos. La retención de inbox/outbox
requiere decisión operativa y no tiene borrado automático activado. Se preservan claves de dedupe.

No se leyó/modificó el `.env` real para configurar Meta, no se publicaron endpoints ni se enviaron
DMs, correos o registros reales. Se conservaron los cambios anteriores. No se hizo commit ni push.
