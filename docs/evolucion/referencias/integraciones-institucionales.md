# Ecosistema de integraciones de FLACSO Uruguay
## Inventario de repositorios, sistemas externos y contratos de interoperabilidad

**Fecha de relevamiento:** 10 de diciembre de 2026  
**Versión:** 1.0  
**Propósito:** complementar la documentación funcional y técnica del Bot Asistente IA con un mapa de los sistemas institucionales relacionados, sus responsabilidades, integraciones y contratos conocidos.

> **Criterio de lectura.** Este documento se basa en los README, documentos de arquitectura, contratos y archivos de código disponibles en los repositorios GitHub identificados. Distingue entre integración documentada en código, contrato especificado, integración futura y estado que requiere verificación operativa. La presencia de un repositorio o endpoint no demuestra por sí sola que esté desplegado, habilitado o autorizado en producción.

---

# 1. Resumen ejecutivo

El ecosistema FLACSO no es una aplicación única. Está compuesto por sistemas con responsabilidades distintas y varias fuentes de verdad. El diseño de integraciones debe evitar que cada aplicación mantenga copias autoritativas de los mismos datos.

Los límites principales que surgen del relevamiento son:

1. **WordPress** mantiene el catálogo y los datos académicos institucionales que consume el sitio y otras aplicaciones.
2. **El tema Kadence** presenta esos datos; no debe convertirse en dueño de entidades, reglas académicas ni contratos REST.
3. **Preinscripciones** consume el catálogo de WordPress, define los formularios mediante perfiles versionados y registra las postulaciones en Google Sheets; los documentos definitivos se organizan en Google Drive. PostgreSQL conserva estado técnico, perfiles y auditoría, según la revisión arquitectónica.
4. **El Bot Asistente IA** consulta WordPress para responder sobre la oferta y utiliza el puente institucional de consultas para registrar solicitudes de información. No debe escribir directamente en Sheets ni Mautic.
5. **Mautic** es el sistema operativo de comunicaciones existente en los flujos actuales de WordPress; **FLACSO Mailing** documenta una arquitectura de transición hacia un servicio institucional de correo basado en Amazon SES/SNS.
6. **Sala Virtual** integra Zoom y Google Workspace. La app Android consume su API móvil; no accede directamente a PostgreSQL ni a Google Workspace.
7. **Analíticas Web** integra GA4, Search Console, Meta, Editor y Preinscripciones con datos agregados, sin PII.
8. **MCP FLACSO** es un proyecto de especificación. No se debe describir como una integración operativa ya implementada.

La integración del bot con WordPress es directa y relevante; las demás integraciones deben clasificarse según si son dependencias del bot o parte del ecosistema institucional más amplio.

# 2. Inventario de repositorios relevantes

## 2.1 Sistemas centrales

