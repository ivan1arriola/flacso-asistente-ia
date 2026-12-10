# Referencia: extracción textual del PDF original

<PARSED TEXT FOR PAGE: 1 / 19>
APIs DE META PARA EL BOT
INSTITUCIONAL DE FLACSO URUGUAY
Informe técnico consolidado: Instagram, Facebook Pages, Messenger,
WhatsApp Business Platform, Marketing API y Lead Ads

Fecha de corte documental: 10 de diciembre de 2026
Ámbito: diseño de una nueva integración multicanal. No describe ni presupone la
implementación actual.
IMPORTANTE. Este informe distingue entre capacidades documentadas por Meta y
acceso efectivo de una aplicación concreta. Que un endpoint exista no significa que
FLACSO ya tenga permisos, revisión aprobada, activos vinculados o acceso
avanzado. Todo flujo de producción debe validarse con la app, las cuentas y los
tokens reales.


Contenido
1. Objetivo, alcance y criterios de lectura
2. Resumen ejecutivo y conclusiones principales
3. Modelo de integración, versiones y autenticación
4. Capacidades por canal y superficie
5. Meta Ads, Marketing API y Lead Ads
6. Moderación y acciones disponibles
7. Matriz consolidada de capacidades
8. Resolución de contexto y confiabilidad
9. Arquitectura recomendada
10. Flujos y árboles de decisión
11. Recomendaciones priorizadas para FLACSO
12. Plan de validación y checklist de implementación
13. Incertidumbres, riesgos y aspectos no garantizados
14. Referencias oficiales de Meta


1. Objetivo, alcance y criterios de lectura
El objetivo es consolidar la investigación sobre las APIs de Meta que pueden aportar valor a
un bot institucional de FLACSO Uruguay, con foco en recibir interacciones, identificar el
contenido que las originó, recuperar contexto, responder, moderar y derivar conversaciones
a personas. El diseño debe poder construirse desde cero y no heredar decisiones de una
implementación anterior.
<PARSED TEXT FOR PAGE: 2 / 19>
El alcance funcional considerado comprende: comentarios en publicaciones orgánicas y
promocionadas; mensajes privados de Instagram y Messenger; respuestas y menciones
vinculadas a historias; contenido compartido por DM, incluidos Reels; publicaciones y
comentarios de Páginas de Facebook; WhatsApp Business Platform como canal previsto
antes de finalizar 2026; consulta de campañas, conjuntos de anuncios, anuncios y
creatividades; y recuperación de formularios y leads de Meta Lead Ads.
Se parte de dos criterios de producto expresos: el bot atiende principalmente interacciones
sociales (comentarios y mensajes), y las conversiones de anuncios suelen ocurrir en el sitio
web. Por tanto, la Marketing API debe usarse para recuperar origen y contexto publicitario
cuando sea útil, no para convertir al bot en un sistema de gestión de conversiones ni en un
motor de campañas.
En todo el documento se separan tres niveles: (a) datos presentes directamente en un
webhook; (b) datos que pueden recuperarse mediante una consulta posterior a Graph API o
Marketing API, si se dispone de permisos; y (c) datos que no están garantizados o no son
accesibles por la API. Los ejemplos de endpoints son orientativos y deben contrastarse con
la referencia de la versión elegida antes de codificarlos.


2. Resumen ejecutivo y conclusiones principales
Instagram es el canal prioritario para comentarios, DMs y respuestas a historias. Los
webhooks permiten recibir eventos y recuperar parte importante del contexto mediante
`media_id`, `comment_id` y, en ciertos anuncios, `ad_id`, `ad_title` y `original_media_id`. Sin
embargo, los webhooks de comentarios de Instagram no admiten Reels y no devuelven
`ad_id` cuando el medio se utiliza en anuncios dinámicos. [R3]
Instagram Messaging puede entregar mensajes de texto, medios, publicaciones
compartidas y adjuntos de tipo `ig_reel`/`reel`. Cuando el usuario responde a una historia de
la cuenta profesional, el payload puede incluir `reply_to.story.id` y `reply_to.story.url`. Esos
datos deben persistirse y resolverse pronto porque la historia es efímera. [R6]
Facebook Pages ofrece webhooks `feed` y `messages`, lectura de comentarios y acciones
de moderación. El acceso operativo depende del token de Página, los permisos y las tareas
asignadas a la persona o sistema en la Página. Page Public Content Access no debe
confundirse con acceso de moderación a una Página administrada. [R9, R10]
Messenger y la mensajería de Instagram tienen una ventana estándar de 24 horas para
enviar mensajes después de la interacción del usuario. No es correcto diseñar Messenger
como un canal sin límite temporal. Para anuncios Click-to-Instagram existe un control de hilo
específico que puede configurarse hasta 30 días; no equivale a una ampliación general de
la ventana para todos los DMs. [R12, R7]
WhatsApp Cloud API aporta webhooks para mensajes entrantes y estados de mensajes
salientes, medios, botones y listas interactivas. La ventana de atención al cliente es de 24
horas desde el último mensaje o llamada del usuario; fuera de ella se necesitan plantillas
aprobadas. La identificación debe admitir BSUID y no depender exclusivamente del número
telefónico. [R14, R15, R16]
Marketing API permite relacionar un anuncio con su creatividad y, para Facebook, con la
publicación efectiva asociada, incluso cuando es una publicación no publicada.
<PARSED TEXT FOR PAGE: 3 / 19>
`asset_feed_spec` permite inspeccionar activos de creatividades dinámicas, pero no
garantiza reconstruir exactamente la combinación que vio cada usuario. [R18]
Lead Ads ofrece webhook `leadgen` y recuperación del registro por `leadgen_id`, con
respuestas en `field_data`. La guía oficial documenta permisos específicos y una fórmula de
límites de llamadas basada en el volumen de leads de los últimos 90 días; esa referencia de
90 días no debe interpretarse como garantía de retención del lead durante ese plazo. [R19]
La arquitectura recomendada separa adaptadores por canal, normalización de eventos,
resolución de contexto, moderación, motor conversacional, derivación humana, auditoría y
observabilidad. El contexto se almacena con su procedencia y nivel de confianza; no se
debe completar con inferencias presentadas como datos de Meta.


