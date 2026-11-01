# Capa de mensajes privados Instagram / Messenger

Estado: diseño aprobado por el usuario e implementado para pruebas locales. Proyecto: flacso-asistente-ia. Fecha: 01/11/2026.

## Decisiones confirmadas por el usuario

- Primera etapa: mensajes privados de Instagram y Facebook Messenger.
- Conexión directa dentro de flacso-asistente-ia; flacso-meta-bot no será intermediario.
- La capa interna del chat no debe saber si se ejecuta en consola, Meta o WordPress.
- Se pueden distribuir tareas entre otros LLM por CLI.

## Enfoques considerados

1. Adaptadores directos en el proyecto Python: elegido por el usuario. Reutiliza el asistente y sus contratos, con un solo servicio que operar.
2. flacso-meta-bot como intermediario: descartado para esta etapa; suma otro servicio y otra coordinación de entregas.

## Separación de capas

```text
Consola       Instagram / Messenger       Futuro widget WordPress
   |                   |                           |
   +------ adaptadores de entrada y salida --------+
                       |
          solicitud y respuesta neutrales
                       |
           casos de uso del chat / puertos
                       |
              dominio conversacional

Infraestructura implementa persistencia, proveedor LLM, fuentes académicas
y transportes. La raíz de composición conecta implementaciones con puertos.
```

El núcleo recibe una clave opaca de conversación y texto; devuelve `Respuesta` con texto y opciones neutrales. No interpreta nombres de canales, cuerpos de webhook, firmas, tokens, APIs Graph, límites de botones ni códigos HTTP. Los IDs de cuenta y destinatario permanecen en el adaptador. No hay `if instagram` / `if consola` / `if wordpress` en la lógica del chat.

El código actual requiere ajustes reales antes de enchufar Meta: `IncomingMessage.channel`, `Contexto.canal`, los presentadores registrados por nombre de canal en `application/` y la atribución UTM/registro que pasa por dominio/aplicación. La preparación trasladará la selección de presentadores, los formatos y la atribución de transporte a los adaptadores. Los casos de uso solo conocen el puerto de registro institucional. Se preservarán las claves de sesiones existentes y la identidad de los pedidos en curso; no se invalidarán sesiones por cambiar la forma del contrato.

WordPress como fuente de datos académicos es otro adaptador: el dominio sigue hablando con repositorios abstractos. Un futuro widget WordPress será un adaptador de canal distinto de la API de contenidos, sin modificar el núcleo.

## Adaptador HTTP y entrega

Propuesta técnica: FastAPI con un ciclo de vida explícito, manteniendo la restricción existente de una instancia/un worker.

1. GET de verificación del webhook: compara el token y devuelve el challenge.
2. POST: limita tamaño, valida firma sobre los bytes originales, valida cuenta y destinatario y normaliza mensajes de texto, respuestas rápidas y postbacks. Ignora ecos, recibos y eventos ajenos a este alcance.
3. Persiste el evento con clave única antes de responder HTTP 200. No ejecuta el LLM ni llama a Meta dentro del webhook.
4. Un consumidor procesa el trabajo guardado, llama al chat por su contrato neutral y persiste la respuesta pendiente de entrega.
5. El presentador del adaptador aplica las capacidades del medio; el transporte convierte los mensajes en solicitudes Graph. Se conserva el orden y se registra la confirmación de cada parte.

Se propone reutilizar SQLAlchemy/PostgreSQL y SQLite para pruebas; no incorporar Redis u otro broker en esta etapa. No se considerará durable una cola solo en memoria ni `BackgroundTasks` como almacenamiento. La primera implementación usará un consumidor y orden de recepción; no prometerá escalado horizontal.

## Duplicados y fallos

- Dedupe por cuenta, tipo de evento e ID de Meta. Una redelivery no vuelve a generar respuestas ni registrar consultas.
- No mezclar conversaciones de cuentas distintas aunque coincida el ID de una persona.
- Un timeout de envío no equivale a rechazo: marcar resultado incierto, sin reenvío automático ciego.
- Una respuesta partida conserva el estado por parte; un fallo posterior no vuelve a mandar las partes confirmadas.
- Un trabajo interrumpido durante procesamiento se señala para recuperación explícita; no se promete entrega exactamente una vez ante cualquier caída.
- Verificar elegibilidad y ventana antes del envío. No usar etiquetas reservadas a atención humana para el bot.
- Persistir solo el contexto necesario para ejecutar/recuperar; logs sin textos privados ni credenciales. La retención de la cola necesita documentarse junto con las políticas existentes, sin activar borrados reales.

## Configuración y alcance de la prueba

Integración y envíos reales desactivados por defecto. Configuración explícita de versión Graph, cuenta/página, credenciales y tipo de acceso de Instagram. No asumir que un token de Instagram Login es intercambiable con uno de Facebook Login. Preparar pruebas de contrato con HTTP simulado y eventos ficticios. No configurar cuentas de Meta, publicar endpoints ni enviar DMs reales en esta etapa.

Pruebas necesarias: independencia de capas; consola sin regresiones; firma válida/incorrecta y cuerpo alterado; desafío; cuenta incorrecta; eventos repetidos; texto/quick reply/postback; ecos y eventos ignorados; persistencia antes del 200; reinicio; ventanas vencidas; envío parcial, rechazo e incertidumbre; cierre coordinado.

Fuera de alcance: comentarios públicos, WhatsApp, campañas, bandeja administrativa y despliegue.

## Fuentes consultadas y límites

- Colección oficial de Meta para Instagram: https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api — distingue modalidades de login, condiciones de inicio de conversación y ejemplos de plantillas/envío.
- Colección oficial de Messenger: https://www.postman.com/meta/messenger-platform-api/documentation/iyp204x/messenger-platform-api — token de página, permiso `pages_messaging` y ventana estándar.
- Las páginas directas de developers.facebook.com devolvieron HTTP 429 en este relevamiento. Antes de habilitar envíos reales se comprobarán los permisos, los límites y la versión habilitada en la aplicación concreta. No se deduce del repo que las cuentas ya tengan permisos o suscripciones operativas.
