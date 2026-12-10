# Mensajes privados de Instagram y Messenger

Conexión directa en `flacso-asistente-ia`, implementada y probada localmente. No está desplegada
ni conectada a las cuentas reales. Comentarios públicos y WhatsApp quedan fuera de esta etapa.

## Capas y contratos

```mermaid
flowchart TD
    C[Consola] --> E[Entrada neutral: conversación opaca y texto]
    M[Webhook Instagram / Messenger] --> V[Firma y cuenta válidas]
    V --> I[Inbox SQL: guardar antes del HTTP 200]
    I --> W[Consumidor del adaptador]
    W --> E
    F[Futuro widget WordPress] --> E
    E --> A[Aplicación: Agent y casos de uso]
    A --> D[Dominio y puertos abstractos]
    A --> R[Respuesta neutral: texto y opciones]
    R --> P[Presentación y atribución externas]
    P --> C
    P --> O[Outbox SQL por parte]
    O --> T[Transporte Graph]
```

El núcleo no identifica plataformas: `IncomingMessage` lleva `conversation_id`, `user_id` y
`text`. La clave es opaca para el chat. `Contexto` y `ConsultaInformacion` usan esa identidad;
no tienen un campo de canal. Una prueba comprueba que `application/` y `domain/` no importen
adaptadores ni nombren canales o atribución UTM.

`interfaces/presentacion.py` decide formato/capacidades; `interfaces/atribucion.py` agrega UTM
a las cartas. El dominio produce el enlace de carta sin campaña. El origen del registro
institucional se declara en el adaptador con un `ContextVar`, aislado por ejecución. No se
deduce el origen analizando la clave de conversación.

`container.py` compone el núcleo; `meta_container.py` conecta ese núcleo con las implementaciones
Meta. Cambiar de interfaz no requiere agregar condiciones al dominio ni al agente. WordPress
como repositorio académico es independiente de un futuro widget WordPress como interfaz.

## Preparación local

```powershell
pip install -e ".[dev,meta]"
asistente-meta --help
asistente-meta
```

Sirve en `127.0.0.1:8000`. Todas las integraciones están desactivadas por defecto.
`GET /health` verifica el proceso; `GET /ready` responde 503 si no hay integración habilitada
o si faltan consumidor/base. Cuando está disponible informa conteos y `requires_review`,
sin textos privados. No demuestra que Meta haya concedido permisos ni que un token sea válido.

Docker local: `docker compose --profile meta up --build meta`. El puerto publicado también
está restringido a localhost. El perfil sirve con un worker y desactiva access logs, porque
la URL de verificación puede contener el token. No se ejecutó un despliegue público.

## Configuración

Configurá los canales desde `/admin/configuracion` o usá los nombres de la tabla si necesitás fijar
valores en `.env`. Los secretos se enmascaran en `Settings` y quedan fuera de la cola.

| Variable | Uso |
|---|---|
| `META_INSTAGRAM_ENABLED` / `META_MESSENGER_ENABLED` | Habilitan la recepción de cada adaptador. Predeterminado: `false`. |
| `META_SEND_ENABLED` | Predeterminado `false`: procesa en ensayo, no envía DMs ni registra consultas institucionales reales desde este adaptador. No convertir automáticamente resultados simulados en envíos reales. |
| `META_GRAPH_API_VERSION` | Versión habilitada en la app, formato `vN.N`, sin predeterminado supuesto. |
| `META_VERIFY_TOKEN` | Token elegido para la verificación GET, no es el access token. |
| `META_INSTAGRAM_ACCOUNT_ID`, `META_INSTAGRAM_ACCESS_TOKEN`, `META_INSTAGRAM_APP_SECRET` | Instagram Login nativo: cuenta profesional, token y secreto de su app/producto. |
| `META_MESSENGER_PAGE_ID`, `META_MESSENGER_ACCESS_TOKEN`, `META_MESSENGER_APP_SECRET` | Página de Facebook, token de página y secreto de su app. |
| `META_ADS_ACCESS_TOKEN` | Opcional. Token de solo lectura con `ads_read` para convertir el `ad_id` de un chat abierto desde un anuncio en nombre de anuncio, conjunto y campaña. Sin él se guarda solo el `ad_id`. La atribución se guarda 30 días por conversación y viaja en el campo `adAttribution` del registro de consultas (el puente de WordPress debe aceptarlo). |
| `DATABASE_URL` | Base persistente obligatoria si hay un adaptador habilitado. PostgreSQL en producción; SQLite de archivo para desarrollo. No se admite memoria en la composición real. |
| `META_MAX_BODY_BYTES` | Límite de cuerpo recibido: 1048576 bytes. |
| `META_MAX_PENDING_EVENTS` | Capacidad local de trabajo no resuelto: 1000. Si se agota, responde 503 para permitir reentrega. |
| `META_PROCESSING_TIMEOUT_SECONDS` | Máximo de procesamiento del chat: 180 segundos. Al vencer pasa a revisión, sin repetir acciones externas. |
| `META_REVIEW_RETENTION_ENABLED` | Habilita el vaciado de los cuerpos de mensajes en revisión al arrancar y durante el consumo. Desactivado por defecto. |
| `META_REVIEW_RETENTION_DAYS` | Antigüedad del evento a partir de la cual se vacían los cuerpos si la política está habilitada. Por defecto, 7 días. |