Correcciones de precisión incorporadas en esta versión
Messenger no tiene mensajería ilimitada: se aplica la ventana estándar de 24 horas. La
documentación de Meta incluye tanto Páginas de Facebook como cuentas profesionales de
Instagram en esa regla. [R12]
La cifra de 90 días de Lead Ads aparece en la fórmula de rate limit por Página; no prueba
por sí sola una retención garantizada de 90 días. La recomendación operativa es recuperar
el lead inmediatamente al recibir el webhook. [R19]
Los comentarios en Reels no deben tratarse como un evento garantizado del webhook
`comments` de Instagram. La documentación de webhooks indica expresamente que Reels
no están soportados en esa superficie. En cambio, un Reel compartido por DM puede llegar
como adjunto `ig_reel` o `reel`. [R3, R6, R7]
Los anuncios dinámicos tienen una limitación concreta: el webhook de comentarios de
Instagram no devuelve el identificador del anuncio cuando el medio se utiliza en anuncios
dinámicos. La resolución por Marketing API no debe considerarse infalible. [R3]


3. Modelo de integración, versiones y autenticación

3.1. Graph API y versionado
Graph API es la interfaz central para leer y escribir objetos del grafo de Facebook;
Instagram Platform, Pages y otros productos se apoyan en ella o en extensiones
específicas. La documentación principal consultada indica `v27.0` como versión más
reciente y las referencias de Marketing API y Lead Ads ya muestran ejemplos `v27.0`. No
obstante, la tabla de versiones del changelog consultada lista `v26.0` como versión con
fecha de lanzamiento explícita más reciente. Esta diferencia documental debe verificarse en
Graph API Explorer y en el changelog vigente antes de fijar la versión de producción. [R1,
R2, R18, R19]
Recomendación: fijar explícitamente una versión por integración, no depender de una
versión implícita; registrar la fecha de adopción; probar cambios en un entorno de staging;
revisar cambios versionados y cambios fuera de ciclo; y mantener una tarea periódica de
actualización. No se debe actualizar de versión sin ejecutar pruebas de regresión de
webhooks, lectura de contexto, moderación y envío.
<PARSED TEXT FOR PAGE: 4 / 19>
3.2. Instagram Login frente a Facebook Login
Instagram Login (también presentado por Meta como la nueva API de Instagram con
Instagram Login) permite conectar una cuenta profesional de Instagram sin exigir que esté
vinculada a una Página de Facebook. Usa `graph.instagram.com` y permisos con prefijo
`instagram_business_`, entre ellos `instagram_business_basic`,
`instagram_business_manage_comments` e `instagram_business_manage_messages`.
Meta indica que, en este flujo, el envío de mensajes de Instagram ya no utiliza Messenger
API. [R8]
Facebook Login para la integración de Instagram sigue un modelo ligado a una Página de
Facebook y usa Graph API en `graph.facebook.com`, tokens y permisos de la familia
`instagram_*` junto con permisos de Página, según la operación. Entre los permisos que
aparecen en la documentación para estos escenarios están `instagram_basic`,
`instagram_manage_comments`, `instagram_manage_messages`, `pages_show_list`,
`pages_read_engagement` y `pages_manage_metadata`. La combinación exacta depende
del endpoint y del tipo de login. [R3, R6, R21]
Criterio de selección: si el alcance fuera exclusivamente Instagram, Instagram Login reduce
la dependencia de la Página. Si se necesita una integración conjunta con Facebook Pages y
Messenger, Facebook Login puede encajar mejor en el modelo de activos y tokens de
Página. No asumir que los permisos, hosts, identificadores ni endpoints son intercambiables
entre ambos modelos. La decisión debe tomarse después de probar los casos críticos con
una cuenta profesional real.


3.3. App Review, acceso avanzado, activos y roles
Para recibir webhooks de Instagram en producción, Meta exige que la app tenga los
productos y campos de webhook configurados, los permisos apropiados y el nivel de acceso
requerido. En aplicaciones empresariales, los webhooks de comentarios y otros campos
protegidos requieren Advanced Access y App Review; también importan la verificación del
negocio, la vinculación de la Página y la suscripción de la Página a la app. Una cuenta
privada propietaria del contenido puede impedir que se entregue el evento. [R3]
En Facebook Pages se necesita instalar la app en la Página y disponer de un token
solicitado por una persona con tareas adecuadas, por ejemplo `CREATE_CONTENT`,
`MANAGE` o `MODERATE`, según el endpoint. Para webhooks `feed` se documentan
`pages_manage_metadata` y `pages_show_list`; para mensajes de Messenger se necesita
`pages_messaging`. [R9]
Para Lead Ads hay controles adicionales de acceso a leads en Leads Access Manager y
permisos específicos. Si la app se crea o reclama bajo una empresa y se pretende que
otras empresas la usen, Meta distingue App Review de la verificación como Technology
Provider; no son el mismo proceso. Para un bot que opera solamente sobre activos propios
de FLACSO, debe evaluarse el modelo de acceso real sin asumir requisitos de proveedor
tecnológico que quizá no apliquen. [R19, R20]
<PARSED TEXT FOR PAGE: 5 / 19>
4. Capacidades por canal y superficie

4.1. Instagram: comentarios, menciones y publicaciones
Los webhooks de Instagram documentan los campos `comments`, `live_comments`,
`mentions` y `story_insights`. Para comentarios, el evento identifica el comentario y el medio
de la cuenta profesional de la app. En publicaciones promocionadas o publicaciones de
anuncios de Instagram, el objeto del medio puede incluir `ad_id`, `ad_title` y
`original_media_id`. En publicaciones utilizadas para anuncios dinámicos, Meta indica que
el `ad_id` no se devuelve. [R3]
Identificadores útiles: `comment_id` para consultar el comentario; `media_id` para recuperar
la publicación; y, cuando esté presente, `ad_id`/`original_media_id` para investigar el origen
publicitario o el post original. La notificación no debe tratarse como un objeto completo: el
texto, autor, timestamp y medio pueden requerir consulta posterior al endpoint del
comentario o del medio, con los campos disponibles para el tipo de contenido.
La referencia de Instagram Media documenta campos como `caption`, `media_type`,
`media_url`, `thumbnail_url`, `permalink`, `timestamp` y `owner`, con disponibilidad
dependiente del tipo de medio. Para carruseles puede ser necesario consultar los
elementos hijos. Las URLs de medios pueden ser temporales o estar sujetas a restricciones
de acceso; conviene copiar los metadatos relevantes y descargar/procesar el recurso solo si
los permisos y el caso de uso lo permiten. [R4]
Restricciones: no se reciben eventos de comentarios sobre contenido creado por cuentas
privadas; la documentación de Webhooks para Instagram declara que Reels no están
soportados para el webhook de comentarios; y los contadores de insights de historias
inferiores a cinco pueden llegar como `-1`. Los comentarios de publicaciones en vivo tienen
condiciones adicionales. [R3]