| Repositorio | Responsabilidad identificada | Sistemas externos / relacionados | Lectura para el diseño del bot |
|---|---|---|---|
| [flacso-asistente-ia](https://github.com/ivan1arriola/flacso-asistente-ia) | Bot conversacional Instagram/Messenger, catálogo de respuestas, reglas de conversación y registro de consultas | Meta Graph API, Gemini, WordPress REST, SQL | Sistema objeto de esta documentación. |
| [flacso-wp-plugin](https://github.com/ivan1arriola/flacso-wp-plugin) | Datos institucionales, dominios académicos, formularios, consultas y API REST | WordPress, PostgreSQL para consultas transaccionales, Mautic; contrato con Preinscripciones | Fuente institucional de catálogo y puente de registro de consultas. |
| [flacso-theme-kadence](https://github.com/ivan1arriola/flacso-theme-kadence) | Plantillas y presentación del sitio | Plugin FLACSO; portal de Preinscripciones mediante enlaces | Consumidor del modelo público del plugin; no es propietario de datos académicos. |
| [preinscripcionesFLACSOUY](https://github.com/ivan1arriola/preinscripcionesFLACSOUY) | Plataforma de preinscripción: formularios, validación, administración y persistencia de postulaciones | WordPress REST, Google Sheets, Google Drive, PostgreSQL, Google OIDC | Sistema relacionado con las ofertas; no es el destino de registro del bot para consultas de información. |
| [flacso-formularios](https://github.com/ivan1arriola/flacso-formularios) | Plataforma Django autónoma para formularios versionados y respuestas | PostgreSQL, Mautic, Google Drive/Sheets, importadores WordPress/Editor | Sistema de formularios independiente; no asumir que reemplaza el flujo de Preinscripciones. |
| [flacso-mailing](https://github.com/ivan1arriola/flacso-mailing) | Servicio de comunicaciones transaccionales, seguimiento F1/F2 y campañas | WordPress, Preinscripciones, Amazon SES/SNS; transición desde Mautic/Mailjet | Arquitectura de mensajería institucional y contratos de entrega. |
| [salavirtual-flacsouruguay](https://github.com/ivan1arriola/salavirtual-flacsouruguay) | Gestión de reuniones, monitoreo, asistencia, grabaciones y archivos | Zoom, Google Calendar/Meet/Drive/Gmail, Amazon SES | Sistema institucional separado del bot; fuente de capacidades para futuras integraciones autorizadas. |
| [AppFLACSOAndroid](https://github.com/ivan1arriola/AppFLACSOAndroid) | Cliente Android para asistentes técnicos de Sala Virtual | API móvil de Sala Virtual | Consumidor de API; no accede a la base de datos ni a Google Workspace directamente. |
| [analiticasWebFLACSO](https://github.com/ivan1arriola/analiticasWebFLACSO) | Consolidación de métricas agregadas | GA4, Search Console, Meta, Editor, Preinscripciones | Integración analítica; no debe intercambiar datos personales con el bot. |
| [mcp_FLACSO](https://github.com/ivan1arriola/mcp_FLACSO) | Especificación de acceso institucional mediante MCP | Sistemas FLACSO por determinar | Proyecto de descubrimiento; no hay implementación ni arquitectura aprobada en el README. |

## 2.2 Herramientas y repositorios complementarios

| Repositorio | Rol | Precaución |
|---|---|---|
| [mcp-mautic-flacso](https://github.com/ivan1arriola/mcp-mautic-flacso) | Fork local de servidor MCP para operar Mautic desde agentes de desarrollo; README indica compatibilidad probada con Mautic 6.0.7 | No confundir el MCP local de administración con el backend de producción del bot ni con una API institucional pública. |
| [flacso-zoom-plataforma-web](https://github.com/ivan1arriola/flacso-zoom-plataforma-web) | Plataforma anterior de gestión Zoom | README la declara retirada del uso operativo tras la migración a `flacso-meet`; conservar como referencia histórica. |
| [flacso-inscripciones](https://github.com/ivan1arriola/flacso-inscripciones) | Diseño de una plataforma autónoma de inscripciones con dominio y arquitectura propios | Su README describe WordPress como enlace durante la transición y futuras integraciones; confirmar si reemplaza o convive con `preinscripcionesFLACSOUY` antes de tratarla como sistema activo. |
| [consultas-flacso-uruguay](https://github.com/ivan1arriola/consultas-flacso-uruguay) | Scaffold de migración de Apps Script a Next.js | README lo presenta como scaffold inicial; no atribuirle contratos operativos sin revisar su implementación. |

---

# 3. Mapa de sistemas y relaciones

```mermaid
flowchart TB
    META[Meta: Instagram / Messenger] --> BOT[Bot Asistente IA]
    GEM[Google Gemini] <--> BOT
    WP[WordPress + plugin FLACSO] <--> BOT
    BOT -->|Consulta de información| WP

    WP -->|Catálogo REST de destinos| PRE[Preinscripciones]
    PRE -->|Revalidación de catálogo| WP
    PRE --> SHEETS[Google Sheets]
    PRE --> DRIVE[Google Drive]
    PRE --> PG1[(PostgreSQL técnico)]

    WP -->|Consulta / snapshot / consentimiento| M[Comunicaciones]
    M -->|Mautic: operación actual o transición| MAUTIC[Mautic]
    M --> SES[Amazon SES]
    SES --> SNS[Amazon SNS]

    FORMS[Formularios Django] --> MAUTIC
    FORMS --> DRIVE
    FORMS --> SHEETS
    FORMS --> PG2[(PostgreSQL formularios)]

    SV[Sala Virtual] <--> ZOOM[Zoom API]
    SV <--> GC[Google Workspace]
    SV --> SES
    AND[App Android] -->|HTTPS Bearer| SV

    ANAL[Analíticas Web] <-->|Solo datos agregados| GA4[GA4]
    ANAL <-->|Solo datos agregados| GSC[Search Console]
    ANAL <-->|Solo datos agregados| METAADS[Meta]
    ANAL <-->|Conteos agregados| WP
    ANAL <-->|Conteos agregados| PRE

    MCP[MCP FLACSO: especificación] -.-> WP
    MCP -.-> PRE
    MCP -.-> SV
    MCP -.-> M
```

**Interpretación:** el diagrama representa relaciones documentadas o previstas en los repositorios. Las líneas punteadas de MCP son posibilidades de integración a definir, no conexiones ya desplegadas. El nodo “Comunicaciones” agrupa la arquitectura documentada por FLACSO Mailing y no implica que todos los flujos hayan migrado de Mautic a SES.

# 4. Integración del Bot con WordPress

## 4.1 Responsabilidades

WordPress cumple dos funciones diferenciadas para el bot:

- **Fuente de lectura académica:** programas, ofertas, seminarios, eventos, convenios, preguntas frecuentes y datos de contacto.
- **Puente de escritura de consultas:** recibe una solicitud de más información después de que el bot recopila y confirma los datos necesarios.

El bot no debe replicar reglas académicas ni mantener una copia autoritativa de la oferta.

## 4.2 Lectura del catálogo

El repositorio `flacso-asistente-ia` implementa `WordPressApi` y repositorios de lectura dentro de `infrastructure/wordpress/`.

Características identificadas en código:

- GET JSON contra la REST API de WordPress.
- TTL de caché en proceso: 300 segundos.
- Copia de respaldo (*stale*) permitida hasta 86.400 segundos (24 horas), si existe.
- En caso de fallo, período de enfriamiento de 60 segundos.
- Puede persistir respuestas cacheables en SQL; las búsquedas con texto libre no se guardan en la caché persistente.
- La caché persistente es respaldo técnico, no fuente de verdad.
- Si WordPress no responde y no existe copia dentro del máximo permitido, el bot debe indicar que no pudo consultar el sitio, no inventar datos.

El bot consulta, entre otros, los recursos REST del plugin:

| Recurso | Uso en el bot |
|---|---|
| `/wp-json/flacso/v1/ofertas` | Catálogo de ofertas y abreviaciones oficiales. |
| `/wp-json/flacso/v1/cohortes` | Ocurrencias temporales de ofertas. |
| `/wp-json/flacso/v1/seminarios` | Catálogo de seminarios. |
| `/wp-json/flacso/v1/ediciones` | Ocurrencias temporales de seminarios. |
| Endpoints de eventos, convenios y preguntas frecuentes | Respuestas específicas, según las funciones implementadas en el repositorio. |

El bot aplica reglas de publicación y vigencia para decidir qué mostrar. Para ofertas utiliza la cohorte publicada de mayor numeración; para seminarios, la edición vigente. Si el dato no está publicado, debe expresarlo como no disponible y derivar al contacto institucional, no inferir un valor negativo.

## 4.3 Registro de una consulta

El proceso de pedir más información tiene una secuencia explícita:

```mermaid
flowchart TD
    A[Usuario solicita más información] --> B{¿Hay una única oferta identificada?}
    B -- No --> C[Solicitar aclaración]
    C --> B
    B -- Sí --> D[Recopilar los datos requeridos]
    D --> E[Mostrar resumen de la solicitud]
    E --> F{¿Confirma?}
    F -- Corregir --> D
    F -- Cancelar --> G[Finalizar sin registrar]
    F -- Sí --> H[Enviar registro autenticado a WordPress]
    H --> I{¿WordPress confirma el registro?}
    I -- Sí --> J[Confirmar registro al usuario]
    I -- No / incierto --> K[Informar que no se pudo confirmar]
```

Reglas relevantes:

- Los precios no se comunican en el chat; se envían por correo a través del flujo institucional.
- La IA interpreta la respuesta y completa parámetros; el código valida y ejecuta el caso de uso.
- La escritura se realiza en WordPress mediante `WordPressRegistroConsultas` cuando está configurado `FLACSO_INQUIRIES_TOKEN`.
- Sin ese token, el bot utiliza `SimuladorRegistroConsultas`: modo de prueba, sin registro institucional ni envío real.
- La confirmación al usuario debe reflejar el resultado real de la operación. Un timeout no debe presentarse como registro exitoso.
- El diseño del bot mantiene una sola escritura institucional por flujo; no debe agregar escrituras directas a Mautic o Sheets.

## 4.4 Separación de responsabilidades

```mermaid
flowchart LR
    subgraph BOT[flacso-asistente-ia]
      APP[Casos de uso / reglas]
      WPREAD[Adaptador WordPress de lectura]
      WPWRITE[Adaptador de registro]
      APP --> WPREAD
      APP --> WPWRITE
    end
    subgraph SITE[WordPress]
      REST[REST API pública]
      INQ[Puente autenticado de consultas]
      DATA[(Catálogo y consultas)]
      REST --> DATA
      INQ --> DATA
    end
    WPREAD -->|GET| REST
    WPWRITE -->|POST autenticado| INQ
```

El dominio y la aplicación del bot no deben importar SDK de WordPress, Gemini ni Meta. Los adaptadores implementan los puertos definidos hacia adentro.

**Fuentes de repositorio:**
- [README del bot](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/README.md)
- [Arquitectura del bot](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/docs/arquitectura.md)
- [Implementación de WordPressApi](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/src/asistente/infrastructure/wordpress/api.py)
- [API académica del plugin](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/API.md)
- [Guía técnica del plugin](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/docs/desarrollo/plugin.md)

---

# 5. WordPress y Preinscripciones

## 5.1 Fuente de verdad y límites

El contrato documentado establece una separación clara:

| Dato o responsabilidad | Sistema propietario |
|---|---|
| Ofertas, programas y tipos académicos | WordPress |
| Cohortes y ediciones | WordPress |
| Apertura/cierre de preinscripciones | WordPress |
| Orientaciones y menciones disponibles | WordPress |
| Perfil de formulario, campos técnicos y validaciones | Aplicación de Preinscripciones |
| Versiones inmutables de perfiles y snapshots | PostgreSQL de Preinscripciones |
| Persistencia final de postulaciones | Google Sheets |
| Documentos definitivos | Google Drive |
| Caché y estado técnico | PostgreSQL de Preinscripciones |

La documentación de integración aclara que WordPress no define tipos HTML, expresiones regulares, nombres de columnas de Sheets ni validaciones estructurales del formulario. Esas reglas pertenecen a Preinscripciones.

## 5.2 Contrato de catálogo

Endpoint documentado y presente en el plugin:

`GET https://flacso.edu.uy/wp-json/flacso/v1/preinscripciones`

Propiedades:

- GET público de solo lectura para el catálogo.
- Respuesta cacheable públicamente durante 60 segundos.
- Incluye destinos de ofertas/cohortes y seminarios/ediciones, abiertos y cerrados, junto con su configuración efectiva, revisión canónica (`configRevision`), orientaciones, menciones y enlaces.
- Los correos internos de notificación no se exponen públicamente: requieren `Authorization: Bearer <FLACSO_PREINSCRIPCIONES_CATALOG_TOKEN>`.
- La respuesta autenticada que incluye esos correos utiliza `Cache-Control: private, no-store`.
- Un token inválido o no configurado produce `401`.

Preinscripciones vuelve a consultar WordPress antes de aceptar el envío y verifica el destino y su revisión. Si cambió el catálogo o la revisión mientras el usuario completaba el formulario, el envío puede rechazarse con `409 Conflict (STALE_REVISION)`.

## 5.3 Perfiles versionados

La documentación más reciente de `preinscripcionesFLACSOUY` indica que la estructura técnica del formulario dejó de configurarse por cohorte en WordPress. Los perfiles versionados se gestionan en PostgreSQL por tipo de oferta (`maestria`, `especializacion`, `diplomado`, `diploma`, `seminar`).

Esto implica:

- WordPress decide qué destino académico existe y si está abierto.
- Preinscripciones decide qué campos, pasos, documentos y validaciones componen el formulario.
- Cada envío conserva un snapshot del perfil aplicado.
- Un cambio de revisión durante el llenado impide registrar silenciosamente contra una configuración obsoleta.

## 5.4 Persistencia Google

La arquitectura de Preinscripciones documenta:

- Un Spreadsheet por destino (cohorte o edición).
- Columnas identificadas por encabezados estables, nunca por posición.
- Se permiten reordenamientos y columnas manuales sin romper el contrato.
- Los documentos se cargan primero en almacenamiento temporal y luego en Drive.
- Sheets y Drive deben completar el proceso antes de confirmar el envío.
- Si Drive o Sheets falla, se conserva el archivo temporal para diagnóstico y no se confirma la preinscripción como completada.

```mermaid
sequenceDiagram
    participant U as Usuario
    participant P as Preinscripciones
    participant W as WordPress REST
    participant DB as PostgreSQL
    participant D as Google Drive
    participant S as Google Sheets
    U->>P: Abre destino y completa formulario
    P->>W: GET catálogo / revisión
    W-->>P: Destino, estado y configRevision
    P->>DB: Carga perfil versionado y snapshot
    U->>P: Envía formulario y documentos
    P->>W: Revalida destino y revisión
    W-->>P: Estado vigente
    P->>D: Guarda documentos definitivos
    P->>S: Inserta fila según encabezados
    S-->>P: Confirmación
    P-->>U: Preinscripción confirmada
```

**Fuentes:**
- [README de Preinscripciones](https://github.com/ivan1arriola/preinscripcionesFLACSOUY/blob/main/README.md)
- [Integración WordPress–Preinscripciones](https://github.com/ivan1arriola/preinscripcionesFLACSOUY/blob/main/docs/INTEGRACION_WORDPRESS.md)
- [Arquitectura de Preinscripciones](https://github.com/ivan1arriola/preinscripcionesFLACSOUY/blob/main/docs/ARQUITECTURA.md)
- [Contrato REST del plugin](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/API.md)

---

# 6. WordPress, Mautic y FLACSO Mailing

## 6.1 Flujo operativo documentado en WordPress

El README del plugin establece que Mautic es el canal operativo de comunicaciones: WordPress guarda la consulta, sincroniza el contacto y lo incorpora a la campaña configurada. Los correos, seguimientos y automatizaciones se definen en Mautic.

El contrato de datos WordPress → Mautic separa:

- **Acuse transaccional:** snapshot inmutable de una consulta y tokens de esa entrega.
- **Marketing posterior:** perfil estable, etiquetas y pertenencia a campaña, únicamente cuando existe consentimiento verificable.

La consulta concreta no debe convertirse en campos mutables del contacto. El texto libre de consulta queda fuera del contrato de Mautic.

El consentimiento comercial requiere conjuntamente `granted`, `acceptedAt`, `source` y `textVersion`. La ausencia de consentimiento no debe impedir el acuse transaccional de la consulta, pero sí debe impedir incorporar a la persona a una campaña de marketing.

## 6.2 FLACSO Mailing como arquitectura de transición

El repositorio `flacso-mailing` documenta un servicio institucional para:

- mensajes transaccionales;
- seguimiento académico F1/F2;
- campañas masivas;
- plantillas y versiones;
- estados de entrega y reintentos;
- integración con Amazon SES y SNS.

El contrato documentado involucra:

- WordPress (`flacso-wp-plugin`) como emisor de consultas y snapshots.
- Preinscripciones (`preinscripcionesFLACSOUY`) como origen de eventos de inscripción y fuente de revalidación.
- FLACSO Mailing como receptor de eventos, orquestador y persistencia de entregas.
- Amazon SES como transporte de correo.
- Amazon SNS como fuente de eventos de entrega y rebotes.

## 6.3 Contrato de consulta académica

El contrato especifica:

`POST /api/v1/events/academic-inquiries`

El evento incluye `InquirySnapshot` v1, `marketingConsent`, `assigned_provider`, fecha, clave de idempotencia y datos académicos. El snapshot incluye destinatario, perfil, atribución, oferta, cohorte/edición, enlaces, `targetId` y tags.

La autenticación entre servicios se documenta mediante HMAC-SHA256:

- `X-Flacso-Timestamp`;
- `X-Flacso-Signature`;
- ventana temporal máxima de ±300 segundos;
- `Idempotency-Key`;
- registro de `source`, `event_id` y `payload_hash`.

La semántica de duplicados distingue:

- `200 OK`: duplicado exacto, no vuelve a ejecutar.
- `409 Conflict`: misma clave con payload diferente.
- `422 Unprocessable Entity`: payload inválido.

## 6.4 Estados y límites de certeza

El README de FLACSO Mailing identifica el paquete documental `v0.4.2` como consistente y consolidado. Sin embargo, su propia matriz de contratos distingue componentes existentes de otros nuevos o pendientes, y lista configuración de SES/SNS y verificación DKIM como tareas operativas. Por eso, **no debe afirmarse que toda la migración a SES esté ya activa en producción** sin revisar el entorno y los despliegues.

También debe evitarse confundir:

- solicitud aceptada por un endpoint;
- mensaje aceptado por SES;
- mensaje entregado;
- mensaje abierto o leído.

Son estados diferentes.

**Fuentes:**
- [README del plugin](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/README.md)
- [Contrato de datos WordPress → Mautic](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/docs/mautic/data-contract.md)
- [README de FLACSO Mailing](https://github.com/ivan1arriola/flacso-mailing/blob/master/README.md)
- [Contratos e integraciones de FLACSO Mailing](https://github.com/ivan1arriola/flacso-mailing/blob/master/docs/03-contratos-e-integraciones.md)

---

# 7. Formularios FLACSO

`flacso-formularios` es una aplicación Django autónoma con base PostgreSQL independiente. Su README documenta:

- constructor y gestión de formularios;
- versiones inmutables de definiciones y respuestas;
- permisos por formulario;
- validación server-side;
- exportación CSV;
- contactos y confirmaciones por Mautic;
- sincronización de respuestas y adjuntos con Google Drive/Sheets;
- importadores desde WordPress y Editor FLACSO.

Cada respuesta (`Submission`) referencia la versión exacta del formulario (`FormVersion`) que fue respondida. Los adjuntos privados se descargan mediante una vista autenticada que comprueba permisos; Drive es el destino definitivo de los adjuntos.

**No se debe asumir que `flacso-formularios` y `preinscripcionesFLACSOUY` son la misma plataforma o que una reemplaza a la otra.** Sus README describen responsabilidades, modelos de datos y persistencias diferentes. Antes de integrarlas con el bot hay que identificar qué formularios atiende cada una y cuál es el sistema vigente para cada proceso.

Fuente: [README de Formularios FLACSO](https://github.com/ivan1arriola/flacso-formularios/blob/main/README.md).

---

# 8. Sala Virtual, Zoom y Google Workspace

## 8.1 Sistema central

El README de `salavirtual-flacsouruguay` documenta una plataforma interna para:

- solicitudes de reuniones y series;
- encuentros Zoom y Google Meet;
- agenda y monitoreo;
- asistencia;
- grabaciones, transcripciones y archivos;
- administración de personas, programas, notificaciones y liquidaciones.

Tecnologías e integraciones:

| Sistema | Uso documentado |
|---|---|
| Zoom Server-to-Server OAuth | Gestión de reuniones, cuentas anfitrionas, información y grabaciones. |
| Google Calendar | Calendarios y agenda institucional. |
| Google Meet | Reuniones virtuales y enlaces. |
| Google Drive | Conservación de archivos y grabaciones. |
| Gmail | Integración de correo institucional. |
| Amazon SES | Notificaciones de la plataforma. |
| PostgreSQL / Prisma | Persistencia de la aplicación. |
| Auth.js | Autenticación de usuarios. |

El modelo distingue solicitudes (`SolicitudSala`), encuentros (`InstanciaSala`) y eventos del proveedor (`EventoProveedor`). Invitados programados y asistencia registrada no son equivalentes.

## 8.2 Aplicación Android

`AppFLACSOAndroid` consume:

`https://salavirtual.flacso.edu.uy/api/v1/mobile`

La autenticación se realiza mediante HTTPS y Bearer token. El backend comprueba el rol y la asignación del asistente técnico. La app no se conecta directamente a PostgreSQL ni a Google Workspace.

La API documentada incluye:

- `POST /api/v1/mobile/auth/login`;
- `GET /api/v1/mobile/reuniones`;
- operaciones de agenda abierta mediante `PUT /api/v1/mobile/agenda-abierta`.

La aplicación móvil es, por tanto, un consumidor de la API de Sala Virtual, no una integración paralela con las APIs de Google o Zoom.

## 8.3 Relevancia para el bot

Zoom y Google Workspace no aparecen como dependencias directas del bot actual. Si en el futuro el bot necesitara consultar reuniones, grabaciones o asistencia, debería hacerlo a través de una interfaz de aplicación autorizada, preferentemente una API de Sala Virtual o un servicio intermediario, nunca conectándose directamente a la base de datos.

Fuentes:
- [README de Sala Virtual](https://github.com/ivan1arriola/salavirtual-flacsouruguay/blob/main/README.md)
- [README de AppFLACSOAndroid](https://github.com/ivan1arriola/AppFLACSOAndroid/blob/main/README.md)

---

# 9. Analíticas Web

`analiticasWebFLACSO` consolida métricas agregadas provenientes de:

- Google Analytics 4;
- Google Search Console;
- Meta;
- Editor;
- Preinscripciones.

El contrato de conectores establece que Editor y Preinscripciones solo exponen conteos agregados, tales como `information_requests`, `preinscription_clicks` y `preinscriptions`. No se aceptan nombres, correos ni mensajes.

Los conectores deben normalizar observaciones con fecha, métrica, valor y dimensiones. Los datos analíticos no son una vía para recuperar conversaciones, contactos individuales ni información personal para el bot.

Fuente:
- [README de Analíticas Web](https://github.com/ivan1arriola/analiticasWebFLACSO/blob/main/README.md)
- [Contratos de conectores](https://github.com/ivan1arriola/analiticasWebFLACSO/blob/main/docs/connector-contracts.md)

---

# 10. MCP y acceso agéntico a los sistemas

## 10.1 MCP FLACSO

El README de `mcp_FLACSO` declara expresamente:

- Fase 0: descubrimiento y especificación funcional.
- No existe implementación ni arquitectura aprobada.
- El trabajo debe comenzar por actores, objetivos, casos de uso, reglas, permisos y requisitos no funcionales.
- No se deben seleccionar tecnologías ni implementar operaciones antes de validar el alcance.

Por tanto, el MCP institucional debe tratarse como un proyecto de diseño que podría integrar varios sistemas, no como un servicio disponible.

## 10.2 MCP de Mautic

`mcp-mautic-flacso` es un fork local del servidor MCP para Mautic. Su README lo describe como herramienta para Codex y Claude, con compatibilidad probada contra Mautic 6.0.7 y precauciones para operaciones destructivas y envíos.

Esto permite operar Mautic desde herramientas agénticas de desarrollo, pero no implica que el Bot Asistente IA de producción se comunique con Mautic mediante MCP.

## 10.3 Regla de arquitectura

Un futuro MCP FLACSO debe invocar servicios y contratos institucionales existentes. No debe duplicar reglas de negocio ni saltarse permisos, validaciones, auditoría o consentimiento.

---

# 11. Matriz consolidada de integraciones

| Origen | Destino | Dirección | Contrato / mecanismo | Estado documental |
|---|---|---|---|---|
| Bot | Meta Instagram/Messenger | Bidireccional | Webhooks, Graph API, inbox/outbox | Implementado y probado localmente; no conectado a cuentas reales según README. |
| Bot | Gemini | Bidireccional | Puerto `LLMClient` y adaptador Gemini | Implementado en el repositorio. |
| Bot | WordPress | Lectura | REST GET, caché, repositorios | Implementado en el repositorio. |
| Bot | WordPress | Escritura | Puente autenticado de consultas (`FLACSO_INQUIRIES_TOKEN`) | Implementación disponible; modo prueba si falta el token. |
| WordPress | Preinscripciones | Lectura desde Preinscripciones | `GET /wp-json/flacso/v1/preinscripciones` | Endpoint documentado y presente en plugin. |
| Preinscripciones | WordPress | Revalidación | Catálogo + `configRevision` | Implementado/documentado; validar estado del entorno. |
| Preinscripciones | Google Sheets | Escritura | Adaptador de Spreadsheet por destino y encabezados | Documentado como persistencia final. |
| Preinscripciones | Google Drive | Escritura | Adaptador de Drive y almacenamiento de documentos | Documentado como destino definitivo. |
| WordPress | Mautic | Bidireccional / eventos | API de contactos, tags, campañas y entrega | Operación actual documentada en plugin; validar configuración real. |
| WordPress | FLACSO Mailing | Push | Evento `academic.inquiry.created`, snapshot v1, HMAC e idempotencia | Contrato especificado; verificar rollout productivo. |
| Preinscripciones | FLACSO Mailing | Push / pull | Evento de cambio de estado y endpoint de comprobación | Contratos y tareas documentadas; verificar implementación y staging. |
| FLACSO Mailing | SES/SNS | Bidireccional | SES para envío, SNS para eventos | Integración diseñada; configuración productiva debe verificarse. |
| Formularios Django | Mautic | Salida | API Mautic | Integración descrita en README. |
| Formularios Django | Google Drive/Sheets | Salida | APIs de Google | Integración descrita en README. |
| Sala Virtual | Zoom | Bidireccional | Server-to-Server OAuth y webhooks | Integración descrita en README; revisar código y cuenta. |
| Sala Virtual | Google Workspace | Bidireccional | Calendar, Meet, Drive, Gmail | Integración descrita en README. |
| App Android | Sala Virtual | Bidireccional | HTTPS + Bearer token, API móvil | Contrato documentado. |
| Analíticas Web | GA4 / Search Console / Meta | Lectura | Conectores de métricas agregadas | Documentado en README y contratos. |
| Analíticas Web | Editor / Preinscripciones | Lectura | Conteos agregados, sin PII | Contrato documentado. |
| MCP FLACSO | Sistemas institucionales | Por definir | Casos de uso y contratos por aprobar | Solo especificación Fase 0. |

---

# 12. Reglas transversales para futuras integraciones del bot

1. **Una fuente de verdad por dominio.** El bot consulta sistemas propietarios; no replica el catálogo ni los estados académicos como fuente autoritativa.
2. **Contratos explícitos.** Cada integración debe definir versión, esquema, autenticación, permisos, errores, paginación, límites, timeouts y compatibilidad.
3. **Separar lectura y escritura.** Un permiso de lectura no implica permiso para modificar. Cada caso de uso debe declarar las operaciones autorizadas.
4. **Idempotencia en escrituras.** Toda operación con efectos externos debe tener clave idempotente o mecanismo equivalente y estados recuperables.
5. **No confirmar resultados inciertos.** Distinguir petición recibida, aceptada, procesada y completada.
6. **Consentimiento verificable.** No inferir consentimiento a partir de una conversación ni reutilizar un consentimiento para una finalidad distinta.
7. **No saltarse servicios intermediarios.** El bot no debe escribir directamente en Sheets, Drive, Mautic o bases de datos ajenas cuando existe un servicio propietario.
8. **PII mínima.** No enviar texto libre, datos de contacto o documentos a analítica agregada ni a logs sin necesidad y política aprobada.
9. **Caché con límites.** Definir TTL, máximo de antigüedad, invalidación y comportamiento cuando la fuente no está disponible.
10. **Observabilidad por integración.** Registrar correlación, sistema destino, operación, latencia, resultado y código de error sin exponer secretos ni datos personales.
11. **Pruebas de contrato.** Usar fixtures, mocks y entornos de staging; comprobar compatibilidad con la versión desplegada del sistema propietario.
12. **Versionado y deprecación.** No cambiar contratos silenciosamente. Mantener compatibilidad durante migraciones y documentar el retiro de versiones.

# 13. Pendientes de verificación antes de cerrar el diseño

| ID | Pregunta | Evidencia necesaria |
|---|---|---|
| INT-01 | ¿Cuál es el estado real del puente de consultas WordPress usado por el bot en producción? | Configuración efectiva de `FLACSO_INQUIRIES_TOKEN`, endpoint, logs sin PII y prueba controlada. |
| INT-02 | ¿Qué versión del catálogo WordPress consume cada cliente? | Versiones desplegadas de plugin, bot, Preinscripciones y FLACSO Mailing; fixtures de contratos. |
| INT-03 | ¿Qué sistema de Preinscripciones es el vigente y cuál es el papel actual de `flacso-inscripciones`? | Estado de despliegue, dominio activo, base de datos y decisión institucional. |
| INT-04 | ¿Preinscripciones usa actualmente Google Sheets como persistencia final y Drive para documentos? | Prueba de envío de staging, configuración y conciliación de un caso ficticio. |
| INT-05 | ¿Qué flujos siguen en Mautic y cuáles migraron a FLACSO Mailing/SES? | Matriz de proveedores asignados, configuración real y registros de entrega. |
| INT-06 | ¿Se implementaron y probaron en staging los webhooks y endpoints internos de FLACSO Mailing? | Evidencia de G1, pruebas HMAC, idempotencia y conciliación. |
| INT-07 | ¿Qué permisos, productos y versiones de Zoom/Google están habilitados en producción? | Configuración de cuentas, OAuth, webhooks y pruebas de integración. |
| INT-08 | ¿Qué métricas exactas publican Editor y Preinscripciones a Analíticas Web? | Esquemas reales de los conectores y pruebas de rechazo de PII. |
| INT-09 | ¿Qué servicios se incorporarán al MCP institucional y con qué permisos? | Casos de uso aprobados, matriz actor-operación-recurso y ADRs. |
| INT-10 | ¿Hay una API institucional de contactos/consultas que deba reutilizar el bot en lugar de integrar otros sistemas? | Inventario de endpoints, responsables y reglas de autorización. |

# 14. Fuentes primarias de repositorio

- [Bot Asistente IA — README](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/README.md)
- [Bot Asistente IA — Arquitectura](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/docs/arquitectura.md)
- [Bot Asistente IA — Integración Meta](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/docs/meta-mensajes-privados.md)
- [Plugin WordPress — README](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/README.md)
- [Plugin WordPress — API académica](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/API.md)
- [Plugin WordPress — Guía técnica](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/docs/desarrollo/plugin.md)
- [Plugin WordPress — Contrato Mautic](https://github.com/ivan1arriola/flacso-wp-plugin/blob/main/docs/mautic/data-contract.md)
- [Tema Kadence — README](https://github.com/ivan1arriola/flacso-theme-kadence/blob/main/README.md)
- [Preinscripciones — README](https://github.com/ivan1arriola/preinscripcionesFLACSOUY/blob/main/README.md)
- [Preinscripciones — Integración WordPress](https://github.com/ivan1arriola/preinscripcionesFLACSOUY/blob/main/docs/INTEGRACION_WORDPRESS.md)
- [Preinscripciones — Arquitectura](https://github.com/ivan1arriola/preinscripcionesFLACSOUY/blob/main/docs/ARQUITECTURA.md)
- [Formularios — README](https://github.com/ivan1arriola/flacso-formularios/blob/main/README.md)
- [FLACSO Mailing — README](https://github.com/ivan1arriola/flacso-mailing/blob/master/README.md)
- [FLACSO Mailing — Contratos](https://github.com/ivan1arriola/flacso-mailing/blob/master/docs/03-contratos-e-integraciones.md)
- [Sala Virtual — README](https://github.com/ivan1arriola/salavirtual-flacsouruguay/blob/main/README.md)
- [App Android — README](https://github.com/ivan1arriola/AppFLACSOAndroid/blob/main/README.md)
- [Analíticas Web — README](https://github.com/ivan1arriola/analiticasWebFLACSO/blob/main/README.md)
- [Analíticas Web — Contratos](https://github.com/ivan1arriola/analiticasWebFLACSO/blob/main/docs/connector-contracts.md)
- [MCP FLACSO — README](https://github.com/ivan1arriola/mcp_FLACSO/blob/main/README.md)
- [Mautic MCP — README](https://github.com/ivan1arriola/mcp-mautic-flacso/blob/main/README.md)

---

## Conclusión

Para el Bot Asistente IA, las integraciones directas que deben quedar cerradas primero son **Meta, Gemini y WordPress**. WordPress es la fuente de verdad académica y el puente de registro institucional; Meta es el canal de entrada/salida; Gemini es un proveedor intercambiable detrás de un puerto.

Preinscripciones, Mautic/FLACSO Mailing, Formularios, Sala Virtual y Analíticas forman parte del ecosistema institucional y deben documentarse como sistemas relacionados, pero no deben convertirse automáticamente en dependencias directas del bot. La incorporación de cualquiera de ellos requiere un caso de uso concreto, un contrato, permisos y una política de datos aprobados.