No usar tokens de Facebook Login como si fueran tokens de Instagram Login. El adaptador
Instagram de esta entrega usa `graph.instagram.com`; Messenger usa `graph.facebook.com`.
Si las cuentas existentes están configuradas con otro tipo de login, hace falta adaptar y
probar ese contrato antes de activarlas; no se implementó una selección automática de token.

Para SQLite dentro del contenedor puede elegirse una URL bajo `/app/data`, que tiene un volumen.
La consola y Meta pueden usar la misma base para pruebas de estructura, pero no deben operar
concurrentemente sobre una misma conversación: sigue vigente la restricción de una instancia.

## Endpoints y recorrido

| Método y ruta | Responsabilidad |
|---|---|
| `GET /meta/instagram/webhook` | Verificación del webhook Instagram. |
| `POST /meta/instagram/webhook` | Firma con el secreto Instagram, normalización y persistencia. |
| `GET /meta/messenger/webhook` | Verificación del webhook Messenger. |
| `POST /meta/messenger/webhook` | Firma con el secreto Messenger, normalización y persistencia. |

La firma usa los bytes originales del cuerpo. Un token/firma incorrecto devuelve 403;
un cuerpo excesivo, 413; JSON inválido firmado, 400. Una integración deshabilitada devuelve 404.
Un error de persistencia o falta de capacidad devuelve 503: no se confirma un evento perdido.

El 200 se devuelve después del commit del inbox, sin esperar al modelo ni a Graph. El consumidor
es separado del request y serializa el trabajo. Texto, quick replies y postbacks se convierten
a texto neutral. Se reconocen referencias de publicaciones compartidas, reels, historias y
anuncios. Las consultas de precios siguen el proceso de información por correo, con el
programa de la referencia como contexto cuando se identifica. Se ignoran los ecos, recibos,
reacciones y adjuntos de imagen o audio sin texto que no aportan una referencia.

Un referral de anuncio independiente se guarda temporalmente, sin generar un turno. Por
cuenta y conversación, se vincula al primer mensaje cuyo timestamp esté a diez segundos o menos
del referral, en cualquier orden. Si el mensaje ya se reclamó cuando llega el referral, se agota
la atribución sin repetir el turno.
Los títulos y códigos de campaña se enmascaran antes de guardar y los metadatos de la referencia
se vacían al preparar la respuesta, expirar o pasar a revisión.

Graph se consulta por ID de media, con caché por cuenta y un límite total de 2,5 segundos.
Un enlace con código corto de Instagram puede coincidir con un disparador o con un permalink
en la primera página de publicaciones de la cuenta. Una URL opaca o una consulta a Graph
fallida dejan el turno sin ese enriquecimiento.