4.2. Instagram Messaging: mensajes privados y adjuntos
El webhook `messages` puede notificar mensajes de texto y medios (imagen, vídeo, archivo
y audio), publicaciones o medios compartidos, respuestas y menciones de historias,
respuestas rápidas, selecciones de botones o icebreakers y otros eventos de mensajería
documentados. Los adjuntos pueden incluir tipos `image`, `video`, `file`, `audio`, `share`,
`story_mention`, `ig_reel` o `reel`. Para un Reel compartido, la carga puede incluir URL,
título e identificador de vídeo. [R6, R7]
En una respuesta a una historia, el webhook puede incluir `message.reply_to.story.id` y
`message.reply_to.story.url`. En una mención de historia puede aparecer un adjunto
`story_mention`. Estos datos son la señal de contexto más importante para distinguir una
respuesta a historia de un DM genérico. La documentación también advierte que ciertos
mensajes con GIFs o stickers no generan notificación; no debe asumirse que todos los
formatos visuales de Instagram producirán un evento procesable. [R6]
El identificador del remitente suele ser un ID de usuario de Instagram con alcance de la
cuenta. El evento de mensaje tiene un identificador propio (`mid`) y puede incluir adjuntos;
el contenido completo del post compartido o del Reel no siempre está embebido en el
<PARSED TEXT FOR PAGE: 6 / 19>
webhook. Debe almacenarse el payload original y realizar consultas posteriores únicamente
cuando la API y los permisos lo permitan.
La documentación de Messenger Platform describe una ventana estándar de 24 horas
también para mensajes recibidos por una cuenta profesional de Instagram. Los anuncios
Click-to-Instagram tienen un mecanismo particular de control del hilo: 24 horas desde el
último mensaje del usuario por defecto, con posibilidad de configurar hasta 30 días
mediante `receiving_app_control_expiration`. Es una regla específica de ese flujo
publicitario, no una autorización general para enviar DMs fuera de ventana. [R12, R7]


4.3. Historias de Instagram
La API puede listar las historias activas de la cuenta profesional mediante el edge de Stories
y consultar campos del objeto de medio, según permisos y disponibilidad. Para respuestas a
historias, `reply_to.story` proporciona `id` y `url`; se recomienda persistir ambos junto al
mensaje y consultar los datos de la historia cuanto antes. La historia expira
aproximadamente a las 24 horas, por lo que no debe diseñarse un proceso que dependa de
recuperarla días después.
El webhook `story_insights` notifica métricas de interacción una hora después de que la
historia expire. Puede incluir impresiones, alcance, taps hacia adelante/atrás, salidas y
respuestas. Los recuentos inferiores a cinco se devuelven como `-1`, de modo que ese valor
no debe interpretarse como cero. [R3, R6]
Las historias de terceros que republicaron contenido no quedan disponibles como si fueran
historias propias de FLACSO. Si la cuenta de FLACSO es mencionada en una historia de
otra persona, puede llegar un evento de mención con un adjunto `story_mention`; eso no
concede acceso general al contenido de historias ajenas ni a todas sus métricas. La
disponibilidad exacta de la URL y el recurso multimedia debe validarse con un evento real.


4.4. Reels, compartidos y reposts
Deben separarse dos casos. Primero, comentarios sobre un Reel: la documentación de
Webhooks para Instagram indica que Reels no están soportados para el webhook de
comentarios; por tanto, no se debe prometer detección automática ni moderación inmediata
de esos comentarios mediante ese evento. Segundo, un usuario que comparte un Reel por
DM: Instagram Messaging documenta adjuntos `ig_reel`/`reel`, con datos como URL, título y
video ID. [R3, R6, R7]
Un contenido compartido por DM puede servir para responder a la pregunta del usuario,
pero no garantiza acceso a todas las variantes del contenido, a los comentarios del Reel ni
a datos internos de distribución. Un repost de terceros tampoco debe confundirse con una
publicación administrada por FLACSO.


4.5. Facebook Pages: publicaciones, comentarios y webhooks
El webhook de Página ofrece el campo `feed`, que notifica cambios en el feed
(publicaciones, reacciones, contenido compartido, etc.), y el campo `messages`, que notifica
mensajes recibidos por Messenger. La app debe estar instalada en la Página y esta no debe
tener desactivada la plataforma de aplicaciones. [R9]
<PARSED TEXT FOR PAGE: 7 / 19>
Para comentarios de publicaciones administradas, el endpoint de comentarios permite
leerlos y paginarlos, por ejemplo `GET /{post-id}/comments`. La lectura, respuesta y
moderación dependen de los permisos, del token de Página y de las tareas asignadas.
Page Public Content Access no equivale a acceso de administración: para obtener IDs y
actuar sobre comentarios de una Página, la app debe contar con acceso apropiado a esa
Página y no solamente con la capacidad de consultar contenido público. [R10, R11]
Para publicaciones promocionadas o no publicadas, Marketing API permite identificar la
publicación efectiva vinculada a la creatividad mediante `effective_object_story_id`. Ese ID
puede corresponder a un post orgánico o no publicado. Se puede consultar después el
objeto de publicación para recuperar su mensaje, enlace y adjuntos si los permisos lo
permiten. [R18]


4.6. Messenger
Messenger utiliza webhooks de Página para mensajes entrantes, postbacks, referrals y
otros eventos de mensajería. El identificador del usuario es un PSID (Page-Scoped ID) y el
mensaje puede contener texto, adjuntos o datos de una acción interactiva. La respuesta se
realiza mediante Send API con token de Página y permiso `pages_messaging`; la Página
debe tener instalada la app y suscripciones de webhook adecuadas. [R9, R12]
La ventana estándar es de 24 horas desde la última acción habilitante del usuario,
incluyendo un mensaje a la Página o el inicio de conversación desde determinados
anuncios Click-to-Messenger. Existen reglas y excepciones específicas de la plataforma,
pero no debe implementarse una política de mensajes proactivos sin revisar las reglas
vigentes y los permisos de mensajería. [R12]
Para derivación humana, Messenger dispone de mecanismos de handover y control de hilo.
Cuando se integren varias aplicaciones o agentes, el sistema debe conocer qué app posee
el hilo y evitar que bot y operador respondan en paralelo. La disponibilidad de un
mecanismo equivalente y sus campos concretos deben comprobarse por producto y modelo
de login.


