# Documentación integral del Bot Asistente IA — FLACSO Uruguay

**Versión:** 1.0\
**Fecha de corte:** 10 de diciembre de 2026\
**Estado:** consolidación funcional y técnica para análisis y diseño. No
constituye todavía una especificación de implementación aprobada.\
**Ámbito:** nuevo diseño multicanal del asistente institucional. El
sistema existente se considera una fuente de inventario y evidencia, no
una arquitectura que deba conservarse.

> **Criterio rector:** diseñar el sistema nuevo a partir de requisitos
> confirmados y capacidades verificables. No se deben trasladar
> automáticamente decisiones, limitaciones, comportamientos ni
> componentes de la implementación actual. La excepción funcional
> explícita es la moderación/censura obligatoria de comentarios, que
> debe seguir existiendo como capacidad del nuevo sistema.

------------------------------------------------------------------------

## Cómo leer este documento

Se utilizan cinco etiquetas para evitar que una capacidad técnica se
confunda con una decisión institucional:

-   **Decisión confirmada:** requisito o criterio expresado
    explícitamente en las discusiones del proyecto.
-   **Capacidad documentada:** comportamiento descrito por la
    documentación de Meta consultada al 10/12/2026; no implica que la
    aplicación de FLACSO tenga acceso efectivo.
-   **Propuesta de diseño:** solución conceptual recomendada para
    discutir y validar antes de implementar.
-   **Pendiente de validación:** dato que requiere comprobarse con la
    aplicación, los activos, permisos, payloads o responsables
    institucionales.
-   **Inventario histórico:** información sobre el sistema o repositorio
    existente. Sirve para conocer antecedentes, no impone continuidad.

Los identificadores `[S1]`--`[S6]` permiten rastrear los contenidos
hacia sus fuentes. Las referencias `[R1]`--`[R22]` y `[F1]`--`[F9]`
identifican documentación de Meta citada en los documentos fuente.

## Índice