La clave de evento es una huella de cuenta/canal/tipo/identidad estable, acotada a 64 caracteres.
En un postback se incluyen persona, timestamp del evento y payload, porque un mismo mensaje
puede ofrecer varios botones y recibir varias pulsaciones. Si no trae `mid`, se conserva un
identificador **local** explícito, no se inventa un ID atribuido a Meta. No se usa la hora de
recepción como identidad. La conversación incluye cuenta y persona para evitar mezclas.

## Recuperación y operación

El inbox guarda `pending`, `processing`, `prepared`, `done`, `simulated`, `expired`, `review`,
`resolved` y `attribution`. El outbox guarda cada parte como `pending`, `sending`, `sent`, `simulated`,
`rejected` o `uncertain`.

- Una redelivery no llama otra vez al chat ni vuelve a enviar partes confirmadas.
- La sesión, las partes del outbox y el estado `prepared` del inbox se guardan en una misma transacción SQL.
- Al cerrar un evento se vacían los cuerpos de ambas bandejas. El arranque aplica la misma limpieza
  a eventos ya cerrados y conserva las claves de deduplicación, los estados y los IDs de envío.
- Un envío solo se confirma si Graph devuelve un `message_id` de texto válido.
- Rechazos, timeout, respuesta inválida o resultado incierto no se reenvían a ciegas.
- Ante reinicio o fallo al persistir el resultado, un trabajo interrumpido pasa a revisión;
  un envío reservado pasa a incierto. La respuesta HTTP de Meta no es una transacción con SQL.
- No se promete entrega exactamente una vez ante cualquier caída. Se prioriza conservar
  evidencia y evitar repetición automática de acciones de resultado desconocido.
- Se comprueba la ventana conservadora de 24 horas desde el evento antes de procesar y
  antes de cada parte; no usa excepciones publicitarias ni etiquetas de atención humana.
- El texto introductorio de una lista se envía como parte separada; el carrusel conserva
  el título completo y usa un botón corto «Elegir», sin recortar el payload de selección.

Herramientas **locales**, sin endpoints administrativos públicos:

```powershell
asistente-meta estado
asistente-meta cerrar-revision CLAVE_DEL_EVENTO_REVISADO
```

`estado` muestra conteos y hasta 100 claves/códigos técnicos de revisión, sin destinatarios
ni textos. Cerrar una revisión libera cupo, conserva la deduplicación y no reintenta nada;
usarlo solo después de revisar el caso. No resuelve por sí mismo si un DM incierto llegó.

La cola persistida contiene el texto privado necesario para procesar y recuperar respuestas.
Las políticas de sesión no purgan automáticamente estas tablas. No hay borrado automático de
inbox/outbox en esta entrega: definir retención y procedimiento de conciliación antes de
producción; eliminar claves de dedupe demasiado pronto permitiría reentregas duplicadas.
No registrar cuerpos, destinatarios ni secretos en logs del adaptador o del proxy HTTPS.

## Verificación y activación futura

Pruebas locales con SQLite temporal, HTTP simulado y dependencias ficticias: firma, cuenta,
deduplicación, postbacks, botones/listas, persistencia antes del 200, reinicio, fallo de BD
después de envío, límite de tiempo, ventana, ensayo y envío parcial. La suite completa también
comprueba que la consola sigue funcionando y que el eventId anterior conserva su identidad.

No se verificaron tokens/permisos/cuentas reales, DMs reales ni concurrencia PostgreSQL en vivo.
Antes de habilitar: revisar tipo de login, versión Graph, permisos/acceso de la app, suscripciones
de mensajes y postbacks, HTTPS y filtrado de logs del proxy; probar con cuentas de prueba y
definir la retención de la cola. Estos son pasos de activación, no acciones ya realizadas.

Fuentes primarias consultadas:

- [Colección oficial de Meta para Instagram](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api).
- [Colección oficial de Meta para Messenger](https://www.postman.com/meta/messenger-platform-api/documentation/iyp204x/messenger-platform-api).
- [Ejemplo oficial de Messenger](https://github.com/fbsamples/messenger-platform-samples/tree/main/node).
- [Ciclo de vida de FastAPI](https://fastapi.tiangolo.com/advanced/events/).

Varias páginas directas de developers.facebook.com devolvieron 429 durante la preparación.
No se trató la documentación de terceros como prueba de permisos concedidos a FLACSO.