4.7. WhatsApp Business Platform / Cloud API
Cloud API recibe eventos mediante el webhook `messages` del objeto
`whatsapp_business_account`. Un mensaje entrante puede contener `from`, `from_user_id`,
`id` (WAMID), `timestamp`, `type` y el objeto específico del tipo de mensaje. Los mensajes
salientes generan notificaciones `statuses` para estados como enviado, entregado, leído o
fallido. [R14]
La identidad debe modelarse con BSUID. Meta indica que `contacts.user_id` y
`messages.from_user_id` identifican al usuario; si una persona utiliza un nombre de usuario
y no tiene número disponible, `wa_id` y `from` pueden omitirse. Una integración basada
exclusivamente en teléfono no podrá procesar esos casos. Para responder a un usuario
identificado solo por BSUID, la API admite la propiedad `recipient` correspondiente. [R14,
R16]
Los tipos de mensaje incluyen texto, imagen, vídeo, audio, documento, ubicación y
respuestas interactivas. Una respuesta a botón o lista llega como `type: interactive`, con
`button_reply` o `list_reply` y sus IDs/títulos. Para medios, el webhook entrega un ID y
<PARSED TEXT FOR PAGE: 8 / 19>
metadatos; el recurso debe recuperarse mediante la API de medios, respetando los
permisos y la caducidad de la URL de descarga. [R14]
El envío se realiza mediante `POST /{phone-number-id}/messages`. La ventana de servicio
al cliente es de 24 horas desde que el usuario envía un mensaje o realiza una llamada, y se
reinicia con una nueva interacción. Dentro de la ventana se pueden enviar mensajes de
servicio sin plantilla; fuera de ella solo se pueden enviar plantillas preaprobadas. También se
requiere que el usuario haya dado opt-in para recibir mensajes del negocio. [R15]
En Click-to-WhatsApp Ads, el mensaje entrante puede incluir un objeto `referral` con
contexto del anuncio. Los webhooks de estado pueden incluir `conversation.id` y
`conversation.origin.type`. La aplicación debe conservar el referral original cuando exista,
pero no suponer que todos los mensajes contendrán el mismo nivel de contexto ni que
siempre aparecerán los IDs de campaña/anuncio. [R14, R15]
Meta documenta soluciones para usuarios de WhatsApp Business App que permiten utilizar
la aplicación y la API en determinados escenarios. La coexistencia no debe darse por
disponible para cualquier número, país, cuenta o modalidad de onboarding: validar
elegibilidad, requisitos de migración, funciones compatibles y comportamiento de historial
con el proveedor y la configuración real. [R13]
WhatsApp Business Management API puede ayudar a administrar activos de la cuenta;
Cloud API se ocupa del envío y recepción. Para un bot institucional, WhatsApp Flows puede
ser una opción posterior para formularios o procesos estructurados, pero no es requisito
para el primer lanzamiento. La calidad, los límites y los costos de mensajería dependen del
estado de la cuenta y de las políticas de Meta; deben supervisarse en WhatsApp Manager.
[R13, R15]


5. Meta Ads, Marketing API y Lead Ads

5.1. Marketing API: lectura de campañas, anuncios y creatividades
Marketing API permite consultar la cuenta publicitaria y sus objetos: campañas, conjuntos
de anuncios, anuncios y creatividades. Para el bot, el caso de uso recomendado es lectura
contextual: cuando llega un comentario o mensaje vinculado a un anuncio, consultar el
anuncio y su creatividad para identificar título, cuerpo, llamada a la acción, destino,
publicación asociada y activos disponibles.
En AdCreative, la documentación incluye campos como `body`, `call_to_action`,
`call_to_action_type`, `object_story_id`, `effective_object_story_id`,
`effective_instagram_media_id`, `object_story_spec`, `asset_feed_spec` y `thumbnail_url`.
La disponibilidad depende del tipo de anuncio, ubicación y permisos. [R18]
Para Facebook, `effective_object_story_id` identifica el post de Página utilizado por el
anuncio, tanto si es orgánico como no publicado. En creatividades generadas mediante
`object_story_spec`, `object_story_id` puede ser nulo mientras que
`effective_object_story_id` identifica la publicación efectiva. `asset_feed_spec` contiene los
activos de una creatividad dinámica y sus posibles variaciones. [R18]
En Instagram, `effective_instagram_media_id` puede identificar un medio de Instagram
asociado a la creatividad. Si el webhook de comentario ya trae `media_id` y
<PARSED TEXT FOR PAGE: 9 / 19>
`original_media_id`, conviene resolver primero ese camino; consultar Marketing API debe
ser una segunda etapa, no una dependencia obligatoria para cada comentario.
Una creatividad dinámica puede contener varios textos, imágenes, vídeos u otros activos.
La API permite inspeccionar el conjunto de activos, pero no garantiza que el bot pueda
reconstruir con certeza qué combinación exacta se mostró a una persona en una impresión
concreta. Si la combinación exacta importa para la respuesta, tratar el contexto como parcial
y solicitar revisión humana o evidencia adicional.
Ejemplos orientativos de consultas: `GET /act_{ad-account-id}/campaigns`, `GET /act_{ad-
account-id}/adsets`, `GET /act_{ad-account-id}/ads`, `GET /{ad-id}?
fields=campaign_id,adset_id,creative` y `GET /{creative-id}?
fields=body,call_to_action_type,effective_object_story_id,effective_instagram_media_id,obje
ct_story_spec,asset_feed_spec,thumbnail_url`. Los campos concretos deben confirmarse
en la referencia vigente y probarse con IDs reales.


