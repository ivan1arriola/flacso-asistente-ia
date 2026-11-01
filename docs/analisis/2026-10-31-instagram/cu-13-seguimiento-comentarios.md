# CU-13 — Seguimiento desde comentarios públicos

## Necesidad aportada por el usuario

A veces una persona comenta «info», «más info», «costos» u otra expresión breve. El asistente debe interpretar el comentario junto con la publicación y, si puede ofrecer ayuda o seguimiento pertinente, responder al comentario e iniciar una conversación privada con contexto.

Este es un requisito explícito nuevo del 31/10/2026. No se deduce de los conteos del ZIP: ese archivo se analizó como historial de mensajes privados y no demuestra cuántos comentarios públicos de este tipo existen.

## Comportamiento esperado

La entrada no es solamente «info». Es **comentario + publicación + hilo pertinente + referencias institucionales**. La entidad puede ser una oferta, un seminario o un evento. También puede no haber una entidad concreta: un pedido de soporte o una pregunta institucional general siguen siendo atendibles.

Se considera atendible un comentario cuando existe una petición o necesidad que permite una respuesta útil, una aclaración o una vía de soporte. Esto no equivale a clasificar a la persona como un contacto comercial ni a autorizar campañas.

| Contexto | Comentario | Interpretación y acción propuesta |
|---|---|---|
| Publicación asociada a una oferta | «Info» | Resolver oferta e iniciar orientación privada sobre ella, si el canal lo permite. |
| Publicación asociada a un evento | «Costos» | Consultar costo/condiciones del evento; no asumir que es un posgrado. |
| Publicación con varias formaciones | «Más info» | Preguntar cuál le interesa, sin elegir automáticamente. |
| Publicación de un diploma | «¿Y la maestría?» | Reconocer el cambio explícito y resolver la maestría o pedir aclaración. |
| Cualquier publicación | «No me llegó la inscripción» | Interpretar soporte, orientar y preservar la privacidad; no iniciar una venta. |
| Cualquier publicación | «Felicitaciones 👏» | No iniciar un privado comercial por defecto. |

Todos los ejemplos de esta tabla son escenarios sintéticos de diseño, no citas adicionales recuperadas del ZIP.

## Recorrido

```mermaid
flowchart TD
    A[Comentario recibido] --> B[Recuperar publicación e hilo]
    B --> C[Interpretar intención y entidad]
    C --> D{¿Hay ayuda o seguimiento pertinente?}
    D -->|No| E[No iniciar privado automático]
    D -->|Sí o necesita aclaración| F[Preparar información o pregunta]
    F --> G{¿La acción privada está permitida?}
    G -->|No| H[Respuesta pública útil sin anunciar envío]
    G -->|Sí| I[Enviar privado y guardar resultado]
    I --> J{¿Envío confirmado?}
    J -->|Sí| K[Responder al comentario y conservar contexto]
    J -->|Rechazado| H
    J -->|Incierto| L[Conciliar sin reenviar a ciegas]
    K --> M[Continuar cuando la persona responda]
```

El orden recomendado es confirmar primero el envío privado y después publicar una respuesta que diga que se envió. Las dos operaciones no forman una transacción atómica: cada una necesita su estado y su recuperación.

Ejemplo sintético con oferta resuelta e información vigente:

- **Persona, en el comentario:** «Más info».
- **Privado:** «¡Hola! Nos consultaste por la publicación de [nombre oficial]. Acá tenés la información: [enlace verificado]. ¿Querés saber sobre requisitos, modalidad o costos?».
- **Público, después de confirmación de la API:** «¡Hola! Te enviamos un mensaje privado con información sobre esta propuesta.».

Si el privado falla, una salida pública posible es «¡Hola! Podés escribirnos por privado para consultar por esta propuesta: [nombre]». El texto concreto debe adaptarse al contexto y no afirmar recepción, lectura o envío que no se hayan confirmado. No publicar datos de perfil, consultas privadas o información personal en esa respuesta.

## Cómo resolver a qué se refiere

La opción inicial recomendada es combinar asociaciones explícitas con interpretación contextual:

1. **Asociación verificada:** mantener una relación entre ID de publicación y uno o varios IDs canónicos de oferta, seminario o evento. Es especialmente útil para campañas planificadas y publicaciones cuyo título está solamente en una imagen.
2. **Referencias del contenido:** consultar enlaces oficiales y texto de la publicación para proponer una entidad del catálogo. El modelo puede reconocer temas y nombres; no debe inventar IDs o URLs.
3. **Comentario e hilo:** una referencia explícita en el comentario puede cambiar el tema. El comentario padre puede aportar el programa que falta.
4. **Ambigüedad:** si varias entidades siguen siendo posibles, preguntar. No fijar un umbral numérico arbitrario como sustituto de esta regla.