1.  [Objetivo y alcance](#1-objetivo-y-alcance)
2.  [Principios y decisiones de
    diseño](#2-principios-y-decisiones-de-diseño)
3.  [Modelo conceptual de una
    interacción](#3-modelo-conceptual-de-una-interacción)
4.  [Inventario de mecanismos de
    entrada](#4-inventario-de-mecanismos-de-entrada)
5.  [Resolución de contexto y contenido
    asociado](#5-resolución-de-contexto-y-contenido-asociado)
6.  [Moderación y censura obligatoria de
    comentarios](#6-moderación-y-censura-obligatoria-de-comentarios)
7.  [Intención, diálogo y atención
    humana](#7-intención-diálogo-y-atención-humana)
8.  [Capacidades y límites de las APIs de
    Meta](#8-capacidades-y-límites-de-las-apis-de-meta)
9.  [Contrato común de eventos y
    datos](#9-contrato-común-de-eventos-y-datos)
10. [Arquitectura conceptual
    propuesta](#10-arquitectura-conceptual-propuesta)
11. [Diagramas: notación, niveles y
    herramientas](#11-diagramas-notación-niveles-y-herramientas)
12. [Seguridad, privacidad y
    operación](#12-seguridad-privacidad-y-operación)
13. [Plan de validación y evolución](#13-plan-de-validación-y-evolución)
14. [Contradicciones, decisiones abiertas y
    riesgos](#14-contradicciones-decisiones-abiertas-y-riesgos)
15. [Matriz de trazabilidad](#15-matriz-de-trazabilidad)
16. [Anexo A — inventario histórico del
    repositorio](#16-anexo-a--inventario-histórico-del-repositorio)
17. [Anexo B — referencias técnicas de
    Meta](#17-anexo-b--referencias-técnicas-de-meta)
18. [Anexo C — glosario](#18-anexo-c--glosario)

------------------------------------------------------------------------

# 1. Objetivo y alcance

El objetivo es diseñar un asistente institucional para FLACSO Uruguay
que atienda interacciones sociales originadas en contenidos
institucionales, comprenda la intención de la persona, recupere
información académica confiable y responda o derive la conversación
cuando corresponda.

El bot debe poder responder consultas breves y ambiguas ---por ejemplo,
«Info», «Precios», «Me interesa»--- sin perder la relación con la
publicación, el anuncio, la historia o el contenido compartido que
originó la interacción. No alcanza con guardar el texto del mensaje: el
sistema debe conservar las referencias de origen y recuperar contexto
cuando las APIs lo permitan.

## 1.1 Alcance funcional considerado

  -----------------------------------------------------------------------
  Área                    Alcance considerado     Estado de alcance
  ----------------------- ----------------------- -----------------------
  Instagram               Comentarios en          Prioritario
                          publicaciones,          
                          anuncios, mensajes      
                          privados, respuestas y  
                          menciones vinculadas a  
                          historias, contenido    
                          compartido por DM y     
                          Reels compartidos       

  Facebook Pages          Publicaciones,          Prioritario si la
                          comentarios,            Página integra el canal
                          respuestas, moderación  institucional
                          y mensajes de Messenger 

  Messenger               Mensajes entrantes,     Prioritario junto con
                          postbacks, referrals,   Facebook Pages
                          adjuntos y              
                          derivación/handover     

  WhatsApp Business       Mensajes, medios,       Diseñar como canal
  Platform                botones, listas,        futuro; no asumir
                          plantillas y contexto   lanzamiento inicial
                          de Click-to-WhatsApp    

  Meta Marketing API      Lectura de campañas,    Complementario; no es
                          conjuntos, anuncios y   un gestor de campañas
                          creatividades para      
                          recuperar contexto      
                          publicitario            

  Meta Lead Ads           Recepción y             Opcional/servicio
                          recuperación de         paralelo, sujeto a
                          formularios Instant     necesidad institucional
                          Form                    

  WordPress / datos       Fuente institucional    Fuente de conocimiento
  académicos              para identificar        a integrar; interfaz
                          posgrados, seminarios,  concreta pendiente
                          cohortes/ediciones y    
                          datos publicados        

  Atención humana         Revisión de casos       Requisito de diseño
                          dudosos, sensibles o no 
                          resolubles; control     
                          para que bot y operador 
                          no respondan en         
                          paralelo                

  Auditoría y métricas    Trazabilidad de         Requisito transversal
                          eventos, decisiones,    
                          consultas API,          
                          respuestas, errores y   
                          acciones de moderación  
  -----------------------------------------------------------------------

## 1.2 Fuera del objetivo principal

-   Convertir el bot en un administrador de campañas o anuncios.
-   Convertir la Marketing API en un motor de conversiones web.
-   Suponer que cada interacción social debe terminar en una captura de
    datos personales o un lead.
-   Prometer acceso a publicaciones privadas, historias de terceros o
    combinaciones exactas de anuncios dinámicos cuando Meta no lo
    garantiza.
-   Reproducir automáticamente toda la lógica del sistema actual.

La Marketing API se plantea principalmente como una fuente contextual:
ayudar a reconocer qué anuncio o creatividad pudo originar una consulta,
no modificar campañas ni sustituir la analítica del sitio web.
\[S2\]\[S3\]

------------------------------------------------------------------------

# 2. Principios y decisiones de diseño

## 2.1 Decisiones confirmadas en la discusión

  -----------------------------------------------------------------------
  ID                      Decisión o requisito    Consecuencia de diseño
  ----------------------- ----------------------- -----------------------
  DEC-01                  El sistema actual se    El diseño se realiza
                          utiliza como            desde cero a nivel
                          inventario; no obliga a conceptual. Cualquier
                          conservar sus           reutilización debe
                          comportamientos ni su   justificarse por valor
                          arquitectura.           y no por inercia.

  DEC-02                  La censura/moderación   Debe existir un
                          de comentarios es       subsistema de
                          obligatoria.            moderación
                                                  independiente del
                                                  diálogo, con reglas,
                                                  estados, acciones y
                                                  auditoría propios.

  DEC-03                  El bot debe conocer el  Cada entrada conserva
                          origen de la            IDs y metadatos de
                          interacción.            canal, publicación,
                                                  anuncio, historia,
                                                  adjunto o referral
                                                  cuando existan.

  DEC-04                  No se debe inventar     Los campos desconocidos
                          contexto faltante.      quedan nulos o con
                                                  estado explícito; si el
                                                  contexto no alcanza, se
                                                  pregunta o deriva.

  DEC-05                  Se prefiere utilizar    Los flujos deben
                          árboles de decisión y   mostrar decisiones,
                          diagramas de manera     operaciones, eventos,
                          sistemática.            datos, excepciones y
                                                  responsabilidades, no
                                                  solo cajas conectadas.

  DEC-06                  Los diagramas deben ser Mantener una vista
                          incrementales y         general y vistas
                          aumentar                específicas por canal,
                          progresivamente el      proceso, intención y
                          detalle.                contrato.

  DEC-07                  Las APIs de Meta deben  Cada capacidad se
                          condicionar el diseño   clasifica como dato de
                          funcional.              webhook, dato
                                                  recuperable por API o
                                                  dato no garantizado/no
                                                  disponible.

  DEC-08                  WhatsApp se contempla   El contrato común debe
                          como canal futuro.      admitirlo sin
                                                  convertirlo en
                                                  dependencia del primer
                                                  lanzamiento.
  -----------------------------------------------------------------------

## 2.2 Principios de diseño propuestos

1.  **API primero, no suposición primero.** El webhook es evidencia del
    evento; las consultas posteriores enriquecen el contexto, pero no
    reemplazan el payload original.
2.  **Separación de responsabilidades.** Entrada, moderación, contexto,
    intención, conocimiento institucional, diálogo, envío, atención
    humana y auditoría son responsabilidades distintas.
3.  **Identidad con ámbito.** Un ID de Instagram, PSID de Messenger,
    WAMID o BSUID no debe tratarse como identificador universal de una
    persona.
4.  **Enriquecimiento condicional.** No consultar todas las APIs para
    cada evento. Primero clasificar y comprobar qué identificadores
    están presentes y qué datos necesita la respuesta.
5.  **Evidencia y procedencia.** Cada dato enriquecido debe indicar de
    dónde vino, cuándo se consultó, con qué versión y con qué resultado.
6.  **Abstención segura.** Si el sistema no puede asociar una
    interacción a una oferta con confianza suficiente, debe pedir
    aclaración o derivar.
7.  **Acciones destructivas controladas.** Ocultar, eliminar, bloquear,
    responder públicamente y responder en privado son acciones distintas
    y requieren políticas diferenciadas.
8.  **Diseño extensible, no sobredimensionado.** Preparar contratos para
    nuevos canales sin implementar todos desde el primer release.

## 2.3 Qué no se hereda automáticamente del sistema actual

No se consideran requisitos por el mero hecho de existir en el código
actual: lenguaje de programación, framework, base de datos, proveedor
LLM, nombres de clases, estructura de carpetas, motor de estados,
endpoints internos, reglas heurísticas, paneles, integraciones
auxiliares o secuencia actual de procesamiento.

Los contratos institucionales o de negocio que aparezcan en
documentación histórica ---por ejemplo, reglas sobre aranceles, registro
de consultas, consentimiento, correo electrónico o canal humano--- deben
revisarse y confirmarse por separado antes de adoptarse en el nuevo
diseño. Se registran como antecedentes en el Anexo A, no como decisiones
nuevas de este documento.

------------------------------------------------------------------------

# 3. Modelo conceptual de una interacción

Una de las decisiones conceptuales más importantes del primer documento
visual fue separar cuatro conceptos que suelen mezclarse: **origen,
mecanismo de entrada, evento recibido y contexto**. \[S1\]

  -----------------------------------------------------------------------
  Concepto                Pregunta que responde   Ejemplo
  ----------------------- ----------------------- -----------------------
  Origen                  ¿Desde dónde llegó la   Anuncio de Instagram,
                          persona?                publicación orgánica,
                                                  web, QR, perfil

  Mecanismo de entrada    ¿Qué hizo la persona?   Envió un mensaje,
                                                  respondió una historia,
                                                  tocó un enlace, comentó

  Evento recibido         ¿Qué notificó realmente `messages`, `comments`,
                          la plataforma?          `feed`, `postback`,
                                                  `referral`, `leadgen`

  Contexto                ¿Qué información        Campaña, anuncio,
                          podemos afirmar al      publicación, texto
                          comenzar?               precargado, opción
                                                  elegida, historia
                                                  referenciada
  -----------------------------------------------------------------------

```mermaid
flowchart LR
    O[Origen] --> M[Mecanismo de entrada]
    M --> E((Evento recibido))
    E --> C[Contexto disponible]
    C --> N[Contrato normalizado]
```

Ejemplo: una persona ve un anuncio de un seminario en Instagram, toca el
botón que abre Direct y escribe «Quiero información». El anuncio es el
**origen**; tocar el botón y enviar el mensaje es el **mecanismo**; Meta
entrega un evento de mensajería con una referencia publicitaria si está
disponible; el adaptador construye el **contrato normalizado**.

## 3.1 Inicio efectivo, activación previa y continuación

No todo lo que ocurre antes de un chat es un mensaje entrante. El diseño
debe distinguir:

  -----------------------------------------------------------------------
  Grupo             Qué ocurre        Ejemplos          Tratamiento
  ----------------- ----------------- ----------------- -----------------
  A. Inicio         La persona envía  DM, mensaje a     Crear o recuperar
  efectivo          un mensaje o una  Página, mensaje a el hilo y
                    respuesta que el  número WhatsApp,  procesar el
                    canal entrega al  respuesta a       mensaje
                    bot.              historia          

  B. Activación     Un evento puede   Comentario        Evaluar
  previa            habilitar una     público, mención, elegibilidad y
                    respuesta         interacción en    política de
                    privada, pero     publicación       respuesta
                    todavía no                          privada; no
                    constituye                          asumir
                    necesariamente un                   conversación
                    chat entrante.                      abierta

  C. Continuación   La persona pulsa  Botón, lista,     Aplicar el estado
                    una opción o      respuesta rápida, conversacional y
                    responde dentro   postback,         validar que la
                    de un hilo ya     confirmación      opción siga
                    existente.                          vigente
  -----------------------------------------------------------------------

Los nombres comerciales de anuncios, botones o enlaces no determinan el
tipo de webhook. El contrato debe describir el evento que realmente
llegó. \[S1\]

## 3.2 Recorrido macro

```mermaid
flowchart TD
    A((Evento de Meta)) --> B[Validar origen y firma]
    B --> C{¿Evento válido?}
    C -- No --> X[Rechazar y auditar]
    C -- Sí --> D[Guardar payload original]
    D --> E{¿Duplicado?}
    E -- Sí --> Y[ACK sin reprocesar]
    E -- No --> F[Normalizar evento]
    F --> G{¿Es comentario?}
    G -- Sí --> H[Moderación obligatoria]
    G -- No --> I[Política de canal y conversación]
    H --> J{¿Requiere revisión?}
    J -- Sí --> K[Cola de moderación humana]
    J -- No --> L[Resolución de contexto]
    I --> L
    L --> M{¿Contexto suficiente?}
    M -- No --> N[Preguntar o derivar]
    M -- Sí --> O[Identificar intención]
    O --> P[Consultar conocimiento institucional]
    P --> Q[Validar respuesta y ventana]
    Q --> R[Enviar por canal]
    R --> S[Auditar resultado]
```

------------------------------------------------------------------------

# 4. Inventario de mecanismos de entrada

El inventario inicial de mecanismos por canal se conserva como catálogo
de descubrimiento. Cada mecanismo debe comprobarse con la documentación
de Meta y con payloads reales anonimizados. \[S1\]

  -----------------------------------------------------------------------
  Instagram               Messenger               WhatsApp
  ----------------------- ----------------------- -----------------------
  Mensaje directo         Mensaje a la Página     Mensaje al número

  Respuesta a historia    Anuncio                 Enlace `wa.me`
                          Click-to-Messenger      

  Anuncio que abre Direct Enlace `m.me`           Código QR

  Enlace `ig.me`          Get Started             Anuncio
                                                  Click-to-WhatsApp

  Pregunta sugerida /     Menú persistente        Botón desde web o redes
  icebreaker                                      

  Menú y postback         Botones y respuestas    Respuesta a plantilla
                          rápidas                 

  Respuesta rápida        Respuesta privada tras  Botones interactivos
                          comentario              

  Respuesta privada tras  Respuesta a mensaje     Listas interactivas
  comentario              institucional           

  Mención (según evento   Adjuntos y              Respuesta de WhatsApp
  habilitado)             publicaciones           Flow
                          compartidas             
  -----------------------------------------------------------------------

## 4.1 Catálogo de escenarios de entrada

  ------------------------------------------------------------------------------------------------
  ID             Escenario              Canal/superficie   Señales iniciales     Riesgo de
                                                                                 contexto
  -------------- ---------------------- ------------------ --------------------- -----------------
  EN-01          Comentario en          Instagram /        `comment_id`, texto,  Puede faltar
                 publicación orgánica   Facebook Page      autor, `media_id` o   caption,
                                                           post ID según evento  multimedia o
                                                                                 relación con una
                                                                                 oferta

  EN-02          Comentario en          Instagram /        Datos de comentario y En anuncios
                 publicación            Facebook Page      medio; a veces        dinámicos puede
                 promocionada/anuncio                      `ad_id`, `ad_title`,  faltar `ad_id`;
                                                           `original_media_id`   no siempre se
                                                                                 reconstruye la
                                                                                 creatividad
                                                                                 exacta

  EN-03          Mensaje privado        Instagram Direct / ID del remitente,     El contenido
                 directo                Messenger          `mid`, texto,         compartido puede
                                                           adjuntos, postback o  llegar como
                                                           referral              referencia
                                                                                 parcial

  EN-04          Respuesta o mención de Instagram          Mensaje entrante con  La historia es
                 historia                                  `reply_to.story` o    efímera; una
                                                           adjunto               historia de
                                                           `story_mention`       tercero no queda
                                                                                 disponible como
                                                                                 si fuera propia

  EN-05          Continuación de        Cualquier canal    ID del mensaje, hilo, Puede llegar una
                 conversación           compatible         botón, lista,         opción obsoleta o
                                                           respuesta rápida o    un postback
                                                           estado previo         duplicado

  EN-06          Entrada desde anuncio  Messenger /        Mensaje y, si se      La referencia
                 Click-to-Messenger /   Instagram          entrega, referral o   publicitaria
                 Click-to-Instagram                        control específico    puede ser
                                                           del hilo              parcial; aplican
                                                                                 ventanas
                                                                                 específicas

  EN-07          Entrada desde          WhatsApp           Mensaje y posible     No todos los
                 Click-to-WhatsApp                         objeto `referral`     mensajes tienen
                                                                                 referral ni todos
                                                                                 los campos de
                                                                                 anuncio

  EN-08          Lead de Instant Form   Lead Ads           `leadgen_id`,         Es un registro de
                                                           `page_id`, `form_id`, formulario, no
                                                           `ad_id` y             una conversación
                                                           `created_time` si se  automáticamente
                                                           notifican             vinculada
  ------------------------------------------------------------------------------------------------

## 4.2 Ficha común de una entrada

Cada mecanismo tiene particularidades, pero todas las fichas deben
describir:

1.  **Quién:** identificador del remitente, su ámbito y la cuenta
    receptora.
2.  **De dónde:** canal, superficie, origen,
    campaña/anuncio/publicación/historia si se conocen.
3.  **Qué envió:** texto, imagen, audio, vídeo, archivo, ubicación,
    botón, respuesta o contenido compartido.
4.  **Qué notificó Meta:** tipo de webhook, identificador de evento,
    timestamp y payload original.
5.  **Qué falta:** campos ausentes, permisos insuficientes, objeto
    expirado o referencia no resoluble.

Ejemplo de ficha Click-to-WhatsApp:

  -----------------------------------------------------------------------
  Campo                               Valor conceptual
  ----------------------------------- -----------------------------------
  Canal                               WhatsApp

  Mecanismo                           La persona llega desde un anuncio y
                                      envía un mensaje

  Identidad                           BSUID/identificador de WhatsApp con
                                      su ámbito

  Procedencia                         Referral publicitario y anuncio, si
                                      Meta lo informa

  Contexto                            Texto del anuncio y texto enviado
                                      por la persona, si están
                                      disponibles

  Evento                              WAMID, tipo de webhook, fecha y
                                      payload original

  Datos faltantes                     Se registran como desconocidos; no
                                      se completan por inferencia
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 5. Resolución de contexto y contenido asociado

## 5.1 Qué significa «contenido asociado»

**Contenido asociado** es el contenido institucional o publicitario que
originó una interacción, más los metadatos que permitan entenderla.
Puede ser una publicación, un anuncio, una historia, un Reel, un
carrusel, un comentario, un contenido compartido por DM o una
publicación republicada.

La resolución intenta recuperar, cuando la API lo permite:

-   Identificadores: `comment_id`, `media_id`, `post_id`, `story_id`,
    `ad_id`, `creative_id`, `video_id`, `leadgen_id`.
-   Texto: caption de la publicación, texto principal del anuncio
    (`body`), título, CTA y texto del comentario/mensaje.
-   Multimedia: URL de imagen o vídeo, miniatura, elementos de carrusel
    y tipo de medio.
-   Enlaces y procedencia: permalink, URL de story, URL del adjunto,
    campaña, conjunto y anuncio.
-   Metadatos: timestamp, owner, tipo/superficie, contadores disponibles
    y estado de vigencia.
-   Relación institucional: oferta académica, seminario, edición/cohorte
    o página institucional asociada, si se puede establecer con
    evidencia.

No significa que el webhook traiga todo eso. La resolución se divide en
tres etapas: dato directo del webhook, consulta posterior a Graph API y
consulta a Marketing API. Hay datos que no se pueden recuperar o que
dependen de permisos, login, propiedad y vigencia. \[S2\]\[S3\]

## 5.2 Comentario de Instagram: webhook y consulta del medio

El webhook `comments` puede aportar el identificador del comentario, el
texto, el autor y el identificador del medio. En comentarios de
publicaciones promocionadas o anuncios puede incluir `ad_id`, `ad_title`
y `original_media_id`. Estos campos no están garantizados en anuncios
dinámicos. \[S2\]\[S3\]

Con `media_id` se puede intentar consultar el objeto IG Media. Entre los
campos documentados se encuentran `caption`, `media_type`, `media_url`,
`thumbnail_url`, `permalink`, `timestamp`, `owner` y, para carruseles,
referencias a elementos hijos (`children`). La disponibilidad depende
del tipo de medio, login, permisos y versión. \[S2\]\[S3\]

Ejemplo orientativo:

``` http
GET /{IG_MEDIA_ID}?fields=id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,owner,children
```

Precauciones:

-   El webhook no debe tratarse como el objeto completo de la
    publicación.
-   En álbumes/carruseles puede ser necesario consultar el comentario y
    su campo `media` para resolver el medio correspondiente.
-   `permalink` puede no aplicar a elementos hijos.
-   `media_url` puede omitirse en algunos vídeos con audio protegido o
    licenciado.
-   Las URLs multimedia pueden ser temporales; guardar una URL no
    equivale a disponer de un identificador permanente ni a garantizar
    su descarga posterior.
-   La API no da acceso general a datos personales privados del
    comentarista; un ID de plataforma no equivale a un perfil completo.

## 5.3 Anuncios: Marketing API y AdCreative

Si el webhook aporta `ad_id`, el sistema puede consultar el objeto Ad y
la creatividad asociada, siempre que la aplicación tenga acceso a la
cuenta publicitaria y permisos suficientes.

Ejemplo orientativo de consulta del anuncio:

``` http
GET /{AD_ID}?fields=id,name,status,effective_status,adset_id,campaign_id,creative
```

Después, con el ID de creatividad:

``` http
GET /{CREATIVE_ID}?fields=id,name,body,title,thumbnail_url,image_url,video_id,object_story_id,effective_object_story_id,effective_instagram_media_id,instagram_permalink_url,call_to_action_type,asset_feed_spec
```

  --------------------------------------------------------------------------------
  Campo                            Qué aporta              Límite o cautela
  -------------------------------- ----------------------- -----------------------
  `body`                           Texto principal del     Puede no estar
                                   anuncio                 soportado para ciertas
                                                           creatividades de
                                                           video-post

  `title`                          Título de anuncio de    No existe en todos los
                                   enlace, cuando aplica   formatos

  `image_url` / `thumbnail_url`    Imagen o miniatura de   No garantiza el archivo
                                   la creatividad          exacto servido en cada
                                                           placement

  `video_id`                       Identificador del vídeo No implica que el
                                   de la creatividad       archivo sea descargable
                                                           en todos los casos

  `object_story_id`                Referencia a una        Puede ser nulo según
                                   publicación de Facebook cómo se generó la
                                   asociada                creatividad

  `effective_object_story_id`      Publicación efectiva de Puede corresponder a un
                                   Facebook usada por el   post no publicado
                                   anuncio                 orgánicamente

  `effective_instagram_media_id`   Medio de Instagram      Depende de la
                                   asociado a la           creatividad y permisos
                                   creatividad             

  `instagram_permalink_url`        Enlace permanente de    No está garantizado en
                                   Instagram, cuando       todos los anuncios
                                   aplica                  

  `call_to_action_type`            Tipo de llamada a la    No describe por sí solo
                                   acción                  el comportamiento real
                                                           del usuario

  `asset_feed_spec`                Conjunto de             No identifica con
                                   activos/variantes para  certeza qué combinación
                                   creatividades dinámicas vio una persona
                                                           concreta
  --------------------------------------------------------------------------------

**Regla importante:** `asset_feed_spec` permite inspeccionar activos
candidatos de una creatividad dinámica, pero no reconstruir con certeza
la combinación exacta mostrada en una impresión individual. Si la
relación publicitaria no es explícita, el contexto debe marcarse como
parcial. \[S2\]\[S3\]

## 5.4 Historias: recuperar imagen, vídeo y referencia

Hay dos caminos diferentes:

1.  El mensaje de respuesta a una historia puede incluir
    `reply_to.story.id` y `reply_to.story.url`; según el payload,
    también puede aparecer `link_sticker_url`.
2.  La cuenta profesional puede consultar sus historias activas mediante
    `/{IG_USER_ID}/stories`, con los campos del objeto IG Media
    disponibles.

Ejemplo orientativo:

``` http
GET /{IG_USER_ID}/stories?fields=id,media_type,media_url,thumbnail_url,timestamp,permalink
```

  -----------------------------------------------------------------------
  Dato                    Qué puede recuperarse   Límite
  ----------------------- ----------------------- -----------------------
  ID de historia          `story.id`              Debe persistirse al
                                                  recibir el evento

  Imagen                  `media_url`, si Meta lo La URL puede ser
                          devuelve                temporal

  Vídeo                   `media_url`, si Meta lo Puede omitirse por
                          devuelve                audio
                                                  protegido/licenciado

  Miniatura               `thumbnail_url` para    No sustituye al archivo
                          vídeos, cuando esté     original
                          disponible              

  Tipo/fecha              `media_type`,           No todos los campos
                          `timestamp`;            aparecen en todos los
                          `media_product_type`    flujos
                          según login             

  Texto/enlace            `caption`, `permalink`  No asumir que siempre
                          cuando correspondan     existen

  Métricas                `impressions`, `reach`, `story_insights` llega
                          `taps_forward`,         después de expirar;
                          `taps_back`, `exits`,   recuentos menores a
                          `replies`               cinco pueden ser `-1`
  -----------------------------------------------------------------------

La historia está disponible aproximadamente durante 24 horas en la
arista `/stories`. La arista no devuelve historias nuevas creadas cuando
otra persona vuelve a compartir una historia y tampoco incluye historias
de vídeo en vivo. La recomendación es persistir enseguida el ID, URL y
metadatos necesarios y, si el caso de uso y permisos lo justifican,
recuperar el recurso mientras esté disponible. No diseñar un proceso que
dependa de descargarla días después. \[S2\]\[S3\]

Las historias de terceros que vuelven a compartir contenido de FLACSO no
aparecen en `/stories` como si fueran historias propias de FLACSO. Una
mención de FLACSO puede entregar un evento `story_mention`, pero eso no
concede acceso general a la historia ajena ni a todas sus métricas.

## 5.5 Reels: lectura del medio frente a comentarios

Hay que separar dos capacidades:

-   **Consultar el objeto Reel:** puede ser posible consultar el medio
    como IG Media y obtener `caption`, `media_type`,
    `media_product_type`, `media_url`, `thumbnail_url`, `permalink`,
    `timestamp`, `media_audio_type`, `is_shared_to_feed`,
    `reposts_count` y `shares_count`, según login, permisos, tipo de
    medio y versión.
-   **Recibir comentarios del Reel:** la documentación de Webhooks de
    Instagram consultada indica que Reels no están soportados por el
    webhook `comments`. No se debe prometer detección automática ni
    moderación inmediata de esos comentarios a través de esa
    suscripción. La cobertura de lectura/moderación por otros caminos
    debe validarse como capacidad separada. \[S2\]\[S3\]

`media_type=VIDEO` por sí solo no distingue la superficie Reel.
`media_product_type` puede distinguir `REELS`, `FEED`, `STORY` o `AD`,
pero su disponibilidad cambia según modalidad de API/login. `media_url`
puede faltar por audio protegido/licenciado. `media_audio_type` puede
identificar `MUSIC` u `ORIGINAL_SOUND` en medios de vídeo.
`is_shared_to_feed` indica que el Reel puede aparecer en Feed y Reels,
no dónde lo distribuyó efectivamente el algoritmo. `reposts_count` y
`shares_count` son contadores agregados sujetos a disponibilidad; en la
documentación consultada dependen de Facebook Login/medios de nivel
superior y pueden no devolverse si el propietario oculta métricas.

Cuando un usuario comparte un Reel por DM, el webhook de mensajería
puede incluir un adjunto `ig_reel`/`reel`, con `title`, `url` y
`video_id` según la documentación/changelog. Esto es distinto de recibir
un comentario sobre el Reel. \[S2\]\[S3\]

## 5.6 Publicaciones republicadas, compartidas y colaborativas

La palabra «repost» describe operaciones distintas. No deben agruparse
en una única entidad técnica:

  -----------------------------------------------------------------------
  Situación               Qué se puede saber      Qué no debe asumirse
  ----------------------- ----------------------- -----------------------
  Repost nativo de un     `reposts_count` como    No enumera cada repost
  post/Reel en el perfil  contador agregado       ni identifica a cada
                          cuando está disponible; cuenta que republicó;
                          condiciones de Facebook el campo puede no estar
                          Login y medios de nivel disponible si el
                          superior                propietario oculta las
                                                  métricas

  Historia de FLACSO      La arista `/stories`    No permite recuperar la
  compartida en la        devuelve historias de   historia nueva de la
  historia de otra cuenta la cuenta consultada    cuenta de tercero

  Post/Reel compartido    Puede llegar un adjunto No garantiza acceso
  por DM                  `share`, `ig_reel` o    completo al objeto
                          referencia como         original en todos los
                          `ig_post_media_id`,     casos
                          según payload           

  Publicación             Puede existir una       No equivale a un repost
  colaborativa            arista `collaborators`  ni a una lista de
                          para consultar          redistribuciones
                          colaboradores, según    
                          API/login               

  Publicación compartida  Pueden existir campos   No generalizar ese
  en Facebook             de relación como        modelo a Instagram ni
                          `parent_id` o           asumir que siempre
                          `status_type` según     resuelve el post
                          objeto                  original
  -----------------------------------------------------------------------

**Pendiente funcional:** cuando una publicación republicada o compartida
sea el origen de un comentario, debe comprobarse si es posible resolver
el original y asociarlo con una oferta. En Instagram no se identificó un
equivalente universal a los campos de compartición que pueden aparecer
en Facebook. Se requieren pruebas con ejemplos reales anonimizados.

## 5.7 Relación entre contenido de Meta y oferta académica

Meta identifica contenido y procedencia; la relación con el catálogo
académico de FLACSO es una responsabilidad del sistema institucional.

**Propuesta:** mantener un vínculo verificable entre contenido externo y
entidad académica:

-   Plataforma y cuenta propietaria.
-   Tipo de contenido (publicación, anuncio, historia, Reel, carrusel,
    post compartido).
-   IDs disponibles (`media_id`, `ad_id`, `creative_id`, `story_id`,
    `comment_id`).
-   Caption, título, CTA, permalink y referencias multimedia.
-   Fecha de captura, fecha de expiración o TTL y estado de
    disponibilidad.
-   Identificador institucional de oferta, seminario, cohorte/edición o
    página asociada.
-   Fuente del vínculo: carga editorial, referencia explícita, regla
    aprobada o asociación humana.
-   Nivel de confianza y responsable/fecha de validación.

No asociar una interacción a una oferta solo por similitud de nombres o
porque un modelo considere que el tema «parece» coincidir. Si hay más de
un candidato plausible, pedir aclaración.

## 5.8 Árbol de decisión para recuperar contexto

```mermaid
flowchart TD
    A((Webhook recibido)) --> B[Clasificar canal y tipo de evento]
    B --> C{¿Trae ad_id?}
    C -- Sí --> D[Consultar Ad y AdCreative]
    D --> E{¿Hay media/story/post asociado?}
    C -- No --> F{¿Trae media_id o post_id?}
    E -- Sí --> G[Consultar medio o publicación]
    E -- No --> H[Marcar atribución publicitaria parcial]
    F -- Sí --> G
    F -- No --> I{¿Trae reply_to.story o story_mention?}
    I -- Sí --> J[Guardar story ID/URL y consultar historia activa]
    I -- No --> K{¿Trae adjunto share / ig_reel / referencia?}
    K -- Sí --> L[Resolver adjunto y URL/video ID si la API lo permite]
    K -- No --> M[Conservar contexto directo disponible]
    G --> N[Relacionar con catálogo institucional]
    J --> N
    L --> N
    H --> O{¿Contexto suficiente?}
    M --> O
    N --> O
    O -- Sí --> P[Continuar con intención]
    O -- Parcial --> Q[Responder solo con evidencia o pedir aclaración]
    O -- No --> R[Derivar a humano si el contexto es necesario]
```

------------------------------------------------------------------------

# 6. Moderación y censura obligatoria de comentarios

## 6.1 Requisito funcional

**La moderación/censura de comentarios debe conservarse obligatoriamente
en el nuevo sistema.** No es una funcionalidad heredada opcional ni un
efecto secundario del motor conversacional. Debe operar como subsistema
independiente que recibe eventos de comentarios y produce una decisión
auditable. \[S4\]\[S6\]

El alcance mínimo considerado comprende:

-   Detección de insultos, ataques personales, amenazas y expresiones de
    odio, según categorías que defina FLACSO.
-   Detección de spam, enlaces maliciosos, estafas y promociones no
    oficiales.
-   No censurar críticas, reclamos o comentarios negativos legítimos por
    el solo hecho de ser desfavorables.
-   Revisión humana en casos dudosos, graves, sensibles o donde la
    clasificación no tenga suficiente certeza.
-   Registro de la decisión, motivo, regla/modelo, nivel de confianza,
    acción ejecutada y resultado de la API.

La lista de palabras prohibidas, umbrales, categorías, excepciones y
criterios de severidad no está cerrada. Debe definirse con el equipo
editorial/institucional. No se deben inventar reglas editoriales en la
implementación.

## 6.2 Acciones que deben distinguirse

  -------------------------------------------------------------------------
  Acción                  Significado               Observación
  ----------------------- ------------------------- -----------------------
  Permitir                No aplicar censura;       Registrar decisión si
                          comentario sigue visible  la política exige
                                                    auditoría completa

  Ocultar                 Hacer que el comentario   Preferible como primera
                          deje de ser visible       acción reversible
                          públicamente sin borrarlo cuando la API lo
                                                    permite

  Mostrar                 Revertir ocultamiento     Debe quedar auditado

  Eliminar                Borrar el comentario      Acción destructiva;
                                                    requiere política
                                                    explícita y evidencia
                                                    suficiente

  Responder públicamente  Publicar respuesta en el  No confundir con un DM
                          hilo                      

  Responder en privado    Iniciar/responder por     Sujeto a elegibilidad y
                          mensajería cuando el      ventanas distintas
                          canal lo permita          

  Marcar spam / mover a   Acción específica de      No equivale a ocultar
  spam                    conversación/moderación   comentario
                          según producto            

  Bloquear usuario        Impedir interacciones en  No es un bloqueo
                          el ámbito permitido por   universal para todos
                          la API                    los espacios

  Revisión humana         Suspender acción          Requiere responsable y
                          automática y enviar a     resolución registrada
                          moderación                
  -------------------------------------------------------------------------

## 6.3 Árbol de decisión de moderación

```mermaid
flowchart TD
    A((Nuevo comentario)) --> B[Normalizar texto y adjuntos]
    B --> C[Evaluar reglas y clasificador]
    C --> D{¿Contenido aceptable?}
    D -- Sí --> E[Permitir y continuar flujo]
    D -- No --> F{¿Spam o abuso inequívoco?}
    F -- Sí --> G{¿Política autoriza ocultar automáticamente?}
    G -- Sí --> H[Ocultar comentario]
    G -- No --> I[Enviar a revisión humana]
    F -- No --> J{¿Crítica/reclamo legítimo?}
    J -- Sí --> E
    J -- No / dudoso --> I
    H --> K[Auditar acción y resultado]
    I --> L[Moderador decide]
    L --> M{¿Acción final?}
    M -- Permitir --> E
    M -- Ocultar --> H
    M -- Eliminar --> N[Eliminar con autorización/política]
    N --> K
    E --> K
```

## 6.4 Máquina de estados de un comentario

```mermaid
stateDiagram-v2
    [*] --> Recibido
    Recibido --> Evaluando
    Evaluando --> Permitido: contenido aceptable
    Evaluando --> Oculto: abuso/spam inequívoco y política habilitada
    Evaluando --> PendienteRevision: duda, gravedad o baja confianza
    PendienteRevision --> Permitido: moderador aprueba
    PendienteRevision --> Oculto: moderador oculta
    PendienteRevision --> Eliminado: moderador elimina
    Permitido --> Respondido: respuesta pública/privada autorizada
    Oculto --> Mostrado: reversión manual
    Oculto --> Eliminado: decisión posterior autorizada
    Permitido --> [*]
    Respondido --> [*]
    Mostrado --> [*]
    Eliminado --> [*]
```

## 6.5 Separación respecto del diálogo

El subsistema de moderación no debe depender de que el bot pueda
interpretar la consulta académica. Un comentario puede requerir censura
aunque no sea una pregunta; también puede ser una crítica legítima que
el bot no deba responder automáticamente.

La secuencia conceptual es:

1.  Recibir y persistir el evento.
2.  Deduplicar y normalizar.
3.  Ejecutar moderación de comentario.
4.  Si queda pendiente, esperar resolución humana según política.
5.  En paralelo o después, determinar si existe una interacción
    conversacional elegible.
6.  Aplicar las reglas de respuesta pública/privada del canal.

La moderación de DMs puede ser una política adicional, pero el requisito
confirmado en este hilo es la moderación de **comentarios**. No ampliar
automáticamente la misma política a todos los mensajes privados sin
decisión institucional.

## 6.6 Capacidades de API para moderar

**Instagram:** la referencia de comentarios documenta ocultar/mostrar
con `POST /{ig-comment-id}` y `hide=true|false`, y eliminar con
`DELETE /{ig-comment-id}`. El objeto incluye `hidden`. Hay limitaciones,
por ejemplo no ocultar un comentario creado por el propietario del
medio; requiere permisos y token del activo. \[S3\]\[R5\]

**Facebook Pages:** `is_hidden` permite ocultar/mostrar comentarios de
Página, por ejemplo `POST /{comment-id}?is_hidden=true|false`; la
eliminación se realiza con `DELETE /{comment-id}`. La acción depende de
token de Página, permisos y tareas asignadas. \[S3\]\[R10\]\[R11\]

**Conversaciones de Instagram:** la API de moderación de conversaciones
puede permitir bloquear/desbloquear usuarios o mover conversaciones a
spam, pero no debe confundirse con ocultar/eliminar comentarios.
\[S3\]\[R22\]

------------------------------------------------------------------------

# 7. Intención, diálogo y atención humana

## 7.1 Separar contexto de intención

La interfaz de entrada describe cómo llegó el mensaje y qué datos están
disponibles. No decide por sí sola qué debe responder el bot. El sistema
debe resolver contexto primero y después identificar intención, sin que
el modelo de IA invente una oferta o un dato faltante. \[S1\]\[S4\]

Ejemplos de intenciones que el diseño debe poder contemplar (catálogo
inicial, no cerrado):

-   Solicitar información general de una oferta.
-   Consultar duración, modalidad, requisitos o calendario.
-   Consultar aranceles o medios de pago, sujeto a la política
    institucional vigente.
-   Consultar inscripción/preinscripción y documentación.
-   Preguntar por docentes, seminarios, cohortes o ediciones.
-   Agradecer, saludar, confirmar o cancelar una interacción previa.
-   Solicitar atención humana o plantear un caso no cubierto.

## 7.2 Prioridad de señales para resolver una consulta

**Propuesta de precedencia:**

1.  Política de intervención humana, pausa o bloqueo vigente.
2.  Referencia directa del evento (post, anuncio, story, referral, botón
    o contenido compartido) cuando esté validada.
3.  Referencia explícita del usuario a una oferta o entidad
    institucional.
4.  Foco conversacional reciente, siempre que no contradiga una
    referencia nueva o una indicación explícita.
5.  Catálogo institucional y alias oficiales.
6.  Interpretación IA como apoyo cuando las señales deterministas no
    alcancen.
7.  Si hay más de un candidato plausible, preguntar; no asociar por
    similitud temática.

Una entrada nueva desde otro anuncio no debe heredar ciegamente el foco
de la conversación anterior. Si el mensaje menciona dos programas, no
asignar todas las preguntas al último sin evidencia.

## 7.3 Árbol de decisión para intención y contexto

```mermaid
flowchart TD
    A[Contexto resuelto o parcial] --> B{¿Hay oferta identificada con evidencia?}
    B -- No --> C{¿Hay candidatos múltiples?}
    C -- Sí --> D[Preguntar cuál oferta]
    C -- No --> E[Solicitar referencia o derivar]
    B -- Sí --> F[Clasificar intención]
    F --> G{¿Intención clara y dentro de alcance?}
    G -- Sí --> H[Consultar fuente institucional]
    G -- No --> I{¿Se puede aclarar?}
    I -- Sí --> J[Enviar pregunta aclaratoria]
    I -- No --> K[Derivar a atención humana]
    H --> L{¿Dato oficial vigente disponible?}
    L -- Sí --> M[Preparar respuesta validada]
    L -- No --> N[Informar límite y ofrecer canal humano]
    M --> O[Validar política y ventana del canal]
    N --> O
```

## 7.4 Respuesta pública y respuesta privada

El bot puede tener que responder públicamente a un comentario, enviar
una respuesta privada o continuar un DM ya iniciado. Son operaciones
distintas y no deben confundirse.

  -----------------------------------------------------------------------
  Situación                           Consideración de diseño
  ----------------------------------- -----------------------------------
  Comentario con consulta pública     Evaluar si corresponde responder
  simple                              públicamente con información
                                      general, sin exponer datos
                                      personales

  Comentario que habilita respuesta   Verificar el mecanismo y la
  privada                             elegibilidad de Private Reply del
                                      canal; no tratarlo como DM entrante
                                      automático

  DM entrante                         Responder en el hilo y respetar la
                                      ventana de mensajería

  Respuesta a historia propia         Persistir referencia de historia y
                                      responder dentro de las reglas de
                                      mensajería

  Comentario abusivo/spam             Moderar según política,
                                      independientemente de si existe una
                                      intención conversacional

  Caso complejo o sensible            No improvisar; derivar por el canal
                                      institucional real si está
                                      disponible
  -----------------------------------------------------------------------

Las condiciones exactas de respuesta privada a comentarios deben
verificarse por producto y versión. Una mención a un plazo de 7 días en
un borrador anterior no debe confundirse con la ventana estándar de 24
horas de Messenger/Instagram Messaging.

## 7.5 Atención humana y exclusión mutua

**Propuesta de diseño:** una conversación debe tener un propietario
lógico: bot, operador o sistema en pausa. Cuando un operador toma el
hilo, el bot no debe responder en paralelo. El sistema debe registrar
quién tomó el control, desde cuándo, motivo y cómo se reactiva.

No asumir que todos los canales tienen el mismo handover nativo.
Messenger dispone de mecanismos de handover/control de hilo; para otros
canales puede ser necesario aplicar exclusión mutua en el propio
sistema. La posibilidad de detectar intervención humana externa y una
pausa automática de 24 horas es una hipótesis histórica que debe
validarse, no una regla universal de Meta. \[S3\]\[S5\]

No se debe afirmar al usuario que fue derivado si la derivación no se
ejecutó realmente.

## 7.6 Ventanas de mensajería

  ------------------------------------------------------------------------------------
  Canal/situación         Regla documentada en el informe      Consecuencia
                          técnico consolidado                  
  ----------------------- ------------------------------------ -----------------------
  Instagram Messaging     Ventana estándar de 24 horas después No diseñar DMs
  estándar                de la interacción habilitante del    ilimitados
                          usuario                              

  Messenger estándar      Ventana estándar de 24 horas         Aplicar validación
                                                               antes de enviar

  Click-to-Instagram Ads  Control específico del hilo; puede   No extender esta
                          configurarse hasta 30 días mediante  excepción a todos los
                          `receiving_app_control_expiration`   DMs

  WhatsApp Cloud API      Ventana de atención de 24 horas      Registrar ventana,
                          desde mensaje o llamada del usuario; consentimiento y estado
                          fuera de ella se requieren           de plantilla
                          plantillas aprobadas y opt-in        

  Private Reply a         Regla específica del mecanismo,      Verificar elegibilidad,
  comentario de Facebook  distinta del DM estándar             límite de respuesta y
                                                               plazo en la referencia
                                                               vigente
  ------------------------------------------------------------------------------------

------------------------------------------------------------------------

# 8. Capacidades y límites de las APIs de Meta

Esta sección consolida la investigación técnica de los documentos `[S2]`
y `[S3]`. Los ejemplos de endpoints son orientativos y deben
contrastarse con la versión de producción elegida. La existencia de un
endpoint no confirma que la app de FLACSO tenga permisos, Advanced
Access, activos vinculados, roles, tareas o tokens adecuados.

## 8.1 Graph API, versionado y autenticación

Graph API es la interfaz central para objetos del grafo de Facebook y
varias superficies relacionadas. La documentación consultada mostraba
`v27.0` en algunas páginas y ejemplos; sin embargo, la tabla de
versiones del changelog consultada listaba `v26.0` como último
lanzamiento con fecha explícita. Esta diferencia debe verificarse en
Graph API Explorer y changelog antes de fijar la versión productiva.
\[S3\]\[R1\]\[R2\]

**Recomendación:** fijar explícitamente una versión por integración,
registrar fecha de adopción, probar cambios en staging y ejecutar
regresiones de webhooks, lectura de contexto, moderación y envío antes
de actualizar.

### Instagram Login frente a Facebook Login

  ----------------------------------------------------------------------------------------------
  Aspecto                 Instagram Login                         Facebook Login para Instagram
  ----------------------- --------------------------------------- ------------------------------
  Dependencia de Página   Puede conectar una cuenta profesional   Modelo ligado a una Página de
                          sin exigir Página vinculada             Facebook

  Host                    `graph.instagram.com`                   `graph.facebook.com`

  Permisos                Familia `instagram_business_*`          Familia `instagram_*` y
                                                                  permisos de Página

  Ejemplos                `instagram_business_basic`,             `instagram_basic`,
                          `instagram_business_manage_comments`,   `instagram_manage_comments`,
                          `instagram_business_manage_messages`    `instagram_manage_messages`,
                                                                  `pages_show_list`,
                                                                  `pages_read_engagement`,
                                                                  `pages_manage_metadata`

  Consideración           Menor dependencia de Página para un     Puede encajar mejor con
                          alcance exclusivamente Instagram        integración conjunta de
                                                                  Facebook Pages y Messenger
  ----------------------------------------------------------------------------------------------

No asumir que hosts, permisos, IDs ni endpoints son intercambiables. La
decisión debe tomarse con pruebas de cuenta profesional real y revisión
de los casos críticos. \[S3\]\[R8\]

### App Review, Advanced Access y activos

Para producción pueden requerirse productos configurados, campos de
webhook, permisos apropiados, Advanced Access, App Review, verificación
de negocio, instalación de la app en la Página, suscripciones de
activos, tokens adecuados y tareas asignadas a usuarios/sistemas.

Para Facebook Pages, las tareas como `CREATE_CONTENT`, `MANAGE` o
`MODERATE` pueden afectar qué operaciones se permiten. Page Public
Content Access no equivale a administrar o moderar una Página propia.
Para Lead Ads hay controles adicionales en Leads Access Manager. App
Review y Technology Provider son procesos distintos.
\[S3\]\[R3\]\[R9\]\[R19\]\[R20\]

**Estado FLACSO:** no se confirma aquí qué permisos, niveles de acceso,
activos, tokens o roles están efectivamente habilitados. Debe levantarse
una matriz real por cuenta y operación.

## 8.2 Instagram: comentarios, menciones y publicaciones

Webhooks documenta `comments`, `live_comments`, `mentions` y
`story_insights`. El evento de comentario puede identificar el
comentario y el medio. En ciertos comentarios de publicaciones
promocionadas o anuncios puede incluir `ad_id`, `ad_title` y
`original_media_id`; en anuncios dinámicos puede faltar `ad_id`.

IDs útiles:

-   `comment_id`: consultar o moderar el comentario.
-   `media_id`: consultar la publicación o medio.
-   `ad_id` / `original_media_id`: investigar origen publicitario cuando
    estén presentes.

Los comentarios de cuentas privadas propietarias del contenido pueden no
generar eventos; Reels no están soportados por el webhook `comments`
según la documentación consultada; los insights de historias menores a
cinco pueden devolver `-1`. \[S3\]\[R3\]

## 8.3 Instagram Messaging: DMs y adjuntos

El webhook `messages` puede incluir texto, imagen, vídeo, archivo,
audio, publicaciones compartidas, respuesta a historia, mención de
historia, respuestas rápidas, botones/icebreakers y otros eventos
documentados.

Tipos de adjuntos que aparecen en la documentación: `image`, `video`,
`file`, `audio`, `share`, `story_mention`, `ig_reel` o `reel`. Para Reel
compartido pueden aparecer URL, título y video ID. El contenido completo
del objeto compartido no siempre está embebido en el webhook.

En respuesta a historia puede aparecer `message.reply_to.story.id` y
`message.reply_to.story.url`. Persistir ambos inmediatamente. Algunos
mensajes con GIFs o stickers pueden no generar notificación.
\[S3\]\[R6\]\[R7\]

## 8.4 Facebook Pages y Messenger

Facebook Pages ofrece webhooks `feed` y `messages`. `feed` notifica
cambios del feed; `messages` se relaciona con Messenger. La app debe
estar instalada en la Página y la plataforma de aplicaciones habilitada.

Para comentarios administrados se puede consultar
`GET /{post-id}/comments`, paginar, responder, ocultar/mostrar o
eliminar según permisos, token y tareas. `Page Public Content Access` no
otorga automáticamente permisos de moderación.
\[S3\]\[R9\]\[R10\]\[R11\]

Messenger usa PSID (Page-Scoped ID), mensajes con
texto/adjuntos/postbacks/referrals y Send API con token de Página y
`pages_messaging`. Debe gestionarse el ownership del hilo cuando hay bot
y operadores u otras aplicaciones. La ventana estándar es de 24 horas.
\[S3\]\[R12\]

## 8.5 WhatsApp Business Platform / Cloud API

Cloud API recibe eventos mediante el webhook `messages` del objeto
`whatsapp_business_account`. Un mensaje puede incluir `from`,
`from_user_id`, `id` (WAMID), `timestamp`, `type` y contenido
específico. Los mensajes salientes generan `statuses` (enviado,
entregado, leído o fallido).

La identidad debe admitir BSUID: `contacts.user_id` y
`messages.from_user_id` identifican al usuario; en determinados
escenarios `wa_id` y `from` pueden faltar. No depender exclusivamente
del número telefónico.

Tipos de mensaje: texto, imagen, vídeo, audio, documento, ubicación,
botones y listas. Los medios se recuperan por ID con la API de medios,
respetando permisos y caducidad de URL.

Envío orientativo:

``` http
POST /{PHONE_NUMBER_ID}/messages
```

La ventana de atención al cliente es de 24 horas desde el último mensaje
o llamada del usuario. Fuera de la ventana se requieren plantillas
aprobadas; también se requiere opt-in. En Click-to-WhatsApp Ads puede
aparecer `referral` con contexto del anuncio, pero no se debe asumir que
todos los mensajes lo incluyen. La coexistencia entre WhatsApp Business
App y Cloud API requiere validar elegibilidad del número y modalidad de
onboarding. WhatsApp Business Management API puede administrar activos;
Cloud API cubre envío y recepción. WhatsApp Flows puede evaluarse
posteriormente para formularios o procesos estructurados, pero no es
requisito del primer lanzamiento. \[S3\]\[R13\]\[R14\]\[R15\]\[R16\]

## 8.6 Marketing API: campañas, conjuntos, anuncios y creatividades

La Marketing API puede consultar campañas, conjuntos de anuncios,
anuncios y creatividades. Para el bot se recomienda limitarse a lectura
contextual: identificar nombre, cuerpo, CTA, destino, publicación
asociada y activos disponibles cuando una interacción esté vinculada a
un anuncio.

Campos relevantes de `AdCreative`: `body`, `call_to_action`,
`call_to_action_type`, `object_story_id`, `effective_object_story_id`,
`effective_instagram_media_id`, `object_story_spec`, `asset_feed_spec` y
`thumbnail_url`. La disponibilidad depende de tipo de anuncio, ubicación
y permisos.

Para Facebook, `effective_object_story_id` puede identificar la
publicación efectiva usada por el anuncio, incluso si es no publicada.
Para Instagram, `effective_instagram_media_id` puede identificar un
medio asociado. No toda creatividad tiene una publicación orgánica
equivalente.

**Límite:** no se garantiza reconstruir la variante exacta que vio una
persona en una impresión de una creatividad dinámica. Si falta la
referencia explícita, mantener contexto parcial. No habilitar
`ads_management` para crear/modificar/pausar campañas si el bot no tiene
ese cometido. \[S3\]\[R18\]

## 8.7 Lead Ads

El webhook de Página `leadgen` puede entregar `leadgen_id`, `page_id`,
`form_id`, `adgroup_id`, `ad_id` y `created_time`. Con `leadgen_id` se
consulta el registro y se recupera `field_data`; también hay lecturas
desde `/{AD_ID}/leads` o `/{FORM_ID}/leads`.

El acceso depende de permisos como `leads_retrieval`, `ads_management`,
`pages_show_list`, `pages_read_engagement`, `pages_manage_ads` y, para
webhooks, `pages_manage_metadata`, además de Leads Access Manager.

La fórmula de rate limit documentada es
`200 × 24 × cantidad de leads creados en los últimos 90 días por Página`,
dentro de una ventana de 24 horas. **No significa que cada lead esté
garantizado como recuperable durante 90 días.** Recuperar cada lead
inmediatamente al recibir el webhook y almacenar solo los datos
necesarios.

No existe asociación universal entre un lead de Instant Form y cualquier
conversación previa de Instagram, Messenger o WhatsApp. Se requiere una
señal explícita compartida; no unir registros solo por similitud de
nombre. \[S3\]\[R19\]

## 8.8 Matriz resumida de capacidades

  ----------------------------------------------------------------------------------------------------------------
  Superficie     Webhook / dato directo     Recuperación         Acciones posibles               Límite principal
                                            posterior                                            
  -------------- -------------------------- -------------------- ------------------------------- -----------------
  Comentario IG  `comment_id`, `media_id`,  Comment + IG Media;  Responder, ocultar/mostrar,     Reels no
                 texto/autor; `ad_id`       Marketing API si hay eliminar                        soportados en
                 opcional                   `ad_id`                                              `comments`;
                                                                                                 anuncios
                                                                                                 dinámicos pueden
                                                                                                 no dar `ad_id`

  DM IG          `mid`, remitente, texto,   Conversación/media   Responder, enviar medios        Ventana estándar
                 adjuntos, referencias      si endpoint y        compatibles, derivar            24 h; algunos
                                            permisos lo permiten                                 GIF/stickers no
                                                                                                 notifican

  Historia IG    `reply_to.story.id/url`,   `/stories`, IG       Responder por DM, registrar     Aproximadamente
                 `story_mention`            Media, insights      contexto                        24 h; historias
                                                                                                 de terceros no
                                                                                                 recuperables en
                                                                                                 general

  Facebook Page  `feed`, IDs de             Post y comments edge Responder, ocultar/mostrar,     Permisos/tareas
                 post/comentario                                 eliminar, bloquear según        de Página;
                                                                 endpoint                        contenido público
                                                                                                 no equivale a
                                                                                                 control

  Messenger      PSID, `mid`, texto,        Conversación y       Send API, handover/control de   Ventana 24 h
                 adjuntos,                  adjuntos según       hilo                            
                 postback/referral          permisos                                             

  WhatsApp       WAMID, BSUID, mensajes y   Medios por ID,       Envío de                        Ventana 24 h,
                 statuses                   referral si existe   texto/plantillas/interactivos   opt-in y
                                                                                                 plantillas fuera
                                                                                                 de ventana

  Meta Ads       No hay webhook universal   Campaign, AdSet, Ad, Lectura contextual              Variantes
                 único para comentarios de  AdCreative                                           dinámicas no
                 anuncios                                                                        reconstruyen
                                                                                                 impresión exacta

  Lead Ads       `leadgen` y `leadgen_id`   `field_data` y       Recuperar y derivar a CRM/área  No se vincula
                                            metadatos de                                         automáticamente a
                                            formulario/anuncio                                   un chat
  ----------------------------------------------------------------------------------------------------------------

------------------------------------------------------------------------

# 9. Contrato común de eventos y datos

## 9.1 Objetivo del contrato

Cada canal debe tener un adaptador específico que traduzca su payload
nativo a una estructura común. El contrato común no debe borrar los IDs
originales ni fingir que los campos son iguales en todos los canales.

## 9.2 Estructura conceptual

  ---------------------------------------------------------------------------
  Campo                   Propósito                  Regla
  ----------------------- -------------------------- ------------------------
  `event_id`              Identificador idempotente  Usar ID nativo o huella
                          del evento                 controlada; no basarse
                                                     solo en texto/timestamp

  `channel`               Instagram, Messenger,      Obligatorio
                          Facebook Page, WhatsApp    

  `surface`               comments, messages, feed,  Obligatorio
                          story, leadgen, etc.       

  `mechanism`             DM, comentario, story      Puede ser desconocido
                          reply, ad referral, botón, inicialmente
                          QR, etc.                   

  `event_type`            Tipo de notificación       Conservar nombre nativo
                          recibido                   y versión

  `actor_id`              Remitente con ámbito       Nunca asumir identidad
                                                     global

  `recipient_id`          Cuenta/activo receptor     Mantener ámbito del
                                                     activo

  `conversation_id`       Hilo, si existe            Opcional según
                                                     canal/evento

  `message_id` /          ID de interacción          Mantener el campo nativo
  `comment_id`                                       

  `media_id` / `post_id`  Referencia al contenido    Nullable; no inventar
  / `story_id`                                       

  `ad_id` / `creative_id` Referencias                Nullable
  / `lead_id`             publicitarias/formulario   

  `text`                  Texto del usuario o        No reemplazar con
                          comentario                 caption de publicación

  `attachments`           Medios y referencias       Conservar tipo, ID, URL
                          compartidas                y metadatos disponibles

  `referral`              Contexto de anuncio/origen Conservar payload
                                                     original

  `occurred_at`           Fecha de origen            Diferenciar del momento
                                                     de recepción

  `received_at`           Fecha de recepción         Usar para orden y
                                                     diagnóstico

  `raw_payload_ref`       Referencia al payload      Persistencia/auditoría
                          original                   

  `enrichment[]`          Datos recuperados después  Incluir API, versión,
                                                     campos, hora y resultado

  `context_status`        complete / partial /       Estado explícito
                          unavailable / expired /    
                          error                      

  `confidence`            Confianza de asociación    No convertir confianza
                                                     en certeza

  `missing_fields[]`      Datos que no llegaron o no Diferenciar ausente,
                          pudieron consultarse       denegado y expirado
  ---------------------------------------------------------------------------

## 9.3 Reglas de persistencia

-   Guardar el payload bruto antes de transformarlo.
-   Conservar IDs con su namespace/ámbito de canal.
-   Diferenciar evento duplicado, evento fuera de orden y reintento de
    procesamiento.
-   Registrar cada consulta de enriquecimiento sin sobrescribir la
    fuente original.
-   Guardar fecha de captura y vigencia de URLs/medios.
-   Aplicar política de retención diferente a mensajes, leads, datos
    personales y metadatos públicos.
-   No registrar datos innecesarios ni secretos en logs.

## 9.4 Niveles de confiabilidad del contexto

  -----------------------------------------------------------------------
  Nivel                   Definición              Uso permitido
  ----------------------- ----------------------- -----------------------
  A — Directo           El webhook trae ID      Responder sobre ese
                          estable del             evento, tras verificar
                          objeto/interacción      vigencia y permisos

  B — Recuperado        Consulta posterior      Usar con procedencia y
                          devuelve caption,       fecha de consulta
                          permalink, creatividad  
                          o lead data             

  C — Parcial           Falta `ad_id`,          Responder solo con
                          creatividad dinámica,   datos conocidos o pedir
                          URL expirada o          aclaración
                          contenido compartido    
                          incompleto              

  D — No disponible     Superficie no           No inventar; pedir
                          soportada, tercero no   contexto o derivar
                          autorizado, historia    
                          expirada o ID no        
                          recuperable             
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 10. Arquitectura conceptual propuesta

La arquitectura debe desacoplar el núcleo conversacional de las
particularidades de cada API. La siguiente estructura es una propuesta
conceptual; no impone lenguaje, framework, base de datos ni proveedor de
IA.

## 10.1 Componentes

1.  **Adaptadores de canal:** Instagram Webhooks, Facebook Page
    Webhooks/Messenger, WhatsApp Cloud API futuro y consumidores de
    Marketing API/Lead Ads.
2.  **Validación e ingesta:** verificar firma/origen, responder
    rápidamente al callback, persistir payload bruto y publicar a una
    cola.
3.  **Inbox e idempotencia:** deduplicar por IDs nativos y huellas
    controladas; manejar reintentos y eventos fuera de orden.
4.  **Normalización:** construir contrato común manteniendo referencias
    nativas.
5.  **Moderación:** evaluar comentarios y ejecutar acciones tipadas con
    auditoría independiente del diálogo.
6.  **Resolución de contexto:** consultar Graph API/Marketing API solo
    cuando sea necesario; cachear por objeto y aplicar TTL.
7.  **Repositorio de contenido:** conservar metadatos de publicaciones,
    anuncios, historias, creatividades y vínculos institucionales.
8.  **Resolución académica:** relacionar contexto Meta con catálogo
    institucional (WordPress u otra fuente aprobada).
9.  **Motor de intención y diálogo:** seleccionar flujos, solicitar
    aclaraciones, responder o abstenerse.
10. **Política de canal:** comprobar ventana, opt-in, plantilla,
    capacidad de envío y elegibilidad.
11. **Derivación humana:** cola/estado/responsable y exclusión mutua
    bot-operador.
12. **Outbox y presentadores:** enviar por canal, registrar resultado y
    evitar reenvíos no controlados.
13. **Auditoría y observabilidad:** decisiones, endpoint, request ID,
    latencia, errores, cuotas y backlog.
14. **Seguridad y privacidad:** secretos, roles, cifrado, minimización y
    retención.

## 10.2 Diagrama de componentes

```mermaid
flowchart LR
    subgraph META[Plataformas Meta]
      IG[Instagram]
      FB[Facebook Pages / Messenger]
      WA[WhatsApp - futuro]
      ADS[Marketing API / Lead Ads]
    end
    IG --> ADP[Adaptadores de canal]
    FB --> ADP
    WA --> ADP
    ADS --> ENR[Enriquecimiento contextual]
    ADP --> ING[Validación e ingesta]
    ING --> INB[(Inbox / eventos)]
    INB --> NOR[Normalización]
    NOR --> MOD[Moderación de comentarios]
    NOR --> CTX[Resolución de contexto]
    CTX --> METAAPI[Graph API / Marketing API]
    CTX --> CAT[Catálogo de contenido]
    CAT --> WP[Fuente académica institucional]
    MOD --> AUD[(Auditoría)]
    CTX --> INT[Motor de intención y diálogo]
    INT --> HUM[Atención humana]
    INT --> POL[Política de canal]
    POL --> OUT[(Outbox)]
    OUT --> PRES[Presentadores de canal]
    PRES --> META
    INT --> AUD
    PRES --> AUD
```

## 10.3 Separación de responsabilidades y límites

-   Los adaptadores conocen los payloads y endpoints de su canal; el
    dominio no debe importar SDKs de Meta.
-   El motor conversacional recibe un contexto verificado, no un JSON
    arbitrario de webhook.
-   La moderación puede actuar aunque no exista intención
    conversacional.
-   La política de canal puede impedir un envío aunque la respuesta esté
    bien construida. La aplicación debe controlar ventanas, plantillas y
    opt-in por canal; los límites de llamadas/mensajes son específicos
    de producto y cuenta, no un único límite global.
-   La fuente académica institucional es la autoridad para datos de
    posgrados y seminarios; Meta no debe convertirse en fuente de verdad
    académica.
-   Las operaciones de escritura externas deben tener idempotencia,
    estado incierto y conciliación; no asumir exactly-once si el
    proveedor no lo garantiza.

## 10.4 Estados conversacionales y transaccionales

El estado de conversación y el estado de un posible pedido/registro no
deben fusionarse en una máquina cartesiana gigante. Se recomienda
mantener ejes separados y relacionarlos mediante invariantes y eventos.

Estados conversacionales conceptuales:

-   `Nueva`
-   `ContextoPendiente`
-   `ContextoResuelto`
-   `AclaracionPendiente`
-   `IntencionIdentificada`
-   `RespuestaPreparada`
-   `EnvioPendiente`
-   `EsperandoUsuario`
-   `AtencionHumana`
-   `Pausada`
-   `Cerrada`

Si se habilita un flujo de registro/captura, tendrá su propia máquina de
estados (selección, recopilación, revisión, edición, confirmación,
registro, incierto, registrado, cancelado, expirado). Este flujo no se
activa por un simple saludo o consulta informativa.

## 10.5 Diagrama de estados conversacionales

```mermaid
stateDiagram-v2
    [*] --> Nueva
    Nueva --> ContextoPendiente: evento normalizado
    ContextoPendiente --> ContextoResuelto: evidencia suficiente
    ContextoPendiente --> AclaracionPendiente: contexto parcial/ambiguo
    ContextoPendiente --> AtencionHumana: contexto no recuperable y crítico
    AclaracionPendiente --> ContextoPendiente: respuesta del usuario
    ContextoResuelto --> IntencionIdentificada
    IntencionIdentificada --> RespuestaPreparada: intención atendible
    IntencionIdentificada --> AtencionHumana: fuera de alcance/sensible
    RespuestaPreparada --> EnvioPendiente: política de canal permite
    RespuestaPreparada --> EsperandoUsuario: requiere aclaración
    EnvioPendiente --> EsperandoUsuario: envío aceptado
    EnvioPendiente --> Pausada: ventana cerrada/error/política
    EsperandoUsuario --> ContextoPendiente: nuevo mensaje
    AtencionHumana --> Pausada: operador toma el hilo
    Pausada --> ContextoPendiente: reactivación autorizada
    EsperandoUsuario --> Cerrada: cierre por política/tiempo
    Cerrada --> [*]
```

------------------------------------------------------------------------

# 11. Diagramas: notación, niveles y herramientas

## 11.1 Enfoque incremental

Los diagramas deben presentarse en niveles progresivos, de forma que una
persona pueda comprender primero el sistema general y luego profundizar
sin enfrentarse de entrada a un diagrama enorme.

  -----------------------------------------------------------------------
  Nivel                   Pregunta                Diagramas recomendados
  ----------------------- ----------------------- -----------------------
  L0 — Contexto         ¿Qué actores y sistemas C4 Context, mapa de
                          interactúan?            actores y canales

  L1 — Flujo global     ¿Qué ocurre desde que   Árbol de decisión
                          llega una interacción   macro, BPMN o actividad
                          hasta que se responde?  UML

  L2 — Por canal        ¿Cómo cambia el flujo   Árboles de decisión por
                          según Instagram,        canal, secuencia, DFD
                          Facebook, Messenger o   
                          WhatsApp?               

  L3 — Por capacidad    ¿Cómo funciona          Máquinas de estado,
                          moderación, contexto,   actividad UML, BPMN
                          intención, handoff o    
                          seguimiento?            

  L4 — Contrato         ¿Qué datos entran/salen Diagrama de
                          y qué APIs se invocan?  clases/dominio, ER,
                                                  secuencia, tablas de
                                                  contrato
  -----------------------------------------------------------------------

## 11.2 Tipos de diagramas útiles

-   **Árboles de decisión:** decisiones condicionales, fallbacks,
    límites de API, respuesta o derivación. Deben ser el formato
    preferido para explicar lógica ramificada.
-   **BPMN:** procesos institucionales con participantes, tareas,
    eventos, compuertas exclusivas/paralelas y excepciones.
-   **UML Activity:** flujo de control, decisiones, merges, forks/joins
    y carriles de responsabilidad.
-   **UML State Machine:** ciclo de vida de comentarios, conversaciones,
    handoff, pedidos y estados de envío.
-   **UML Sequence:** orden temporal entre Meta, adaptador, Graph API,
    motor, WordPress, operador y usuario.
-   **C4 Context / Container / Component:** límites del sistema,
    servicios, dependencias y responsabilidades.
-   **Diagrama de dominio / clases / ER:** entidades, identificadores,
    cardinalidades y relaciones con el catálogo institucional.
-   **DFD:** movimiento de datos, almacenamiento, fuentes y límites de
    confianza.
-   **Matriz de trazabilidad:** relación requisito → API → componente →
    caso de prueba → evidencia.
-   **ADR (Architecture Decision Record):** registrar decisiones,
    alternativas, motivos, impacto y fecha.

## 11.3 Leyenda de símbolos

  -----------------------------------------------------------------------
  Símbolo / forma         Significado             Uso recomendado
  ----------------------- ----------------------- -----------------------
  Óvalo / terminador      Inicio o fin            Inicio de evento, final
                                                  de flujo

  Rectángulo              Actividad o proceso     Validar, consultar,
                                                  normalizar, responder

  Rectángulo con doble    Subproceso o función    Moderación, resolución
  borde                   compuesta               de contexto, motor de
                                                  diálogo

  Rombo                   Decisión / compuerta    ¿Hay `ad_id`?,
                          exclusiva (XOR)         ¿contexto suficiente?,
                                                  ¿comentario ofensivo?

  Rombo con `+`           Compuerta paralela      Procesos que pueden
                          (AND)                   ejecutarse en paralelo

  Rombo con `O`           Compuerta inclusiva     Una o varias rutas
                          (OR)                    pueden activarse

  Paralelogramo           Entrada/salida de datos Payload recibido,
                                                  respuesta enviada

  Cilindro                Almacén persistente     Base de datos, inbox,
                                                  outbox, catálogo

  Círculo                 Evento intermedio       Webhook, postback,
                                                  respuesta, timeout

  Documento               Artefacto/documento     Payload, registro de
                                                  auditoría, política

  Flecha continua         Flujo de control        Secuencia de pasos

  Flecha discontinua      Mensaje, evento         Webhook, llamada
                          asíncrono o dependencia externa, señal de
                                                  observabilidad

  Carriles (swimlanes)    Responsabilidad/actor   Meta, adaptador,
                                                  moderación, bot,
                                                  operador

  Marco de sistema        Límite de confianza o   Meta Platform, FLACSO,
                          sistema externo         proveedor LLM

  Estado + transición     Estado y evento que lo  `PendienteRevision` →
                          cambia                  `Oculto`
  -----------------------------------------------------------------------

En UML Activity deben distinguirse decision/merge de fork/join. En BPMN,
usar gateways XOR/AND/OR y eventos de mensaje/temporizador cuando
corresponda. No usar el mismo rombo indistintamente para decisiones y
paralelismo.

## 11.4 Herramientas recomendadas

**Propuesta de trabajo:**

-   **Mermaid dentro de Markdown** para árboles de decisión, flujos,
    secuencias y estados sencillos que deben versionarse junto con la
    documentación.
-   **PlantUML** cuando se necesite una notación UML más formal y
    precisa, especialmente para state machines, secuencias y
    componentes.
-   **diagrams.net (draw.io)** para diagramas que requieran edición
    visual manual, composición más elaborada o revisión con personas no
    técnicas.

La herramienta definitiva no queda cerrada por este documento. La
recomendación es mantener el texto fuente del diagrama en el repositorio
y exportar imágenes para PDF; evitar que el PDF sea la única versión
editable.

------------------------------------------------------------------------

# 12. Seguridad, privacidad y operación

## 12.1 Ingesta segura y resiliente

-   Verificar la firma/autenticidad del webhook con el mecanismo
    correcto del producto; no confundir HMAC de webhook con
    `appsecret_proof`.
-   Responder rápido al callback y procesar en segundo plano cuando
    corresponda.
-   Persistir el payload bruto antes de procesar.
-   Deduplicar por IDs nativos y claves de idempotencia; tolerar
    reintentos y eventos fuera de orden.
-   Separar inbox (eventos recibidos) y outbox (mensajes/acciones a
    enviar) cuando el diseño transaccional lo justifique.
-   No prometer exactly-once extremo a extremo sin soporte explícito de
    idempotencia/consulta del proveedor.

## 12.2 Privacidad y minimización

-   Definir propósito y base institucional para cada dato personal
    recibido.
-   Recuperar y persistir solo los campos necesarios para responder o
    ejecutar una acción autorizada.
-   Separar metadatos públicos de publicaciones y creatividades de datos
    personales de DMs y formularios.
-   Definir retención, exportación y eliminación para mensajes, leads,
    adjuntos y auditoría.
-   Mantener tokens y secretos en un gestor apropiado; nunca en logs ni
    en documentos.
-   No utilizar conversaciones reales para entrenamiento ni exportarlas
    a proveedores externos sin autorización y política de privacidad
    explícita. Este punto proviene del plan técnico histórico y requiere
    validación institucional para el nuevo diseño. \[S5\]

## 12.3 Observabilidad y auditoría

Registrar como mínimo:

-   Identificador de evento y canal, sin exponer datos personales
    innecesarios.
-   Resultado de validación, deduplicación y normalización.
-   Decisiones de moderación, motivo y acción ejecutada.
-   APIs consultadas, versión, campos solicitados, status code, request
    ID y latencia.
-   Estado de contexto (directo, recuperado, parcial, no disponible,
    expirado).
-   Intención seleccionada, resultado y regla/política aplicada.
-   Respuesta preparada, estado de envío y recibos del canal.
-   Derivación humana, responsable, pausa y reactivación.
-   Consumo de límites, errores de token, reintentos y backlog.

Las métricas deben evitar incluir texto completo, correo o teléfono
cuando no sean necesarios. Deben existir alertas por caída de webhook,
expiración de tokens, aumento de errores, backlog y fallos de envío.

------------------------------------------------------------------------

# 13. Plan de validación y evolución

El plan debe comenzar por comprobar lo que Meta realmente entrega y qué
permisos tiene FLACSO. No se debe implementar una promesa funcional
antes de validar su soporte.

## Fase 0 — Inventario de activos, permisos y versión

1.  Confirmar propietario de la app, negocio, cuenta profesional de
    Instagram, Páginas, cuenta publicitaria, WABA y números de teléfono.
2.  Identificar modalidad de login por integración (Instagram Login,
    Facebook Login o ambas).
3.  Registrar host, versión Graph API, tipo de token, permisos y activos
    asociados por operación.
4.  Confirmar App Review, Advanced Access, verificación del negocio,
    tareas de Página y Leads Access Manager.
5.  Confirmar campos de webhook suscritos y suscripciones por activo.
6.  Confirmar almacenamiento/rotación de secretos y mecanismo de
    verificación de webhooks.

**Salida:** matriz real de acceso por cuenta × canal × evento ×
operación.

## Fase 1 — Pruebas funcionales con cuentas de ensayo

  -----------------------------------------------------------------------
  Canal                               Casos mínimos
  ----------------------------------- -----------------------------------
  Instagram comentarios               Comentario orgánico, post
                                      promocionado, anuncio dinámico,
                                      mención en comentario,
                                      ocultar/mostrar, eliminar,
                                      comentario propio y comentarios en
                                      Reel (para comprobar
                                      ausencia/presencia)

  Instagram mensajes                  DM de texto, imagen, vídeo,
                                      archivo, audio, post compartido,
                                      Reel compartido, respuesta a
                                      historia propia, mención de
                                      historia de tercero,
                                      botón/icebreaker y respuesta rápida

  Instagram login                     Comparar payloads, hosts, IDs y
                                      campos con Instagram Login vs
                                      Facebook Login

  Facebook Pages                      Publicación nueva, comentario,
                                      respuesta pública, ocultar/mostrar,
                                      eliminación, bloqueo, mensaje
                                      entrante, postback, referral y
                                      handoff

  WhatsApp                            Texto, imagen, vídeo, audio,
                                      documento, ubicación, botón, lista,
                                      Click-to-WhatsApp, statuses y
                                      respuesta dentro/fuera de ventana

  Lead Ads                            Completar Instant Form, recibir
                                      `leadgen`, consultar `leadgen_id`,
                                      recuperar `field_data`, probar
                                      permisos y casos sin `ad_id`

  Marketing API                       Ad, AdSet, Campaign, AdCreative,
                                      `effective_object_story_id`,
                                      `effective_instagram_media_id`,
                                      `asset_feed_spec` y campos ausentes
  -----------------------------------------------------------------------

Cada prueba debe conservar payload anonimizado, ID sintético, versión,
permisos, resultado y evidencia. No usar cuentas reales de producción
sin autorización específica.

## Fase 2 — Pruebas de contexto y reposts

1.  Publicación orgánica y promocionada con referencia directa.
2.  Anuncio dinámico con y sin `ad_id`.
3.  Historia propia con respuesta y recuperación inmediata.
4.  Historia de tercero que menciona/republica contenido de FLACSO.
5.  Reel como medio consultable, comentario en Reel y Reel compartido
    por DM.
6.  Post/Reel compartido por DM con referencias parciales.
7.  Publicación compartida/repost en Facebook e Instagram.
8.  Publicación colaborativa.
9.  Relación del contenido con oferta institucional y caso ambiguo con
    más de un candidato.

**Salida:** matriz de campos confirmados/no confirmados y reglas de
confianza para cada escenario.

## Fase 3 — Validación de moderación

-   Construir corpus de prueba sintético con spam, enlaces maliciosos,
    insultos, amenazas, críticas legítimas, reclamos, ironía, ambigüedad
    y comentarios mixtos.
-   Definir política editorial, categorías, severidad, umbrales,
    acciones permitidas y revisión humana.
-   Probar que las críticas legítimas no se oculten por ser negativas.
-   Probar reversión de ocultamiento, eliminación controlada y
    auditoría.
-   Verificar que la moderación funcione sin motor conversacional.

## Fase 4 — Validación de conversación y canales

-   Probar consulta ambigua «Info»/«Precios» con y sin contexto de
    publicación.
-   Probar referencia explícita a otra oferta y cambio de tema.
-   Probar varios programas en un mismo mensaje.
-   Probar datos institucionales ausentes o contradictorios.
-   Probar derivación humana y bloqueo de respuestas automáticas
    mientras el operador controla el hilo.
-   Verificar ventanas de mensajería, plantillas, opt-in y restricciones
    de cada canal.

## Fase 5 — Pruebas no funcionales y aceptación

-   Duplicados, retrasos, eventos fuera de orden, reintentos y
    desconexiones.
-   Expiración de tokens y respuestas 4xx/5xx.
-   Latencia desde webhook hasta respuesta, tasa de errores, backlog,
    rate limits y recuperación de contexto.
-   No enviar fuera de ventana; no responder durante handoff; no
    ejecutar moderación destructiva sin política y auditoría.
-   Aprobación de retención, acceso, exportación y eliminación de datos
    personales.

## Fase 6 — Activación gradual

La activación por canal/cuenta debe ser una decisión autorizada. Primero
staging y cuentas de ensayo; después canary o activación gradual;
rollback preparado. No se debe desplegar ni activar producción
automáticamente por completar una fase documental.

------------------------------------------------------------------------

# 14. Contradicciones, decisiones abiertas y riesgos

## 14.1 Contradicciones documentales detectadas

  ---------------------------------------------------------------------------------
  Tema              Documento/afirmación   Corrección o      Tratamiento
                    anterior               estado            
                                           consolidado       
  ----------------- ---------------------- ----------------- ----------------------
  Ventana de        El documento           El informe        Adoptar 24 h como
  Instagram         conceptual inicial     técnico           hipótesis de diseño
  Messaging         mencionaba una ventana consolidado       documentada; validar
                    de 7 días para         posterior indica  versión/política
                    Instagram              ventana estándar  vigente antes de
                                           de 24 horas para  producción. No
                                           Instagram         reutilizar 7 días como
                                           Messaging y       regla general
                                           Messenger         

  Private Reply de  Un borrador anterior   Es una            Verificar en la
  Facebook          mencionaba una         capacidad/regla   referencia vigente
                    respuesta privada      específica        antes de
                    dentro de 7 días       distinta de la    implementarla; no
                                           ventana estándar  confundirla con la
                                           de DM; el informe ventana de Messenger
                                           técnico           
                                           consolidado no la 
                                           desarrolla como   
                                           regla general     

  Comentarios en    Algunas formulaciones  La documentación  Separar lectura del
  Reels             anteriores sugerían    de Webhooks       objeto Reel de
                    que el objeto Reel se  consultada indica recepción/moderación
                    podía consultar y      que Reels no      de comentarios; probar
                    tratar comentarios     están soportados  la API por separado
                                           por `comments`    

  Acceso de la app  Un borrador asumía que El informe        Levantar inventario
                    la app ya tenía        consolidado       real; no declarar
                    permisos requeridos    advierte que los  capacidad habilitada
                                           permisos,         por la sola existencia
                                           Advanced Access,  del endpoint
                                           activos y tokens  
                                           no están          
                                           confirmados       

  Versión Graph API Algunas páginas        Diferencia        Confirmar en
                    consultadas mostraban  documental no     Explorer/changelog
                    `v27.0`; changelog     resuelta          antes de fijar versión
                    mostraba `v26.0` como                    productiva
                    último lanzamiento                       
                    fechado                                  

  Lead Ads y 90     La fórmula de rate     No es garantía de Recuperar
  días              limit usa leads de     retención del     inmediatamente y no
                    últimos 90 días        lead por 90 días  inferir retención

  Historia de       El borrador conceptual `/stories` de     Tratar como
  terceros          sugería recuperar      FLACSO no         referencia/mención
                    historia reenviada por devuelve          recibida; no prometer
                    ID                     historias creadas imagen o contenido
                                           por terceros al   completo
                                           republicar        
  ---------------------------------------------------------------------------------

## 14.2 Decisiones abiertas

1.  ¿Cuál será el canal de lanzamiento inicial exacto: Instagram
    únicamente o Instagram + Facebook Pages/Messenger?
2.  ¿Qué cuenta profesional, Página y app de Meta son las propietarias
    de la integración?
3.  ¿Se utilizará Instagram Login, Facebook Login o ambos?
4.  ¿Qué versión Graph API quedará fijada y quién será responsable de su
    actualización?
5.  ¿Qué permisos, Advanced Access, App Review y tareas están
    efectivamente habilitados?
6.  ¿Cuál es la política editorial de censura: categorías, severidad,
    umbrales, lista de expresiones y acciones automáticas?
7.  ¿Cuándo se responde públicamente y cuándo por privado a un
    comentario?
8.  ¿Qué reglas exactas de Private Reply aplican por canal y versión?
9.  ¿Cómo se resuelven publicaciones compartidas/repost en Instagram y
    Facebook?
10. ¿Qué nivel de multimedia se almacenará y por cuánto tiempo?
11. ¿Cuál será la fuente institucional y el contrato para vincular
    contenido Meta con posgrados/seminarios?
12. ¿Qué política institucional rige la información de aranceles y la
    captura de datos personales? Los antecedentes del plan técnico
    anterior no se consideran confirmados aquí.
13. ¿Cuál será el mecanismo real de atención humana y cómo se detectará
    la intervención del operador?
14. ¿WhatsApp se implementará después? ¿Qué número y modalidad de
    coexistencia se usarán?
15. ¿Lead Ads forma parte del alcance o se mantiene como integración
    independiente?
16. ¿Qué herramienta de diagramación se adopta como estándar del
    repositorio?

## 14.3 Riesgos principales

-   Diseñar sobre un campo de webhook que no llega en el tipo de anuncio
    o login real.
-   Responder con una oferta equivocada por heredar foco anterior o usar
    similitud temática.
-   Perder contexto de historias por expiración.
-   Confundir un Reel compartido por DM con soporte de comentarios de
    Reels.
-   Suponer que un repost expone la cuenta que lo hizo o el nuevo
    contenido.
-   Ejecutar acciones de moderación destructivas con baja confianza.
-   Responder fuera de ventana o sin plantilla/opt-in cuando
    corresponda.
-   Asociar un lead a una conversación sin identificador compartido.
-   Permitir que bot y operador contesten al mismo tiempo.
-   Almacenar más datos personales o multimedia de los necesarios.

------------------------------------------------------------------------

# 15. Matriz de trazabilidad

  ---------------------------------------------------------------------------------------------
  ID             Requisito/decisión   Fuente principal     Componente      Evidencia/prueba
  -------------- -------------------- -------------------- --------------- --------------------
  REQ-01         Separar origen,      \[S1\]               Contrato de     Casos EN-01...EN-08
                 mecanismo, evento y                       entrada         
                 contexto                                                  

  REQ-02         Normalizar entradas  \[S1\]\[S3\]         Adaptadores /   Payloads por canal
                 sin perder payload                        normalizador    
                 ni IDs nativos                                            

  REQ-03         Moderación           \[S4\]\[S6\]         Moderación      Suite
                 obligatoria de                                            spam/crítica/abuso
                 comentarios                                               

  REQ-04         No censurar críticas \[S4\]               Política        Casos de
                 legítimas por ser                         editorial       crítica/reclamo
                 negativas                                                 

  REQ-05         Resolver contenido   \[S2\]\[S3\]         Context         Matriz de campos y
                 asociado con Graph                        resolver        permisos
                 API/Marketing API                                         

  REQ-06         Diferenciar lectura  \[S2\]\[S3\]         Adaptador IG    Prueba
                 Reel y comentarios                                        webhook/consulta
                 Reel                                                      media

  REQ-07         Tratar historias     \[S2\]\[S3\]         Story resolver  Prueba dentro/fuera
                 como contenido                                            de 24 h
                 efímero                                                   

  REQ-08         Diferenciar repost,  \[S2\]               Context         Casos por tipo de
                 story reshare, DM                         resolver        redistribución
                 share y colaboración                                      

  REQ-09         No reconstruir       \[S2\]\[S3\]         Ads resolver    Caso
                 variante exacta de                                        `asset_feed_spec`
                 anuncio dinámico sin                                      
                 evidencia                                                 

  REQ-10         No unir Lead Ads con \[S3\]               Lead adapter /  Prueba sin ID
                 chat por similitud                        identidad       compartido

  REQ-11         Respetar ventanas de \[S3\]               Política de     Pruebas 24 h /
                 mensajería y opt-in                       canal           templates

  REQ-12         Derivación humana    \[S3\]\[S5\]         Handoff         Prueba bot/operador
                 con exclusión mutua                                       concurrentes

  REQ-13         Registrar            \[S2\]\[S3\]         Repositorio de  Auditoría de
                 procedencia,                              contexto        enriquecimiento
                 confianza y                                               
                 faltantes                                                 

  REQ-14         Diagramas            \[S1\]\[S6\]         Documentación   Revisión de
                 incrementales y con                                       diagramas L0--L4
                 notación                                                  
                 diferenciada                                              

  REQ-15         WhatsApp como canal  \[S1\]\[S3\]\[S4\]   Contrato        Pruebas de
                 futuro sin bloquear                       multicanal      compatibilidad de
                 el primer release                                         esquema
  ---------------------------------------------------------------------------------------------

------------------------------------------------------------------------

# 16. Anexo A — inventario histórico del repositorio

Este anexo registra antecedentes del plan maestro de ingeniería del
09/12/2026. **No constituye una especificación obligatoria del nuevo
diseño.** El usuario indicó que el sistema actual debe servir como
inventario y no como mandato de continuidad. \[S5\]

## 16.1 Evidencia histórica registrada

El plan maestro identifica como repositorio objetivo histórico
`ivan1arriola/flacso-asistente-ia` y como repositorio anterior
`ivan1arriola/anterior_bot_flacso`. A la fecha del informe se citó un
SHA de referencia `3575f6e63023fdda543127a0854a0583d84b79ea`, y un
inventario de 120 issues (97 abiertos y 23 cerrados), más 19 PR
devueltos en la consulta. Son fotografías históricas; no prueban el
estado actual ni el despliegue de producción. \[S5\]

El plan registró una arquitectura Python y hexagonal, un proveedor LLM
mediante adaptador, reglas/búsqueda determinista, catálogo de
plantillas/casos de uso, persistencia y operaciones de registro. También
señaló riesgos como selector de una sola intención, referencias ambiguas
a varios programas, cancelaciones que podían confundirse, confirmaciones
repetidas, extracción parcial de datos y falta de conciliación de
operaciones inciertas. Todo ello es inventario del repositorio y sus
auditorías, no decisión para el sistema nuevo. \[S5\]

## 16.2 Contratos de negocio históricos que requieren confirmación

  -----------------------------------------------------------------------
  Antecedente del plan maestro        Cómo debe tratarse en el nuevo
                                      diseño
  ----------------------------------- -----------------------------------
  WordPress como fuente institucional Fuente candidata; validar contrato,
  de posgrados, seminarios,           taxonomías, vigencia y API
  convocatorias y contenidos          

  Distinción Diploma/Diplomado y      Conservar como advertencia de
  tratamiento específico de Seminario dominio hasta confirmar el modelo
                                      académico vigente

  No mostrar aranceles en chat;       Regla histórica documentada en
  ofrecer envío por correo            `AGENTS.md` según el plan; requiere
                                      confirmación institucional antes de
                                      adoptarla como regla nueva

  No iniciar captura de datos por un  Buen principio de minimización;
  saludo o consulta informativa       confirmar proceso institucional y
                                      consentimiento

  Confirmación explícita,             Requisito transaccional si se
  titular/programa/versión y          decide implementar
  protección frente a doble registro  captación/registro

  Una única escritura institucional   Decisión de arquitectura antigua;
  por flujo, históricamente           no trasladar sin revisión de
  WordPress; no añadir Mautic/Sheets  arquitectura nueva
  directos                            

  No usar conversaciones reales para  Restricción de privacidad
  entrenamiento/exportación sin       relevante; requiere política
  autorización                        institucional explícita

  Suspensión manual de respuestas del Requisito funcional recomendado;
  bot durante intervención humana     validar el canal y el mecanismo de
                                      control

  Python, arquitectura hexagonal y    No vinculante para el greenfield;
  contratos existentes                evaluar de nuevo con criterios
                                      técnicos
  -----------------------------------------------------------------------

## 16.3 Hallazgos de ingeniería que pueden orientar pruebas

El plan histórico proponía evaluar: selección multiintención; resolución
de identidad académica y alias; separación de exploración y pedido;
cancelación de edición frente a cancelación de pedido; idempotencia de
postbacks/confirmaciones; preservación de datos válidos cuando otro
campo es inválido; operación incierta y conciliación; pausa humana; y
pruebas sintéticas de regresión. Son categorías útiles para construir
casos de aceptación nuevos, sin asumir que las causas del repositorio
anterior se mantienen. \[S5\]

------------------------------------------------------------------------

# 17. Anexo B — referencias técnicas de Meta

Las siguientes referencias se consolidan a partir de los documentos
técnicos consultados el 10/12/2026. Verificar siempre la versión vigente
antes de implementar.

  --------------------------------------------------------------------------------------------------------------------------------------------------------------
  ID                      Referencia              URL
  ----------------------- ----------------------- --------------------------------------------------------------------------------------------------------------
  R1                      Graph API —           https://developers.facebook.com/docs/graph-api/
                          documentación general   

  R2                      Graph API — versiones https://developers.facebook.com/docs/graph-api/changelog/versions
                          y changelog             

  R3                      Instagram Webhooks —  https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-instagram
                          campos, requisitos y    
                          limitaciones            

  R4                      Instagram Media —     https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media
                          referencia de campos    
                          del medio               

  R5                      Instagram Comment —   https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-comment
                          referencia,             
                          ocultamiento y          
                          eliminación             

  R6                      Instagram Messaging — https://developers.facebook.com/documentation/business-messaging/instagram-messaging/webhooks
                          webhooks y payloads     

  R7                      Instagram Messaging — https://developers.facebook.com/documentation/business-messaging/instagram-messaging/changelog
                          changelog               

  R8                      Instagram API —       https://developers.facebook.com/docs/instagram/platform/instagram-api/changelog/
                          changelog de Instagram  
                          Login                   

  R9                      Facebook Pages Webhooks https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-pages

  R10                     Object Comments         https://developers.facebook.com/docs/graph-api/reference/object/comments/

  R11                     Comment                 https://developers.facebook.com/docs/graph-api/reference/comment/

  R12                     Messenger Platform —  https://developers.facebook.com/docs/messenger-platform/send-messages/#limits
                          Send API y límites      

  R13                     WhatsApp Business       https://developers.facebook.com/documentation/business-messaging/whatsapp/overview
                          Platform —            
                          documentación general   

  R14                     WhatsApp — webhook    https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages
                          messages y BSUID        

  R15                     WhatsApp — envío y    https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages
                          ventana de servicio     

  R16                     WhatsApp —            https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids
                          Business-Scoped User    
                          IDs                     

  R18                     Marketing API —       https://developers.facebook.com/docs/marketing-api/reference/adcreative/
                          AdCreative              

  R19                     Lead Ads —            https://developers.facebook.com/documentation/ads-commerce/marketing-api/guides/lead-ads/retrieving
                          recuperación de leads   

  R20                     Meta — Technology     https://developers.facebook.com/docs/development/release/tech-providers/
                          Providers y             
                          verificación            

  R21                     Meta — system users,  https://developers.facebook.com/docs/business-management-apis/system-users/install-apps-and-generate-tokens/
                          instalación y tokens    

  R22                     Graph API — usuarios  https://developers.facebook.com/docs/graph-api/reference/page/blocked/
                          bloqueados de Página    
  --------------------------------------------------------------------------------------------------------------------------------------------------------------

Referencias adicionales del documento de contenidos:

  ----------------------------------------------------------------------------------------------------------------------------------------------------------------
  ID                      Tema                    URL
  ----------------------- ----------------------- ----------------------------------------------------------------------------------------------------------------
  F1                      Instagram Webhooks:     https://developers.facebook.com/docs/graph-api/webhooks/getting-started/webhooks-for-instagram
                          `comments`,             
                          `story_insights`,       
                          límites y anuncios      
                          dinámicos               

  F2                      IG Media: campos,       https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media
                          `media_product_type`,   
                          reposts, shares y       
                          collaborators           

  F3                      Marketing API —       https://developers.facebook.com/docs/marketing-api/reference/adcreative/
                          AdCreative              

  F4                      Marketing API — Ad    https://developers.facebook.com/docs/marketing-api/reference/ad-group/

  F5                      Instagram Webhooks      https://developers.facebook.com/docs/graph-api/webhooks/reference/instagram/
                          Reference: mensajes,    
                          adjuntos y              
                          `reply_to.story`        

  F6                      IG User Stories y       https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/stories
                          límites de              
                          republicación           

  F7                      IG Media: condiciones   https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media
                          de `media_url`          

  F8                      Instagram Messaging     https://developers.facebook.com/documentation/business-messaging/instagram-messaging/changelog/
                          changelog: `ig_reel` /  
                          `reel`                  

  F9                      Meta Insights APIs      https://developers.facebook.com/docs/insights/guides/
  ----------------------------------------------------------------------------------------------------------------------------------------------------------------

------------------------------------------------------------------------

# 18. Anexo C — glosario

  -----------------------------------------------------------------------
  Término                             Significado en este documento
  ----------------------------------- -----------------------------------
  API                                 Interfaz de programación que
                                      permite consultar o ejecutar
                                      operaciones en una plataforma

  Webhook                             Notificación enviada por Meta
                                      cuando ocurre un evento suscrito

  Graph API                           API de Meta para consultar y operar
                                      sobre objetos del grafo

  Marketing API                       Superficie de Graph API para
                                      campañas, conjuntos, anuncios y
                                      creatividades

  Ad                                  Objeto de anuncio

  AdCreative                          Objeto que describe la creatividad
                                      y sus activos/configuración

  Asset Feed                          Conjunto de activos que una
                                      creatividad dinámica puede combinar

  IG Media                            Objeto multimedia de Instagram

  PSID                                Page-Scoped ID de un usuario en
                                      Messenger

  WAMID                               Identificador de un mensaje de
                                      WhatsApp

  BSUID                               Business-Scoped User ID de WhatsApp

  Lead Ads                            Formularios instantáneos de Meta
                                      para captación de leads

  Referral                            Metadatos de procedencia, por
                                      ejemplo de un anuncio que abre
                                      mensajería

  Handover                            Mecanismo de transferencia/control
                                      del hilo entre aplicaciones o
                                      agentes

  Inbox / Outbox                      Patrones de persistencia para
                                      eventos recibidos y acciones por
                                      enviar

  Idempotencia                        Propiedad que evita ejecutar más de
                                      una vez una misma acción lógica
                                      ante reintentos

  TTL                                 Tiempo de vida de un dato
                                      almacenado o caché

  C4                                  Modelo de documentación de
                                      arquitectura por contexto,
                                      contenedores, componentes y código

  BPMN                                Notación estándar para modelar
                                      procesos de negocio

  UML                                 Lenguaje de modelado unificado para
                                      estructura y comportamiento de
                                      sistemas
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## Registro de fuentes consolidadas

  ----------------------------------------------------------------------------------------------------------------------------------------------------------------------
  ID                Fuente                                                                                         Alcance incorporado                 Tratamiento
  ----------------- ---------------------------------------------------------------------------------------------- ----------------------------------- -----------------
  S1                `diseno_visual_entradas_bot_meta_flacso_v1_1.pdf` — 6 páginas, versión 1.1                   Origen/mecanismo/evento/contexto;   Integrado en
                                                                                                                   inventario de entradas;             secciones 3, 4, 9
                                                                                                                   inicio/activación/continuación;     y 11
                                                                                                                   contrato común; validación          

  S2                `guia_meta_contenidos_anuncios_historias_reels_reposts_flacso_v2.pdf` — 9 páginas, versión   Contenido asociado; Ad/AdCreative;  Integrado en
                    2.0                                                                                            imágenes e historias; Reels;        secciones 5, 8,
                                                                                                                   reposts, shares y colaboración;     13 y 14
                                                                                                                   recuperación condicional            

  S3                `APIs de Meta para el bot institucional de FLACSO Uruguay — Informe técnico consolidado.pdf`   APIs por canal, autenticación,      Fuente técnica
                    — 19 páginas                                                                                 permisos, moderación, Ads, Lead     consolidada para
                                                                                                                   Ads, matriz de capacidades,         sección 8 y
                                                                                                                   ventanas, arquitectura y validación correcciones de
                                                                                                                                                       precisión

  S4                `Documentación de Bot Asistente IA de FLACSO Uruguay` — informe de investigación editable,   Objetivo, escenarios, moderación,   Base de
                    10/12/2026                                                                                     contexto/intención, funciones,      organización
                                                                                                                   contratos, arquitectura y diálogos  funcional; se
                                                                                                                                                       corrigieron
                                                                                                                                                       afirmaciones
                                                                                                                                                       superadas por S3

  S5                `PLAN-MAESTRO-FLACSO-ASISTENTE-IA.md` — 09/12/2026                                           Auditoría e inventario de           Solo inventario
                                                                                                                   repositorio, contratos históricos,  histórico; no
                                                                                                                   estados, privacidad, idempotencia y impone la
                                                                                                                   plan de ingeniería                  arquitectura al
                                                                                                                                                       sistema nuevo

  S6                Discusión del proyecto del 10/12/2026                                                          Greenfield respecto del sistema     Integrado en
                                                                                                                   actual; moderación obligatoria;     decisiones DEC-01
                                                                                                                   preferencia por árboles de decisión a DEC-08 y
                                                                                                                   y notación más completa             secciones 6 y 11
  ----------------------------------------------------------------------------------------------------------------------------------------------------------------------

**Nota de alcance documental:** la copia duplicada del PDF de diseño
v1.1 se trató como duplicado de archivo, no como una fuente distinta.
Las referencias históricas a versiones, permisos y ventanas se mantienen
trazables y se señalan cuando fueron corregidas o requieren nueva
validación.