5.2. Lead Ads: webhook y recuperación de datos
Cuando se completa un formulario Instant Form, el webhook de Página recibe `field:
leadgen` y puede incluir `leadgen_id`, `page_id`, `form_id`, `adgroup_id`, `ad_id` y
`created_time`. Con `leadgen_id` se consulta el registro y se recupera `field_data`, que
contiene pares de nombre de campo y valores. También puede hacerse lectura masiva
desde `/{AD_ID}/leads` o `/{FORM_ID}/leads`. [R19]
La guía oficial de Meta detalla los permisos y roles. Para leer campos específicos del
anuncio se documentan un token de Página o usuario solicitado por una persona con
capacidad de anunciar en la cuenta y en la Página, `ads_management`,
`pages_read_engagement`, `pages_show_list` y, si se usan webhooks,
`pages_manage_metadata`. Para recuperar todos los datos del lead y los datos a nivel de
anuncio, se documentan `ads_management`, `leads_retrieval`, `pages_show_list`,
`pages_read_engagement` y `pages_manage_ads`. El acceso también depende de la
configuración de Leads Access Manager. [R19]
El límite de llamadas documentado es 200 × 24 × la cantidad de leads creados en los
últimos 90 días por Página, dentro de un período de 24 horas. Esta fórmula describe el rate
limit; no debe convertirse en una promesa de retención o disponibilidad de los datos por 90
días. La recomendación es recuperar el lead inmediatamente al recibir el webhook, validar
el resultado y almacenar solo los datos necesarios conforme a la política institucional. [R19]
No existe una asociación universal y automática entre un lead de Instant Form y una
conversación previa de Instagram, Messenger o WhatsApp. Los IDs de lead, formulario,
anuncio y Página permiten relacionar el origen publicitario. El vínculo con una conversación
requiere una señal explícita compartida (por ejemplo, referral de Click-to-Messenger,
identificador entregado por el usuario o dato de contacto con base legítima). No se debe
unir registros solo por similitud de nombre.
Meta documenta flujos específicos para Click-to-Messenger y Lead Gen Ads que pueden
enviar un referral webhook o un evento `lead_submitted` dentro de la conversación. Esa
posibilidad corresponde a esa modalidad publicitaria; no se extiende automáticamente a
todos los formularios de Meta ni a todos los DMs. [R7]
<PARSED TEXT FOR PAGE: 10 / 19>
5.3. Alcance de Ads para el bot
La recomendación es limitar el uso de Marketing API a lectura de contexto, identificación de
publicación/creatividad y diagnóstico. No se recomienda habilitar `ads_management` para
crear, modificar o pausar campañas si el bot no tiene ese cometido. Tampoco se
recomienda implementar seguimiento de conversiones web dentro del bot: esa
responsabilidad debe permanecer en el sitio, analítica y sistemas de medición
correspondientes.


6. Moderación y acciones disponibles

6.1. Comentarios de Instagram
La API de comentarios de Instagram documenta lectura, ocultamiento/visibilidad y
eliminación. Para ocultar o mostrar se utiliza `POST /{ig-comment-id}` con `hide=true` o
`hide=false`; para borrar, `DELETE /{ig-comment-id}`. El objeto incluye el campo `hidden`.
Hay limitaciones: no se puede ocultar un comentario creado por el propietario del medio, y
las acciones requieren el permiso de comentarios y un token válido del activo. [R5]


6.2. Comentarios de Facebook Pages
Para comentarios de Página, el campo `is_hidden` permite ocultar o mostrar mediante
`POST /{comment-id}?is_hidden=true` o `false`; la eliminación se realiza con `DELETE /
{comment-id}`. La referencia de Comment indica que `is_hidden` solo aplica a comentarios
de Página. Responder a un comentario puede hacerse publicando una respuesta sobre el
objeto comentario, sujeto a permisos de gestión y tareas de Página. [R10, R11]


6.3. Bloqueo y moderación de conversaciones
Facebook Pages dispone de un edge de usuarios bloqueados de la Página para impedir
interacciones, sujeto a permisos y tareas. Instagram cuenta con una API de moderación de
conversaciones que permite bloquear/desbloquear usuarios y mover conversaciones a
spam en la bandeja de Meta Business Suite. Esta API de conversaciones no debe
confundirse con la moderación de comentarios: no sustituye `hide`/`delete` en comentarios y
no significa que exista un bloqueo universal de usuarios para todos los espacios de
Instagram. [R22, R7]
La política de FLACSO debe distinguir entre ocultar, eliminar, responder públicamente,
responder por privado, bloquear y derivar a una persona. Ocultar suele ser reversible y
preserva mejor la trazabilidad; eliminar es destructivo. Las reglas automáticas deben tener
umbrales, registro de motivo y revisión humana para casos ambiguos o sensibles.


7. Matriz consolidada de capacidades
La matriz resume qué llega por webhook, qué puede resolverse después y cuáles son los
límites principales. “Alta” significa que el evento trae un identificador directo y estable del
objeto de origen; no significa que todos los campos del contenido estén en el webhook.
<PARSED TEXT FOR PAGE: 11 / 19>
“Media” indica que depende de consultas adicionales, permisos o de que Meta entregue
campos opcionales. “Baja” indica que no debe automatizarse sin evidencia adicional.


Instagram: comentario en publicación o post promocionado
Evento/webhook: `comments`. IDs: `comment_id`, `media_id`; en posts promocionados/
anuncios, pueden aparecer `ad_id`, `ad_title`, `original_media_id`. Consulta: comentario y
media en Instagram Graph API; Marketing API si se requiere ampliar contexto de anuncio.
Contenido: texto del comentario, autor y datos del medio mediante consulta; caption, media
URL, permalink, tipo y timestamp según disponibilidad. Acciones: responder, ocultar/
mostrar, eliminar. Permisos: `instagram_manage_comments` y permisos de Página según
login; Advanced Access/App Review. Límites: cuentas privadas no entregan evento; Reels
no soportados; anuncios dinámicos no devuelven `ad_id`. Confiabilidad: alta para post y
comentario; media para atribución publicitaria.


Instagram: DM, contenido compartido y Reel adjunto
Evento/webhook: `messages` y eventos auxiliares de mensajería. IDs: remitente, `mid`,
identificadores del adjunto; un Reel puede traer URL/título/video ID. Consulta: conversación
y objeto de media cuando el endpoint lo permita. Contenido: texto y metadatos de adjuntos;
no asumir que el contenido completo está embebido. Acciones: responder, enviar contenido
compatible y derivar según control de hilo. Permisos: `instagram_manage_messages` y
permiso básico correspondiente al tipo de login. Límites: ventana estándar de 24 horas;
algunos GIFs/stickers no notifican; handoff y ownership deben validarse. Confiabilidad: alta
para el mensaje; media para resolver el objeto compartido.


Instagram: respuesta o mención de historia
Evento/webhook: `messages` con `reply_to.story` o adjunto `story_mention`; `story_insights`
llega después de expirar. IDs: `story.id`, URL de CDN, ID del mensaje. Consulta: historias
activas del perfil y objeto media. Contenido: imagen/vídeo y metadatos mientras el objeto
esté disponible; métricas posteriores de la historia. Acciones: responder por DM y registrar
el origen. Permisos: mensajería, acceso básico e insights según operación. Límites:
caducidad aproximada de 24 horas; historias de terceros no son recuperables en general;
métricas menores a cinco pueden ser `-1`. Confiabilidad: alta para el vínculo de una
respuesta a historia propia; baja para contexto de historias de terceros.