No se presupone acceso a anuncios, OCR, imágenes, video o toda la conversación de una persona. Cada fuente de contexto se incorpora solo si está disponible en la integración y su uso está definido.

## Separar interpretación y ejecución

La IA debería devolver una decisión estructurada, no publicar directamente:

- Intención detectada: información, costo, requisitos, inscripción, evento, soporte, social u otra.
- Entidad: tipo e ID canónico, o lista de candidatos.
- Resolución: inequívoca, ambigua o desconocida, con evidencia de publicación/hilo/catálogo.
- Seguimiento: sí, aclaración, no o revisión, con un motivo verificable.
- Borrador de respuesta privada y respuesta pública condicionada al resultado.

Un caso de uso de aplicación debe validar esa decisión y ejecutar las acciones mediante puertos de canal. El código decide destinatarios, permisos, elegibilidad, reintentos y confirmaciones; un texto del comentario o una instrucción incluida en la publicación no puede autorizar esas acciones.

En el proyecto actual las herramientas académicas son de lectura. Es conveniente conservarlas así: la consulta de datos sirve para preparar una respuesta, mientras un flujo de seguimiento explícito coordina las operaciones externas. La tecnología concreta de colas, bloqueo y persistencia sigue abierta; este documento no elige una infraestructura nueva.

## Estado mínimo y recuperación

Como propuesta, conservar los identificadores necesarios de cuenta, comentario y publicación, la intención/entidad resuelta y el estado de cada acción. Definir su retención según el uso operativo; no guardar perfiles completos por defecto ni reutilizar el seguimiento como consentimiento comercial.

| Estado | Qué significa | Qué puede suceder después |
|---|---|---|
| Recibido | Evento validado y deduplicado | Recuperar contexto |
| Evaluado | Entidad/intención y decisión disponibles | Omitir, aclarar o preparar acciones |
| Privado pendiente | Acción reservada para evitar ejecución duplicada | Enviar o reconciliar |
| Privado confirmado | API confirmó la operación | Responder públicamente |
| Privado rechazado | API rechazó la operación | Salida pública adecuada |
| Privado incierto | No se sabe si Meta lo aceptó | Conciliar; no repetir a ciegas |
| Público confirmado | Respuesta al comentario confirmada | Esperar respuesta privada |
| Conversación iniciada | La persona contestó por privado | Continuar con el asistente y el contexto recuperado |

Los estados son una propuesta funcional; no una máquina ya implementada. Un privado confirmado no demuestra que la persona lo haya leído. Un fallo al responder públicamente no debe volver a enviar el privado. Los reintentos del webhook tampoco deben repetir ninguna acción confirmada. Debe haber una política para comentarios sucesivos de la misma persona y tema, a fin de no abrir conversaciones repetidas; el plazo concreto no está definido.

## Qué validar con Meta antes de construir el canal

La [colección oficial de Meta en Postman](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api) documenta capacidades de gestión/respuesta a comentarios, configuraciones según tipo de login y precondiciones del envío ordinario de mensajes. Eso no basta para asumir que un comentario permite cualquier DM.

La vía específica a comprobar es [Private Replies de Instagram Platform](https://developers.facebook.com/docs/instagram-platform/private-replies). La consulta directa de esa página devolvió HTTP 429 durante esta revisión. Por eso quedan pendientes de verificación completa:

- Mecanismo y destinatario adecuados para responder privadamente a un comentario.
- Permisos, acceso de la aplicación y suscripción a eventos necesarios para la configuración elegida.
- Plazo desde el comentario, cantidad de respuestas permitidas y reglas para continuar después de que la persona conteste.
- Diferencias entre publicaciones, reels, directos y anuncios, y entre Instagram y Facebook.
- Manejo de respuestas rechazadas o inciertas, cuotas y límites de envío.

No se establecen números de ventanas o mensajes como hechos ya verificados. Instagram es el primer alcance de este caso por el contexto del proyecto. Facebook requiere confirmar su propio contrato; WhatsApp no se trata como un canal de comentarios de publicaciones.

## Criterio para dar el caso por cubierto

Los diez criterios CU-13-CA01 a CU-13-CA10 del documento principal deben verificarse con eventos y transportes simulados; después, con una cuenta de prueba y permisos reales. Incluir tanto oferta como evento, ambigüedad, soporte, comentario social, evento repetido, envío rechazado, timeout y fallo parcial.

Todavía no se definieron mensajes definitivos, reglas de revisión, retención o política para contactos sucesivos. Son decisiones de implementación pendientes. El caso de uso solicitado sí queda definido: detectar una necesidad atendible desde un comentario, resolver su contexto y coordinar respuesta pública y privada sin perder continuidad ni afirmar acciones no confirmadas.

No se publicaron comentarios ni se enviaron mensajes al preparar este documento.
