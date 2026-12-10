# Referencia: extracción textual del PDF original

<PARSED TEXT FOR PAGE: 1 / 9>
            META GRAPH API Y MARKETING API
 Qué puede recuperar el bot de FLACSO sobre anuncios, publicaciones, historias, Reels y
 republicaciones


 El recorrido que queremos habilitar




                                                                 Comentario o mensaje




                                                                   Webhook de Meta




                                                                     Consultas API




               Contenido / anuncio                                 Contexto académico                                   Límites / faltantes




 Objetivo
 Determinar qué datos entrega Meta en el evento inicial, qué datos se pueden consultar después y qué información no está
 disponible o depende de permisos, tipo de cuenta y formato del contenido. Este documento sirve para diseñar el módulo de
 recuperación de contexto del bot; no supone que todas las capacidades estén habilitadas en la integración actual de FLACSO.


   Conclusión clave
   No alcanza con guardar el texto «Info» o «Precios». El sistema debe conservar el identificador del contenido que originó la
   interacción y, cuando sea posible, enriquecerlo con Graph API o Marketing API antes de decidir qué responder.



 Documentación oficial consultada el 10/12/2026. Las referencias actuales de Graph API muestran v27.0; la versión que usa el bot de FLACSO debe
 verificarse por separado.




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                                         Documentación consultada: 10/12/2026 · Página 1
<PARSED TEXT FOR PAGE: 2 / 9>
 1. Qué significa «contenido asociado»
 Cuando llega un comentario, Meta no necesariamente envía el texto completo de la publicación, su imagen o todos los datos del
 anuncio. El webhook identifica el comentario y el medio al que pertenece. Ese identificador permite consultar el objeto
 multimedia.

 A. Datos que puede traer el webhook de comentarios de Instagram
   Campo                       Qué representa                                            Uso para el bot

   id                          ID del comentario.                                        Recuperar y responder al comentario.

   text                        Texto escrito por la persona.                             Interpretar «Info», «Precios», etc.

   from.id / username          Identidad de Instagram en el ámbito de la integración.    Relacionar interacciones; no equivale a acceso a todos los
                                                                                         datos personales.

   media.id                    ID del contenido multimedia donde se comentó.             Consultar el contenido original.

   media_product_type          Tipo/superficie del medio, cuando está disponible.        Distinguir el formato del contenido.

   ad_id / ad_title            Referencia publicitaria, cuando Meta la devuelve.         Relacionar el comentario con un anuncio.

   original_media_id           Referencia al medio original en comentarios de            Vincular anuncio y publicación original cuando exista.
                               publicaciones promocionadas/anuncios.

   parent_id                   Comentario padre si es una respuesta a otro comentario.   Reconstruir el hilo.




 B. Consultar el objeto multimedia
 Con el ID de media, se consulta el objeto IG Media. Campos habituales: caption, media_type, media_url, thumbnail_url,
 permalink, timestamp, username y children (para los elementos de un carrusel).
  GET /{IG_MEDIA_ID}?fields=id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,username,children

 Qué significa «contenido asociado»: el objeto multimedia puede aportar el texto/caption, tipo de medio, URL de imagen o
 video, miniatura, enlace permanente, fecha, autor y elementos de un carrusel. La disponibilidad de caption y media_product_type
 cambia según la modalidad de API/login. [F1, F2]

 Precauciones: el webhook de comentarios en álbumes no incluye necesariamente el ID del álbum; Meta indica consultar el
 comentario y su campo media. Algunos campos, como permalink, no aplican a elementos hijos del carrusel. media_url puede
 faltar en ciertos videos con audio protegido/licenciado. [F1, F2]




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                                         Documentación consultada: 10/12/2026 · Página 2
<PARSED TEXT FOR PAGE: 3 / 9>
 2. Anuncios: cómo se recupera la información
 Para comentarios en anuncios de Instagram, la primera referencia puede ser ad_id. El webhook documenta ad_id, ad_title y
 original_media_id cuando el comentario ocurre en una publicación promocionada o publicación publicitaria. Para anuncios
 dinámicos, Meta advierte que el ad_id puede no devolverse. [F1]

 Recorrido de recuperación
 De la referencia publicitaria al contenido de la creatividad



                                                                 Webhook: ad_id




                                                                 Marketing API: Ad




                                                                    AdCreative




                IG Media, si hay ID                              Contexto académico                     Datos no disponibles


 A. Marketing API: consultar el anuncio
 El objeto Ad se consulta por ID y contiene la relación con su creatividad. Ejemplo conceptual:
  GET /{AD_ID}?fields=id,name,status,effective_status,adset_id,campaign_id,creative

 Esto permite recuperar datos del anuncio como nombre, estado, conjunto, campaña y referencia a la creatividad, si la cuenta y el
 token tienen acceso.

 B. Qué API y permisos hacen falta
 API: Meta Marketing API (sobre Graph API), en el host graph.facebook.com.
 Acceso: permiso de lectura de anuncios (habitualmente ads_read) y acceso del usuario/sistema a la cuenta publicitaria
 correspondiente. El acceso efectivo depende también del rol/tarea asignado en la cuenta. [F3, F4]

 Importante: tener el webhook de Instagram funcionando no significa que la aplicación tenga automáticamente acceso a
 Marketing API ni a todas las cuentas publicitarias.




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                            Documentación consultada: 10/12/2026 · Página 3
<PARSED TEXT FOR PAGE: 4 / 9>
 3. Anuncios: información de la creatividad
 Una vez obtenido el creative ID desde el objeto Ad, se consulta el objeto AdCreative. La creatividad contiene el material y la
 configuración usada por el anuncio.
  GET /{CREATIVE_ID}?fields=id,name,body,title,thumbnail_url,image_url,video_id,object_story_id,effective_object_story_id,
  effective_instagram_media_id,instagram_permalink_url,call_to_action_type,asset_feed_spec

 Campos relevantes
   Dato                        Campo                                         Qué permite saber

   Texto principal             body                                          Texto del anuncio. Meta indica que no está soportado para
                                                                             creatividades de video-post.

   Título                      title                                         Título de anuncios de enlace, cuando aplica.

   Imagen / miniatura          image_url / thumbnail_url                     Vista previa de la creatividad; no garantiza el archivo exacto
                                                                             servido en cada ubicación.

   Video                       video_id                                      Identificador del video usado por la creatividad.

   Post asociado               object_story_id / effective_object_story_id   Relaciona la creatividad con un post de Facebook; effective
                                                                             puede identificar también un post no publicado orgánicamente.

   Medio de Instagram          effective_instagram_media_id /                Permite enlazar con el medio de Instagram, si existe.
                               instagram_permalink_url

   Botón / CTA                 call_to_action_type                           Tipo de llamada a la acción del anuncio.

   Variantes dinámicas         asset_feed_spec                               Recursos alternativos de texto e imagen que Meta puede
                                                                             combinar para generar variantes.




 Qué no debemos inferir
 asset_feed_spec enumera recursos disponibles para generar variantes, pero no prueba qué combinación exacta vio una
 persona. Si el webhook no entrega ad_id para un anuncio dinámico, tampoco se garantiza recuperar la creatividad mediante la
 ruta Ad ID → AdCreative. [F1, F3]

 Relación con Graph API de Instagram
 Si la creatividad proporciona effective_instagram_media_id o una referencia de publicación, se puede intentar recuperar el objeto
 IG Media con la API de Instagram. No todos los anuncios tienen una publicación orgánica equivalente ni todos los campos están
 disponibles en todas las modalidades de login. [F2, F3]




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                                Documentación consultada: 10/12/2026 · Página 4
<PARSED TEXT FOR PAGE: 5 / 9>
 4. Historias: imagen, video y otros datos
 Hay dos fuentes distintas: el evento de respuesta a una historia en Mensajes y la consulta de las historias publicadas por la
 cuenta profesional.

 A. Respuesta del usuario a una historia
 El webhook de Instagram Messaging documenta reply_to.story con id y url; también puede incluir link_sticker_url. Esto permite
 conservar una referencia a la historia a la que respondió la persona. No significa que el evento contenga una copia completa de
 la historia. [F5]

 B. Consultar las historias de la cuenta
  GET /{IG_USER_ID}/stories?fields=id,media_type,media_url,thumbnail_url,timestamp,permalink

 La arista /stories devuelve objetos IG Media. Se pueden solicitar campos del objeto, sujetos a los permisos y modalidad de login.
 La documentación establece estas condiciones:

   Dato                        Disponibilidad / condición

   ID                          Identificador de la historia.

   Imagen                      media_url cuando Meta la devuelve.

   Video                       media_url puede omitirse si contiene audio protegido/licenciado, incluso si la cuenta es propietaria.

   Miniatura                   thumbnail_url para medios de video cuando está disponible.

   Tipo y fecha                media_type (IMAGE/VIDEO) y timestamp en UTC; media_product_type STORY está disponible según modalidad de API.

   Texto y enlace              caption/permalink dependen del tipo de objeto y modalidad de API; no asumir que siempre existen.




 Límites temporales y de contenido
 • Las historias solo están disponibles durante 24 horas en la arista /stories.
 • La arista no devuelve historias nuevas creadas cuando otra persona vuelve a compartir una historia.
 • Las historias de video en vivo no se incluyen en esa respuesta.
 • media_url puede faltar en videos con audio protegido/licenciado; debe tratarse como opcional. [F6, F7]

 Métricas de historias
 El webhook story_insights notifica una hora después de que expira la historia. Puede incluir impressions, reach, taps_forward,
 taps_back, exits y replies. Los recuentos menores a 5 se devuelven como -1. Son métricas, no una copia del contenido. [F1]




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                                            Documentación consultada: 10/12/2026 · Página 5
<PARSED TEXT FOR PAGE: 6 / 9>
 5. Reels: recuperar el contenido y atender comentarios
 Un Reel es un objeto IG Media de video. Puede consultarse como medio de la cuenta y tiene campos adicionales. Hay que
 separar la lectura del contenido de la recepción de comentarios.

 Consulta del medio
  GET /{IG_MEDIA_ID}?fields=id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,timestamp,media_aud
  io_type,is_shared_to_feed,reposts_count,shares_count

   Campo                       Qué aporta                                          Límite

   media_type                  VIDEO para el archivo audiovisual.                  No identifica por sí solo la superficie Reel.

   media_product_type          Puede identificar REELS, FEED, STORY o AD.          Disponible en Instagram API con Facebook Login; no en todas
                                                                                   las modalidades.

   caption                     Texto del Reel.                                     Disponibilidad según modalidad de API/login.

   media_url                   URL del video, cuando Meta la devuelve.             Puede omitirse por audio protegido/licenciado.

   thumbnail_url               Miniatura del video.                                Disponible para medios VIDEO.

   media_audio_type            MUSIC u ORIGINAL_SOUND.                             Solo para medios de video, como Reels.

   is_shared_to_feed           Indica si el Reel puede aparecer en Feed y Reels.   No garantiza dónde lo distribuirá el algoritmo.

   reposts_count /             Contadores de reposts y compartidos.                Facebook Login; medios de nivel superior; el propietario puede
   shares_count                                                                    ocultar métricas.




 Limitación crítica para comentarios
 La documentación de Instagram Webhooks indica expresamente que los Reels no están soportados por el webhook comments.
 Por tanto, no se debe asumir que el bot recibirá notificaciones en tiempo real de comentarios en Reels mediante esa suscripción.
 Esto no impide consultar el objeto Reel; la cobertura de lectura/moderación de comentarios debe verificarse como capacidad
 separada. [F1, F2]

 Reel compartido por mensaje privado
 Cuando alguien comparte un Reel por DM, el webhook de mensajes puede incluir un adjunto ig_reel. El changelog de Meta
 documenta title, url y video_id en ese adjunto. Es distinto de recibir un comentario en el Reel. [F5, F8]




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                                     Documentación consultada: 10/12/2026 · Página 6
<PARSED TEXT FOR PAGE: 7 / 9>
 6. Publicaciones republicadas o compartidas
 La palabra «repost» puede describir varias operaciones diferentes. La API no las representa de la misma manera.

 A. Repost nativo de un post o Reel en el perfil
 El objeto IG Media documenta reposts_count para medios FEED y REELS. Es un contador agregado. Está disponible en
 Instagram API con Facebook Login, solo para medios de nivel superior; el propietario puede ocultar las métricas y el campo
 puede no devolverse. [F2]

 Permite: conocer el número de reposts cuando el campo está disponible.
 No permite por sí solo: enumerar cada repost, identificar a cada cuenta que lo republicó ni recuperar el nuevo contenido creado
 por cada persona.

 B. Una persona comparte una historia de FLACSO en su propia historia
 La arista /{IG_USER_ID}/stories devuelve las historias de la cuenta consultada. Meta documenta que las historias nuevas
 creadas cuando alguien vuelve a compartir una historia no se incluyen. No se puede usar esa arista para recuperar las historias
 de terceros que hayan republicado una historia de FLACSO. [F6]

 C. Una persona comparte un post o Reel por mensaje privado
 Es un evento de mensajería, no un repost público. El webhook puede incluir adjuntos compartidos; para Reels, Meta documenta
 el tipo ig_reel con title, url y video_id. Para posts compartidos, pueden aparecer referencias como ig_post_media_id, según el
 payload. [F5, F8]

 D. Publicación colaborativa
 No es lo mismo que un repost. IG Media tiene una arista collaborators para consultar colaboradores en Instagram API con
 Facebook Login. No equivale a una lista de republicaciones. [F2]


   Situación                          Qué podemos saber                                         Qué no debemos asumir

   Repost nativo                      Contador reposts_count, si está disponible.               Quién lo republicó y el detalle de cada repost.

   Historia republicada por otra      La arista /stories no devuelve esa historia de tercero.   Recuperar su imagen o texto mediante la cuenta de
   cuenta                                                                                       FLACSO.

   Post/Reel compartido por DM        Referencia o adjunto compartido, según payload.           Acceso completo al objeto original en todos los casos.

   Colaboración                       Arista collaborators, con Facebook Login.                 Tratarlo como repost o como registro de todas las
                                                                                                redistribuciones.




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                                          Documentación consultada: 10/12/2026 · Página 7
<PARSED TEXT FOR PAGE: 8 / 9>
 7. Qué debería implementar el bot
 No conviene consultar todas las APIs para cada mensaje. Primero se procesa el webhook y, según los identificadores presentes,
 se ejecuta una estrategia de recuperación.

 Recuperación condicional según los datos del evento



                                                                  Webhook recibido




                                                                  Clasificar evento




                ad_id disponible                                  media_id disponible                        reply_to.story
                 Marketing API                                   Instagram Graph API                            ID / URL




                                                            Guardar contexto enriquecido




 Registro de contexto recomendado
 Por cada contenido recuperado, guardar como mínimo:
 • Plataforma y cuenta propietaria.
 • Tipo: publicación, anuncio, historia, Reel, carrusel o contenido compartido.
 • IDs de Meta: media_id, ad_id, creative_id, story_id y comment_id, cuando existan.
 • Caption/texto, permalink y referencias de imagen/video/miniatura, con fecha de captura y vigencia.
 • Oferta académica relacionada en WordPress, si se pudo identificar.
 • Fuente de cada dato: webhook, Graph API, Marketing API o dato institucional.
 • Estado: completo, parcial, no disponible, error o expirado.

 Validaciones antes de cerrar el diseño
 1. Identificar si la integración actual usa Instagram API con Facebook Login o Instagram Login: cambian el host y algunos
 campos.
 2. Confirmar versión de Graph API y permisos concedidos.
 3. Verificar acceso a la cuenta publicitaria y permiso ads_read para Marketing API.
 4. Confirmar los campos de webhook suscritos y aprobados.
 5. Probar ejemplos reales de publicación, anuncio, historia, Reel, carrusel y contenido compartido.
 6. Registrar errores de permisos, objetos no accesibles, historias expiradas y campos ausentes.


   Decisión de diseño
   El bot debe basarse en identificadores y contenido que Meta permita consultar. Si un dato no existe, no está autorizado o expiró,
   se registra como faltante; no se inventa ni se sustituye por una suposición.




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                             Documentación consultada: 10/12/2026 · Página 8
<PARSED TEXT FOR PAGE: 9 / 9>
 8. Fuentes oficiales de Meta
 Documentación oficial consultada el 10 de diciembre de 2026. La disponibilidad real debe verificarse contra la versión, modalidad
 de login, permisos y configuración de la aplicación de FLACSO.

 F1. Instagram Webhooks: configuración, campos comments/story_insights y limitaciones (incluye no soporte de Reels y
 falta de ad_id en anuncios dinámicos).
 https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-instagram


 F2. IG Media: campos, aristas, media_url, media_product_type, reposts_count, shares_count y collaborators.
 https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media


 F3. Marketing API — Ad Creative: campos y lectura de creatividad.
 https://developers.facebook.com/docs/marketing-api/reference/adcreative/


 F4. Marketing API — Ad: objeto, lectura por ID y relación creative.
 https://developers.facebook.com/docs/marketing-api/reference/ad-group/


 F5. Instagram Webhooks Reference: mensajes, attachments, reply_to.story, story.url y story.id.
 https://developers.facebook.com/docs/graph-api/webhooks/reference/instagram/


 F6. IG User Stories: /{ig-user-id}/stories, vigencia de 24 horas y limitaciones de republicaciones.
 https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/stories


 F7. IG Media: condiciones en las que media_url se omite, incluido audio protegido/licenciado.
 https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media


 F8. Instagram Messaging changelog: adjuntos ig_reel/reel con title, url y video_id.
 https://developers.facebook.com/documentation/business-messaging/instagram-messaging/changelog/


 F9. Meta Insights APIs: métricas de Instagram, Reels y Marketing API.
 https://developers.facebook.com/docs/insights/guides/



 Notas de interpretación
 • «Disponible» significa documentado por Meta, no necesariamente habilitado en la aplicación actual.
 • Los campos varían según modalidad de login, permisos, tipo de cuenta, propiedad del contenido, versión de API y configuración
 de privacidad.
 • Las URLs de medios pueden ser temporales o no estar disponibles en todos los casos; no deben ser la única copia del
 contexto.
 • Antes de implementar, confirmar las referencias con la versión de API que use FLACSO.




FLACSO Uruguay · Diseño del bot de Meta · Documento de trabajo                                          Documentación consultada: 10/12/2026 · Página 9