Facebook Pages: publicación y comentario
Evento/webhook: `feed`. IDs: Page ID, post ID, comment ID cuando el evento y los permisos
los exponen. Consulta: `/{post-id}/comments` y objeto post. Contenido: mensaje, enlace,
adjuntos y comentarios disponibles para la Página. Acciones: responder, ocultar/mostrar,
eliminar, bloquear usuario según endpoint. Permisos: `pages_manage_metadata`,
`pages_show_list`, `pages_read_engagement` y permisos de gestión de comentarios
aplicables; token de Página y tarea `MODERATE`/`CREATE_CONTENT` según operación.
Límites: Page Public Content Access no otorga automáticamente control sobre una Página
ajena. Confiabilidad: alta en activos administrados con permisos.
<PARSED TEXT FOR PAGE: 12 / 19>
Messenger: mensaje privado
Evento/webhook: `messages`, postbacks, referrals y estados. IDs: PSID, `mid`, ID de
conversación cuando esté disponible. Consulta: conversación y adjuntos según permisos.
Contenido: texto, adjuntos, postback y referral. Acciones: responder por Send API y derivar
mediante protocolo de handover/control de hilo. Permisos: `pages_messaging`, permisos de
Página, app instalada. Límites: ventana estándar de 24 horas; aplicar excepciones solo si la
política y el caso están documentados. Confiabilidad: alta para el mensaje; media para
atribución publicitaria si no llega referral.


WhatsApp: mensaje entrante y estado
Evento/webhook: `messages` y `statuses`. IDs: WAMID, `phone_number_id`, BSUID
(`from_user_id`/`user_id`); número puede faltar. Consulta: media por ID y metadatos de
cuenta. Contenido: texto, media e interacciones; referral de anuncio si viene en el payload.
Acciones: responder por `/{phone-number-id}/messages`, enviar plantillas e interactivos,
registrar estados. Permisos: `whatsapp_business_messaging` y
`whatsapp_business_management` según operación. Límites: ventana de 24 horas, opt-in,
plantillas fuera de ventana, calidad y límites de cuenta. Confiabilidad: alta para el mensaje;
media para el origen del anuncio.


Meta Ads: anuncio y creatividad
Evento/webhook: no existe un webhook universal de comentarios de anuncios que sustituya
a los webhooks del canal; el contexto puede llegar desde Instagram, Facebook o WhatsApp.
IDs: ad ID, creative ID, Page post ID o Instagram media ID si están disponibles. Consulta:
Marketing API para Campaign, AdSet, Ad y AdCreative. Contenido: body, CTA, object story,
assets y variantes según campos y tipo de creatividad. Acciones: lectura contextual; no se
recomienda modificar campañas desde el bot. Permisos: `ads_read` o permisos más
amplios según endpoint; Lead Ads tiene requisitos adicionales. Límites: creatividades
dinámicas y variantes no siempre identifican la combinación mostrada. Confiabilidad: media;
alta solo cuando existe una relación explícita y consultable.


Lead Ads: formulario instantáneo
Evento/webhook: Página `leadgen`. IDs: `leadgen_id`, `page_id`, `form_id`, `adgroup_id`,
`ad_id`, `created_time`. Consulta: `/{leadgen_id}`, `/{AD_ID}/leads` o `/{FORM_ID}/leads`.
Contenido: `field_data` con campos y respuestas; ad/form metadata si los permisos lo
permiten. Acciones: persistir el lead, validarlo y derivarlo a CRM/área responsable; no iniciar
contacto fuera de las reglas del canal. Permisos: `leads_retrieval`, `ads_management`,
`pages_show_list`, `pages_read_engagement`, `pages_manage_ads`;
`pages_manage_metadata` para webhooks. Límites: Leads Access Manager, permisos de
anunciante, paginación y rate limit. Confiabilidad: alta para el lead recibido; baja para
asociarlo a un chat no relacionado explícitamente.
<PARSED TEXT FOR PAGE: 13 / 19>
8. Resolución de contexto y confiabilidad
El sistema debe guardar por separado el evento original, la referencia del objeto y el
resultado de cada consulta posterior. El webhook es la evidencia de que ocurrió la
interacción; la consulta de Graph API es una ampliación de contexto; Marketing API es una
tercera fuente de atribución publicitaria. Ninguna de ellas debe sobrescribir el payload
original.
Nivel A — contexto directo: el webhook trae el ID del comentario, mensaje, medio, historia,
lead o adjunto. Se puede responder usando ese contexto después de verificar el acceso y la
vigencia del objeto.
Nivel B — contexto recuperado: el webhook trae un ID y una consulta posterior devuelve
caption, permalink, contenido del post, creative o lead data. Guardar qué endpoint y versión
produjeron el dato.
Nivel C — contexto parcial: falta `ad_id`, la creatividad es dinámica, la URL expiró o el
objeto compartido no puede consultarse. Responder solo con lo que se sabe o pedir
aclaración.
Nivel D — no disponible: comentario en superficie no soportada, contenido de tercero sin
autorización, historia expirada o identificador no recuperable. No inventar el post de origen;
derivar a humano si el contexto es necesario.
Casos especialmente relevantes: (1) comentario en post promocionado de Instagram:
buena señal de origen cuando llegan `ad_id` y `original_media_id`; (2) comentario en
anuncio dinámico: no asumir `ad_id`; (3) respuesta a historia propia: `reply_to.story` es una
referencia valiosa, pero efímera; (4) historia de tercero: solo tratar la mención recibida, no
intentar extraer toda la historia; (5) Reel compartido por DM: el adjunto puede aportar URL/
título/video ID, pero no implica soporte de comentarios; (6) Click-to-WhatsApp: conservar
`referral` si está presente; (7) Lead Ads: el lead se vincula al formulario/anuncio, no a
cualquier conversación anterior.


9. Arquitectura recomendada
La arquitectura debe ser multicanal, orientada a eventos y desacoplada de las
particularidades de cada API. Cada adaptador conserva el payload nativo y produce un
evento normalizado, sin eliminar los IDs propios del canal.
Adaptadores por canal: Instagram Webhooks, Facebook Page Webhooks/Messenger,
WhatsApp Cloud API y consumidores de Marketing API/Lead Ads. Cada adaptador valida la
firma del webhook, autentica el origen, responde rápidamente al callback y entrega el
evento a una cola.
Ingesta e idempotencia: guardar payload bruto, timestamp, app, cuenta/activo, tipo de
evento e identificador idempotente. Deduplicar por IDs nativos y huella del evento; soportar
reintentos y eventos duplicados o fuera de orden.
Normalización: convertir eventos en un esquema interno común con `channel`, `surface`,
`event_type`, `actor_id`, `conversation_id`, `message_id`, `comment_id`, `media_id`,
`story_id`, `ad_id`, `lead_id`, `text`, `attachments`, `occurred_at` y `raw_payload_ref`. Los
campos ausentes deben quedar nulos, no inferirse.
<PARSED TEXT FOR PAGE: 14 / 19>
Resolución de contexto: consultar APIs posteriores solo cuando la respuesta lo requiera.
Aplicar caché por media/post/creative, TTL por tipo de objeto y manejo de expiración.
Registrar `source_api`, versión, campos recuperados, error y nivel de confianza.
Repositorio de contenido: conservar metadatos mínimos de publicaciones, historias,
creatividades y formularios, con origen, fecha de consulta y política de retención. Separar
contenido público institucional de datos personales recibidos en DMs y formularios.
Moderación independiente: evaluar texto, adjuntos y contexto antes de responder. La
decisión debe producir una acción tipada (`reply`, `hide`, `delete`, `block`, `spam`,
`human_review`, `ignore`) y un motivo auditable. Evitar acciones irreversibles automáticas
con baja confianza.
Motor conversacional: recibir evento normalizado y contexto verificado, aplicar reglas
institucionales, consultar fuentes autorizadas y generar respuesta. Respetar ventanas de
mensajería, plantillas, opt-in y políticas de cada canal.
Derivación humana: disponer de cola, estado de conversación, responsable y bloqueo
temporal de respuestas automáticas. Cuando exista handover/control de hilo nativo, usarlo;
en otros canales, controlar la exclusión mutua desde el propio sistema.
Auditoría y observabilidad: registrar decisiones, respuesta enviada, endpoint usado, status
code, request ID, latencia, reintentos, consumo de límites y fallos de token. Incorporar
alertas por caída de webhook, expiración de tokens, aumento de errores y backlog.
Seguridad y privacidad: almacenar tokens en un gestor de secretos, limitar scopes, cifrar
datos sensibles, aplicar retención definida por FLACSO y controlar acceso a leads y
conversaciones. No guardar campos de formularios que no sean necesarios para el
propósito institucional.


10. Flujos y árboles de decisión

10.1. Ingesta y resolución de contexto
flowchart TD

  A[Webhook entrante] --> B{Firma y origen válidos?}

  B -- No --> C[Rechazar y registrar incidente]

  B -- Sí --> D[Persistir payload bruto]

  D --> E{Evento duplicado?}

  E -- Sí --> F[Responder ACK sin reprocesar]

  E -- No --> G[Normalizar evento]

  G --> H{Familia de evento}

  H -- Comentario --> I[Resolver comment_id y media_id]

  H -- DM --> J[Resolver remitente, hilo y adjuntos]

  H -- Historia --> K[Guardar story.id y URL de inmediato]

  H -- Leadgen --> L[Recuperar lead por leadgen_id]

  H -- WhatsApp --> M[Resolver BSUID, media y referral]

  I --> N{Contexto suficiente?}

  J --> N
<PARSED TEXT FOR PAGE: 15 / 19>
 K --> N

 L --> N

 M --> N

 N -- Sí --> O[Aplicar política de respuesta]

 N -- Parcial --> P[Enriquecer con Graph/Marketing API]

 N -- No --> Q[Preguntar o derivar a humano]

 P --> O



10.2. Moderación y respuesta
flowchart TD

 A[Evento normalizado] --> B[Evaluar reglas y contenido]

 B --> C{Riesgo claro y acción reversible?}

 C -- Sí --> D[Ocultar o enviar a spam]

 C -- No --> E{Incumplimiento grave confirmado?}

 E -- Sí --> F[Revisión humana antes de borrar o bloquear]

 E -- No --> G{Consulta respondible?}

 G -- Sí --> H{Ventana de mensajería abierta?}

 H -- Sí --> I[Responder en el canal]

 H -- No --> J{Plantilla permitida y opt-in?}

 J -- Sí --> K[Enviar plantilla aprobada]

 J -- No --> L[No enviar; esperar nueva interacción]

 G -- No --> M[Derivar a operador]

 D --> N[Auditar acción y resultado]

 F --> N

 I --> N

 K --> N

 L --> N

 M --> N



10.3. Secuencia de resolución de un comentario promocionado
sequenceDiagram

 participant Meta as Meta Webhooks

 participant In as Ingesta

 participant Ctx as Context Resolver

 participant Ads as Marketing API

 participant Mod as Moderación

 participant Bot as Motor conversacional

 Meta->>In: comments (comment_id, media_id, ad_id opcional)

 In->>In: Persistir y deduplicar

 In->>Ctx: Evento normalizado
<PARSED TEXT FOR PAGE: 16 / 19>
  Ctx->>Meta: Consultar comentario y media

  Meta-->>Ctx: Texto, autor, caption y permalink disponibles

  opt ad_id presente y se necesita contexto

    Ctx->>Ads: Consultar Ad y AdCreative

    Ads-->>Ctx: Campaña, CTA, creative y activos disponibles

  end

  Ctx->>Mod: Contexto + comentario

  Mod-->>Bot: Decisión de moderación

  Bot->>Meta: Responder u ocultar según permisos

  Meta-->>In: Resultado / error de API

  In->>In: Auditoría y métricas



11. Recomendaciones priorizadas para FLACSO

Imprescindible — primera etapa
Implementar y probar webhooks de Instagram para comentarios y mensajes, con permisos y
acceso avanzado aprobados. Persistir siempre `comment_id`, `media_id`, `mid`, story
context y adjuntos originales.
Implementar moderación de comentarios de Instagram y Facebook con acciones separadas
para ocultar, mostrar, responder y eliminar. Mantener registro de motivo y autor de la acción.
Integrar Facebook Page Webhooks y Messenger si la Página forma parte del canal
institucional. Aplicar la ventana de 24 horas y el control de hilo.
Diseñar un esquema normalizado común, cola de eventos, idempotencia, repositorio de
contexto y auditoría antes de añadir más canales.
Crear un panel de derivación humana con control de exclusión mutua entre bot y operador.


Recomendable — segunda etapa
Incorporar Marketing API en modo lectura para recuperar el objeto de publicación y la
creatividad de anuncios cuando el webhook entregue una referencia útil o la atención lo
requiera.
Incorporar Lead Ads solo si FLACSO necesita automatizar la recepción y distribución de
formularios. Recuperar cada lead inmediatamente, controlar Leads Access Manager y
minimizar datos personales.
Preparar WhatsApp Cloud API como canal independiente, con BSUID, plantillas aprobadas,
opt-in, estados de entrega, manejo de medios y ventana de 24 horas. Validar coexistencia
antes de elegir una estrategia de migración de número.


Opcional o no viable como promesa funcional
No prometer detección por webhook de comentarios de Reels de Instagram.
No prometer recuperar historias de terceros o publicaciones privadas que no administra
FLACSO.
<PARSED TEXT FOR PAGE: 17 / 19>
No prometer atribución exacta de todos los anuncios dinámicos o reconstrucción de la
variante creativa mostrada a cada persona.
No asumir que un lead de formulario se puede vincular automáticamente con cualquier
conversación de Instagram, Messenger o WhatsApp.
No asumir mensajería ilimitada fuera de la ventana de 24 horas en Messenger, Instagram o
WhatsApp.
No ampliar el bot a administrar conversiones web o campañas publicitarias salvo que exista
un requerimiento y autorización separados.


12. Plan de validación y checklist de implementación

Fase 0 — configuración y acceso
Confirmar propietario de la app, negocio, cuentas de Instagram, Páginas, cuenta
publicitaria, WABA y números de teléfono.
Decidir Instagram Login, Facebook Login o ambos; registrar host, permisos, tipo de token y
activos asociados por flujo.
Completar verificación del negocio, App Review y Advanced Access para cada permiso que
lo requiera. Confirmar tareas de Página y acceso a leads.
Configurar webhook endpoint, verificación, suscripciones por objeto/campo e instalación de
la app en cada Página y cuenta.
Crear almacenamiento de secretos y procedimiento de renovación/revocación de tokens.


Fase 1 — pruebas funcionales con cuentas reales de prueba
Instagram: comentario orgánico, comentario en post promocionado, comentario en anuncio
dinámico, mención en comentario, DM de texto, imagen, post compartido, Reel compartido,
respuesta a historia propia y mención en historia de tercero.
Instagram: comprobar qué eventos no llegan, qué IDs aparecen, diferencias entre Instagram
Login y Facebook Login, permisos de lectura y respuesta, ocultar/mostrar y borrar
comentario.
Facebook: publicación nueva, comentario, respuesta pública, ocultar/mostrar, eliminación,
bloqueo, mensaje entrante, postback, referral y handoff.
WhatsApp: texto, imagen, vídeo, audio, documento, ubicación, botón, lista, mensaje desde
Click-to-WhatsApp, estados enviado/entregado/leído/fallido y respuesta dentro/fuera de
ventana.
Lead Ads: completar un Instant Form, recibir `leadgen`, consultar `leadgen_id`, recuperar
`field_data`, probar permisos de acceso y verificar casos sin `ad_id`.


Fase 2 — pruebas no funcionales y aceptación
Probar duplicados, retrasos, eventos fuera de orden, reintentos, pérdida temporal de
conectividad, expiración de tokens y respuestas 4xx/5xx.
Medir latencia desde webhook hasta respuesta, tasa de errores, backlog, rate limits y
recuperación de contexto.
<PARSED TEXT FOR PAGE: 18 / 19>
Verificar que el bot no envíe fuera de ventana, no responda durante un handoff humano y no
ejecute moderación destructiva sin política y auditoría.
Aprobar retención, acceso, exportación y eliminación de datos personales de mensajes y
formularios conforme a las políticas institucionales.


13. Incertidumbres, riesgos y aspectos no garantizados
La disponibilidad real depende de la app y los activos de FLACSO: permisos aprobados,
Advanced Access, modo Live, verificación del negocio, roles/tareas, suscripciones y tokens.
La documentación pública no permite confirmar por sí sola el estado de la app concreta.
La diferencia de versión entre la página principal que indica `v27.0` y la tabla de versiones
del changelog que lista `v26.0` como último lanzamiento fechado debe resolverse antes de
fijar la versión productiva.
Los payloads reales pueden variar por tipo de login, cuenta, placement, anuncio, tipo de
medio y versión. Cada ejemplo debe compararse con una captura real del webhook.
El contexto de anuncios dinámicos puede ser incompleto. No asumir que un `ad_id` estará
presente en todos los comentarios ni que `asset_feed_spec` identifica la variante exacta
que vio una persona.
Las URLs de medios e historias pueden ser efímeras. Guardar metadatos e IDs y recuperar
el contenido dentro del período permitido; no depender de una URL CDN como identificador
permanente.
Los límites de llamadas, mensajes, calidad y ventanas cambian por producto y cuenta. No
aplicar un único límite global; leer los límites de cada API y registrar respuestas de uso.
Coexistencia de WhatsApp Business App y Cloud API requiere confirmar elegibilidad y
condiciones para el número concreto.
Las políticas de Meta, las reglas de privacidad y las obligaciones locales sobre datos
personales deben revisarse antes de producción; el acceso técnico no sustituye la base
jurídica ni el consentimiento aplicable.


14. Referencias oficiales de Meta
Las siguientes referencias son documentación oficial de Meta for Developers. Los códigos
R1–R22 utilizados en el texto permiten ubicar la fuente correspondiente. Consultar siempre
el changelog y la referencia del endpoint en la versión efectiva de la app.
[R1] Graph API — documentación general
[R2] Graph API y Marketing API — versiones y changelog
[R3] Webhooks para Instagram — campos, requisitos y limitaciones
[R4] Instagram Media — referencia de campos del medio
[R5] Instagram Comment — referencia, ocultamiento y eliminación
[R6] Instagram Messaging — webhooks y payloads
[R7] Instagram Messaging — changelog y novedades de la plataforma
[R8] Instagram API — changelog de Instagram Login
[R9] Webhooks para Facebook Pages
[R10] Object Comments — comentarios en objetos y publicaciones
[R11] Comment — referencia del objeto comentario
<PARSED TEXT FOR PAGE: 19 / 19>
[R12] Messenger Platform — Send API y ventana estándar de mensajería
[R13] WhatsApp Business Platform — documentación general y Cloud API
[R14] WhatsApp — referencia del webhook messages e identificadores BSUID
[R15] WhatsApp — envío de mensajes y ventana de servicio al cliente
[R16] WhatsApp — Business-Scoped User IDs (BSUID)
[R18] Marketing API — AdCreative
[R19] Marketing API — recuperación de leads de Lead Ads
[R20] Meta — Technology Providers y permisos sujetos a verificación
[R21] Meta — instalación de apps y generación de tokens para system users
[R22] Graph API — Página: usuarios bloqueados


Nota final
Este documento es una base técnica para decisiones de arquitectura y planificación de
pruebas. Antes de implementar, confirmar cada permiso, campo, endpoint, límite y política
en la documentación vigente y en la app real de FLACSO. Los puntos marcados como
dependientes de permisos o de validación no deben tratarse como capacidades ya
habilitadas.