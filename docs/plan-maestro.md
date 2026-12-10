# Auditoría consolidada y plan maestro de evolución — FLACSO Asistente IA

**Fecha de corte:** 9 de diciembre de 2026 · **Versión:** 1.0 · **Estado:** plan para ejecución por un agente de ingeniería, sujeto a validación inicial de entorno.  

> **Nota:** este documento es el plan maestro recibido el 09/12/2026. La sección [§10](#10-verificación-del-9-de-diciembre-de-2026) registra qué se comprobó contra el código, GitHub y la exportación de Instagram, y corrige las afirmaciones que no se sostienen. El estado de cada paquete se lleva en [§11](#11-estado-de-seguimiento).

**Repositorio objetivo:** `ivan1arriola/flacso-asistente-ia` · `main` · SHA observado `3575f6e63023fdda543127a0854a0583d84b79ea`.  
**Repositorio histórico:** `ivan1arriola/anterior_bot_flacso` (antes `flacso-meta-bot`); referencia, no destino de implementación.  
**Propósito:** consolidar auditorías, requisitos, incidencias y deuda técnica en una única secuencia de trabajo, sin recrear el backlog ni sustituir la arquitectura vigente.

## 0. Encargo al agente (leer antes de operar)

Actuá como responsable técnico del asistente institucional de FLACSO Uruguay. Ejecutá este plan por etapas, en el repositorio objetivo, siguiendo `AGENTS.md` y cualquier instrucción más específica de los subdirectorios. Empezá en F0, registrá evidencia y avanzá cuando se cumplan las puertas de calidad. No interpretes este documento como autorización para desplegar, enviar mensajes reales, alterar permisos de Meta, realizar escrituras en sistemas externos reales ni cambiar políticas institucionales. Trabajá con datos ficticios, stubs y entornos aislados.

- Actualizá el inventario contra el HEAD real y el estado de los issues antes de implementar; este documento es una fotografía, no una orden de reabrir asuntos cerrados.
- Un PR pequeño por cambio coherente; vinculá los issues existentes y los casos de prueba. No dupliques issues ni cierres uno por existir un PR. Verificá el merge, CI y aceptación. No hagas push directo a `main` ni merges sin autorización o una política de delegación explícita.
- Conservá Python, arquitectura hexagonal, contratos existentes y el catálogo cerrado. No migres el proyecto a TypeScript, no reescribas todo el bot, no introduzcas una segunda lógica de negocio en un adaptador.
- No reduzcas cobertura, deshabilites controles, uses skips para ocultar fallos ni cambies pruebas para aceptar comportamientos erróneos. Si una dependencia externa bloquea una etapa, registrá el bloqueo y continuá con tareas independientes de solo lectura o pruebas locales.
- Al terminar cada paquete, registrá: SHA base y final, issues, hallazgos, pruebas (comando y resultado), riesgos, decisiones, cambios de contrato/esquema, rollback y próximos pasos. Mantené un único estado de seguimiento dentro del plan incorporado al repositorio (ruta propuesta `docs/plan-maestro.md`), referenciando GitHub como registro de estado de issues. No generes múltiples planes paralelos.

### Resultado esperado

Un asistente que comprende consultas académicas, respeta la intención y la identidad del interesado, mantiene el contexto, responde con información institucional comprobada, registra consultas solo con consentimiento explícito y ofrece continuidad sin duplicar acciones. Debe funcionar de forma segura en Instagram y Messenger, ser administrable y recuperable, y ser evaluable con regresiones automatizadas. Las operaciones de comentarios, publicaciones, Telegram y panel deben preservarse y auditarse, no mezclarse con el núcleo conversacional.

## 1. Auditoría: alcance y fuentes

### 1.1 Evidencias recuperadas

| ID | Fuente | Alcance y fiabilidad |
|---|---|---|
| S1 | Biblioteca ChatGPT: «Auditoría profunda del bot de Instagram de FLACSO Uruguay», 05/12/2026 | Exportaciones de 20 y 27/11 y 04/12: 54 hilos localizados, 17 revisados en profundidad. Evidencia histórica indirecta; los enlaces a conversaciones del informe están incompletos. |
| S2 | Biblioteca ChatGPT: «Auditoría técnica profunda del asistente IA de FLACSO Uruguay», 05/12/2026 | Declara revisión de los 54 hilos localizados, identifica IG-001…IG-013 y cita SHA `3575f6e…`. Causas de código contrastadas parcialmente en esta auditoría; no se revisaron nuevamente los JSON originales. |
| S3 | [Repositorio objetivo](https://github.com/ivan1arriola/flacso-asistente-ia) · [commit base](https://github.com/ivan1arriola/flacso-asistente-ia/commit/3575f6e63023fdda543127a0854a0583d84b79ea) | Lectura mediante GitHub el 09/12: comparación del SHA anterior contra `main` devuelve identical, 0 commits de diferencia. |
| S4 | [AGENTS.md](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/AGENTS.md), [README](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/README.md), [índice docs](https://github.com/ivan1arriola/flacso-asistente-ia/blob/main/docs/README.md) | Contratos técnicos e institucionales; README/documentación pueden estar desactualizados respecto de configuración real. |
| S5 | [Issues](https://github.com/ivan1arriola/flacso-asistente-ia/issues) y [PR](https://github.com/ivan1arriola/flacso-asistente-ia/pulls?q=is%3Apr) | Inventario consultado en dos búsquedas de issues (ascendente/descendente), deduplicado por número: 120 issues, 97 abiertos, 23 cerrados; 19 PR, todos fusionados (#1–4, #124, #126–139; verificado el 09/12, ver §10). Estado administrativo no prueba corrección ni despliegue. |
| S6 | [Bot histórico](https://github.com/ivan1arriola/anterior_bot_flacso), [motor histórico](https://github.com/ivan1arriola/anterior_bot_flacso/blob/main/docs/motor-estados-conversacion.md) | Node/Fastify/SQLite; ofrece ideas útiles (explorar y registrar por separado, contexto multiinterés), no un mandato de copiar su arquitectura, persistencia o contratos. |
| S7 | Código objetivo fijado por SHA: [agent.py](https://github.com/ivan1arriola/flacso-asistente-ia/blob/3575f6e63023fdda543127a0854a0583d84b79ea/src/asistente/application/agent.py#L232-L354), [selector.py](https://github.com/ivan1arriola/flacso-asistente-ia/blob/3575f6e63023fdda543127a0854a0583d84b79ea/src/asistente/application/selector.py#L40-L64), [proceso_informacion.py](https://github.com/ivan1arriola/flacso-asistente-ia/blob/3575f6e63023fdda543127a0854a0583d84b79ea/src/asistente/application/proceso_informacion.py#L196-L313), [envío e interpretación](https://github.com/ivan1arriola/flacso-asistente-ia/blob/3575f6e63023fdda543127a0854a0583d84b79ea/src/asistente/application/proceso_informacion.py#L436-L521), [programas.py](https://github.com/ivan1arriola/flacso-asistente-ia/blob/3575f6e63023fdda543127a0854a0583d84b79ea/src/asistente/application/use_cases/programas.py#L43-L141) | Inspección estática focalizada del núcleo, no revisión exhaustiva de todo el árbol ni ejecución de tests. |

### 1.2 Límites y calidad de la evidencia

- Los dos informes se refieren a una misma población histórica de 54 hilos; no sumar 17+54 como 71 conversaciones ni inferir que 54 son todas las conversaciones de Meta. En la muestra de 17, 5 presentaron fallos según S2 (29,4 %). No es una tasa de fallos actual ni se debe extrapolar al conjunto como dato observado. No se dispone aquí de numeradores completos por defecto, de logs de producción ni de conciliación de registros. **Corrección (§10):** la exportación disponible contiene 105 hilos, no 54, y la tasa observada de fallos es mayor.
- El informe S2 resume 13 categorías, pero su clasificación no cuadra de forma inequívoca con el detalle (7 confirmados, 2 probables, etc.). Se conserva el identificador por caso y no se usa esa clasificación agregada como estadística concluyente. Una respuesta repetida no demuestra una escritura duplicada. Falta de texto en exportación no demuestra falta de respuesta.
- No se ejecutó CI, no se probó un canal real, no se inspeccionó la configuración efectiva de producción, no se verificó qué imagen está desplegada ni se accedió a datos personales originales. Las conclusiones de operación son riesgos a verificar. El SHA de `main` coincide con S2; eso no implica que producción coincida.
- Las decisiones de negocio contenidas en `AGENTS.md` prevalecen sobre propuestas incompatibles de auditorías anteriores. Ejemplo: **no exponer precios en chat**, aunque S1 sugiriese publicarlos para reducir fricción.

### 1.3 Hallazgos nuevos/confirmados por revisión estática

| ID | Hallazgo a 09/12 | Evidencia | Prioridad / acción |
|---|---|---|---|
| A-01 | El nombre histórico del repositorio redirige al bot anterior. El objetivo actual es el asistente Python, cuyo SHA coincide con S2. | S3, S6 | P0 de planificación: no aplicar parches al repo incorrecto. |
| A-02 | `Selector.elegir()` retorna la primera llamada válida; `Agent._turno()` ejecuta una sola plantilla. No existe en ese camino un plan multintención. | `selector.py:40–64`, `agent.py:296–324` | P1: multiintención controlada. |
| A-03 | El selector reduce el historial a seis mensajes textuales y pasa un foco. Es insuficiente por sí solo para resolver referencias a varios programas; no demuestra ausencia de mecanismos en otros módulos. | `selector.py:17–34`, `agent.py:232–324` | P1: probar persistencia de múltiples intereses y precedencia de referencias. |
| A-04 | El flujo interpreta `cancelar` como cancelación completa; `Agent.responder` intercepta frases explícitas y `continuar` limpia el pedido. Hay estado de revisión identificado por `id_resumen`, pero no se observa una acción separada de «cancelar la corrección» en el fragmento. | `agent.py:142–144`, `proceso_informacion.py:229–238,301–310,486–521` | P0: diferenciar abandonar edición y cancelar pedido. |
| A-05 | La confirmación ya valida texto/token, etapa, datos faltantes y expiración. Tras éxito `_enviar` devuelve proceso `None`. La ausencia del proceso puede dejar una confirmación repetida sin contexto; no se ha probado si otras capas evitan el reinicio o duplicado. | `proceso_informacion.py:196–227,436–482` | P0: replay de confirmaciones y postbacks, conciliación de resultado remoto. No afirmar duplicación real. |
| A-06 | Se detectan varios correos y personas; se recupera un correo por texto, pero `_interpretar` descarta la extracción completa si falla Pydantic. El flujo también puede limpiar campos rechazados. | `proceso_informacion.py:249–282,486–521` | P1: validación por campo y no pérdida de valores previos; respetar correcciones explícitas y ambigüedad. |
| A-07 | Existe búsqueda determinista con título, siglas, alias, palabras y aproximaciones. El selector puede precederla en turnos ordinarios. Debe aprovecharse, no duplicarse. | `programas.py:43–141`, `agent.py:296–324` | P0/P1: vincular coincidencias verificadas y pedir aclaración si hay contradicción. |
| A-08 | Hay medidas existentes de consentimiento determinista, aislamiento de titulares, corte de bucles y cobertura; varios issues constan cerrados y hay PR asociados. Aun así faltan regresiones integrales en #98. | #10, #11, #13, #15, #53, #88; PR #133–137 | P0: verificar con pruebas, no volver a implementar automáticamente. |
| A-09 | Existen dos pares de issues con el mismo identificador/título: #23 abierto y #25 cerrado (RES-07); #24 abierto y #26 cerrado (RES-08). | S5 | P0 de gestión: comparar criterios y evidencias; marcar duplicado solo si es equivalente. |
| A-10 | El índice y README describen DMs desactivados/no conectados, mientras AGENTS incluye operación en producción y otros módulos. Es una discrepancia documental, no prueba de estado de canales. | S4; PR #2 indica sincronización con una versión desplegada anterior | P1: contrastar código/configuración/manifest y documentar estado por canal. |

## 2. Inventario único de issues (fotografía)

| Área | Abiertos | Cerrados | Issues abiertos |
|---|---:|---:|---|
| BUG | 5 | 7 | #6, #7, #9, #12, #14 |
| RES | 9 | 3 | #18–24, #27–28 |
| UX | 8 | 0 | #29–36 |
| META | 11 | 1 | #37–44, #46–48 |
| SEC | 10 | 4 | #52, #54–62 |
| ADM | 11 | 0 | #63–73 |
| ARQ | 9 | 0 | #74–82 |
| CI | 15 | 4 | #85–86, #89–101 |
| OPS | 12 | 2 | #103–104, #106–115 |
| DOC | 6 | 1 | #116, #118–122 |
| Otros | 1 | 1 | #125 |
| **Total** | **97** | **23** | No crear otros 97 issues. |

Cerrados a verificar como baseline: #5, #8, #10, #11, #13, #15, #16, #17, #25, #26, #45, #49, #50, #51, #53, #83, #84, #87, #88, #102, #105, #117, #123. Revisar PR #124, #126–139 y anteriores relacionados, su merge real y sus pruebas. En particular #137 (separación de titulares), #135 (correos ambiguos), #134 (sigla inequívoca), #133 (política de respuesta) y #136 (bucles). No contar PR cerrados como merges sin verificar `merged_at` o ancestro. **Verificado (§10):** los 19 PR están fusionados; #53 y #88 se cerraron a mano, sin PR que los cierre.

**Regla de seguimiento:** cada paquete tiene un conjunto primario de issues. Los cruces son referencias, no tareas duplicadas. Los hallazgos sin issue inequívoco se agregan al criterio de aceptación de uno existente o, si no es compatible, se propone uno nuevo tras búsqueda. Etiquetas P0 seguridad/integridad/bloqueo, P1 funcional/operativo relevante, P2 mejora no bloqueante, P3 escalamiento opcional. La fase y el riesgo prevalecen sobre el número del issue.

## 3. Contratos funcionales que no deben romperse

1. WordPress es fuente institucional de posgrados, seminarios, convocatorias y contenidos. Respetar identificadores `(categoria, id)` y distinción Diploma/Diplomado; resolver variantes coloquiales sin exigir al usuario conocer la taxonomía. Seminario se muestra como opción académica, conservando entidad y edición propias. No presentar cohortes/ediciones canceladas, no confundir publicación vigente con inscripciones abiertas.
2. Consultar información pública no requiere lead ni datos personales. No abrir captura por un saludo, una pregunta informativa, una publicación externa o una mera referencia temática. Las preguntas sobre costos reconocen la intención y explican que los aranceles se envían por correo; ofrecer iniciar voluntariamente ese proceso. No mostrar precios, rangos o descuentos inventados ni eludir política mediante otra plantilla. No prometer becas ni contactos humanos no efectuados.
3. La persona puede explorar, comparar, cambiar de tema y preguntar de nuevo después de registrar. Mantener foco público, historial acotado y estado del pedido separados. Si el foco cambia, un pedido no debe cambiar de titular/programa silenciosamente. Si hay ambigüedad, aclarar antes de asociar datos o registrar. Los enlaces salen del catálogo verificado.
4. Datos de contacto: pedir solo los campos requeridos por el contrato de Consultas, de forma progresiva. No repetir campos válidos, no adivinar datos, no combinar personas. Correos múltiples requieren elección. Un cambio explícito invalida el resumen anterior. Distinguir cancelar una edición, cancelar pedido, retomar y empezar otro. No convertir un «sí» genérico fuera de revisión en consentimiento.
5. Cada pedido tiene identidad estable y cada resumen, versión. Una confirmación válida corresponde al titular, canal, programa y versión mostrados; la misma intención lógica no se ejecuta dos veces. Un pedido distinto requiere consentimiento nuevo. La única escritura del flujo de información es el registro autenticado en WordPress; no agregar Mautic/Sheets directos ni doble escritura. Confirmación de registro no equivale a entrega efectiva de correo.
6. El bot interpreta mediante Gemini y reglas; el código valida, elige operaciones autorizadas y renderiza plantillas. El modelo no puede producir texto institucional arbitrario, URLs o acciones remotas por sí mismo. Saludos y controles triviales deberían resolverse sin IA cuando sea seguro. No usar conversaciones reales para entrenar ni exportarlas a proveedores sin autorización y política de privacidad.
7. Atención humana: usar el canal institucional existente, no crear otro CRM o bandeja por defecto. La suspensión manual por conversación es requisito del backlog (#65). La propuesta histórica de 24 horas desde intervención humana requiere validar viabilidad de identificar ecos humanos, política Meta y aprobación del tiempo; no confundirla con ventanas de mensajería Meta. Si no hay señal fiable, priorizar el bloqueo manual. No afirmar derivación si no se ejecutó realmente.
8. Mantener controles HMAC, autenticación/roles/CSRF, protección de secretos, redacción, deduplicación, inbox/outbox, moderación y exclusiones. Una instancia/worker hasta coordinación distribuida validada. Separar tiempo de retención, ventana de deduplicación, política de consentimiento y TTL conversacional.

## 4. Arquitectura objetivo incremental (no una reescritura)

```mermaid
flowchart TD
    M[Instagram / Messenger] --> W[Webhook: autenticación y normalización]
    W --> I[Inbox persistente y deduplicación]
    I --> P[Política de respuesta, silencio y atención humana]
    P --> R[Resolución de contexto e identidad académica]
    R --> A[Agente: reglas y selector de intenciones]
    A --> D[Plan validado de respuestas]
    D --> C[Catálogo cerrado de plantillas y casos de uso]
    C --> WP[WordPress: lectura]
    C --> T[Proceso transaccional de Más información]
    T --> K[Consentimiento determinista y clave idempotente]
    K --> S[WordPress: registro autenticado]
    C --> V[Respuesta neutral]
    T --> V
    V --> O[Presentador del canal y outbox persistente]
    O --> M
    A -. puerto LLM .-> G[Gemini u otro adaptador autorizado]
    P -. observabilidad sin PII .-> E[Panel / métricas / auditoría]
    I -. estados .-> E
    O -. estados .-> E
```

Este diagrama es una dirección de evolución que reutiliza capas, no una afirmación de que cada componente esté hoy implementado. Definir tipos en la capa correspondiente: `ContextoAcademico` (foco, candidatos, referencia verificada, vigencia), `PlanRespuesta` (intenciones de lectura y resultado por intención), `PedidoInformacion` (identidad, datos temporales, versión del resumen y estado), `ResultadoRegistro` (registrado/duplicado/rechazado/incierto/simulado). Usar los modelos existentes o extenderlos sin añadir sinónimos redundantes; los nombres son propuestas. El adaptador LLM permanece intercambiable mediante `LLMClient`. El núcleo no importa SDKs.

### 4.1 Estado conversacional y transaccional

Separar dos ejes: exploración (sin foco, foco resuelto, aclaración, comparación, silencio/pausa humana) y pedido (inexistente, selección, recopilación, revisión, edición, registro en curso, registrado, incierto, cancelado, expirado). Modelar explícitamente la relación entre ambos. Evitar una máquina cartesiana inmanejable mediante invariantes y eventos. Propuesta, no nombres obligatorios:

```mermaid
stateDiagram-v2
    [*] --> SinPedido
    SinPedido --> Recopilacion: solicitud explícita + programa resuelto
    Recopilacion --> Revision: datos requeridos válidos
    Revision --> Edicion: corregir dato
    Edicion --> Revision: guardar o abandonar edición / resumen nuevo
    Revision --> Registro: consentimiento vigente
    Registro --> Registrado: respuesta confirmada o duplicado verificado
    Registro --> Incierto: timeout o respuesta ambigua
    Registro --> Revision: rechazo definitivo / resumen actualizado
    Incierto --> Registrado: conciliación positiva
    Incierto --> Revision: no ejecutado, verificado
    Recopilacion --> Cancelado: cancelar pedido
    Edicion --> Cancelado: cancelar pedido explícito
    Revision --> Cancelado: cancelar pedido explícito
    Recopilacion --> Expirado: vencimiento
    Revision --> Expirado: vencimiento
    Registrado --> SinPedido: continuar exploración
```

Conservar un recibo técnico mínimo de confirmación procesada durante la ventana de conciliación sin retener PII innecesaria. Diferenciar deduplicación de webhook (evento), acción de UI (menú/versión) y escritura institucional (pedido); dos postbacks distintos pueden corresponder a una misma acción. No usar solo timestamp o texto como clave. No afirmar garantía exactly-once de extremo a extremo si el sistema remoto no ofrece contrato de idempotencia/consulta. Una operación incierta no se convierte en pendiente sin conciliación. No cerrar pedido incierto perdiendo su identidad.

### 4.2 Resolución de información y múltiples intenciones

Precedencia propuesta a validar con #18–28: primero política de intervención; después referencias verificadas y señales explícitas del mensaje (incluido cambio inequívoco), reglas de identidad/vigencia; ante contradicción aclarar, no sobrescribir por coincidencia temática; finalmente interpretación IA para intenciones no resueltas. No usar el foco viejo como evidencia definitiva para un nuevo anuncio. Priorizar título completo, siglas oficiales y alias validados; aproximaciones devuelven candidatos y confianza, nunca autorizan una escritura. Distinguir catálogo vigente y convocatorias disponibles.

El selector debe devolver una lista acotada de intenciones compatibles, con argumentos validados individualmente. El plan conserva orden y foco asociado a cada pregunta, combina resultados sin duplicar contenido y distingue respuestas atendidas, sin dato, ambiguas o fuera de alcance. Una intención transaccional propone iniciar/continuar el pedido, nunca ejecuta registro. Si un mensaje mezcla dos programas, no asignar todas las preguntas al último sin evidencia. Limitar número de operaciones, concurrencia, tamaño de entrada, tokens y latencia. El presentador aplica límites y capacidades de cada canal.

## 5. Plan ejecutable y dependencias

**Principio:** primero asegurar la línea base y los efectos externos; luego corregir comportamiento; después endurecer, evaluar y desplegar con autorización. F0 y F1 son bloqueantes. F2–F5 pueden ejecutarse en PR separados tras las garantías de F1, respetando sus dependencias; F6 debe preceder F7. No esperar a completar mejoras P2/P3 para entregar correcciones P0 seguras.

### F0 — Reconciliar, fijar línea base y preparar pruebas (P0)

| Paquete | Trabajo | Issues principales | Criterio de aceptación |
|---|---|---|---|
| 0.1 | Confirmar repo, rama, HEAD, PR/CI, estado y manifest de despliegue disponible; registrar diferencias sin acceder a secretos. Leer `AGENTS.md`, docs, pyproject, workflows, Compose. | #107, #116, #118 (referencias; ejecución operativa F6) | Tabla SHA de código, imagen si verificable, configuración documentada vs efectiva; desconocidos explícitos. |
| 0.2 | Conciliar backlog, incluidos #23/#25 y #24/#26, revisar cerrados y PR. No cerrar duplicados sin confirmar equivalencia. | #23, #24 | Matriz de trazabilidad actualizada, un dueño/paquete por issue, cerrados revalidados o defecto reabierto con evidencia. |
| 0.3 | Construir suite de regresión por diálogos ficticios, a partir de IG-001…013 y BUG-01…12. Fixtures independientes del proveedor y sin red. Usar prueba de caracterización para saber qué ya pasa. | #98, #122 | Inventario de todos los casos de §6; resultados y brechas; comando reproducible; tests nuevos fallan por razón esperada antes del fix cuando aplica. |
| 0.4 | Ejecutar CI equivalente local y comprobar PostgreSQL 17; capturar cobertura, baseline de complejidad, pruebas existentes y estado de checks. | Revalidar #83, #84, #87, #88, #123 | `pytest -q`, cobertura existente ≥97 % (verificar configuración exacta), suites PG y workflows; no relajar puertas. Si no hay entorno, registrar comando bloqueado y no simular éxito. |

Entregable: `docs/plan-maestro.md` con baseline, matriz y resultados; informe de pruebas y plan de fixtures. Puerta G0: SHA, inventario, reproducción local y baseline identificados, P0 prioritarios reproducidos o justificados.

### F1 — Seguridad transaccional, privacidad y recuperación (P0/P1)

| Paquete | Trabajo | Issues principales | Criterio de aceptación |
|---|---|---|---|
| 1.1 | Identidad estable del pedido, versión del resumen, replay de confirmación y postback; distinguir cierre de edición y cancelación. Revisar `agent.py`, `proceso_informacion.py`, caso de uso de registro y persistencia. | #78, #34, #36; #53 revalidar | Doble confirmación concurrente y secuencial: una escritura lógica; botón viejo no registra; cancelación de edición conserva datos; cancelación completa no registra. |
| 1.2 | Atomicidad, inbox/outbox y recuperación: simular timeout antes/después de escritura, caída entre persistencia y acuse, reinicio, reintento, resultado incierto; comprobar idempotencia real del contrato WordPress. | #46, #77, #99, #100 | No duplicados ni falsos éxitos; estados inciertos visibles; conciliación probada; si no existe contrato remoto suficiente, bloquear reintento automático y documentar dependencia. |
| 1.3 | Validar límites, retención, redacción, borrado y privacidad; evitar contaminación de datos entre personas. Revisar políticas y acceso de terceros a datos. | #54–62, #52; #10, #11, #49–51, #117 revalidar | Logs, errores y fixtures sin PII/secretos; roles y eliminación verificables; retención no reduce ventana necesaria de dedup; pruebas de inyección y consentimiento. Política de retención/privacidad sometida a aprobación. |
| 1.4 | Migraciones aditivas compatibles y reversión, según necesidad real de F1; validar transiciones sobre datos ficticios. | #74, #101 | Probar upgrade desde esquema anterior, transacciones y rollback/compatibilidad; no borrar historial ni modificar DB real. Si se adopta Alembic, baseline y migración reproducibles. |

G1: cero violaciones de consentimiento, mezcla de titulares, falsos éxitos o duplicaciones en regresiones críticas; estado incierto conciliable. No desplegar sin aprobación. Si F1.4 es prerrequisito de un cambio, realizar su diseño antes del cambio de esquema.

### F2 — Resolver identidad académica y contexto correctamente (P0/P1)

| Paquete | Trabajo | Issues principales | Criterio de aceptación |
|---|---|---|---|
| 2.1 | Aplicar política de responder/silenciar; distinguir propia, externa y desconocida; contexto de anuncios y precedencia de vínculo verificado, disparador, epígrafe y texto. No inferir programa por tema únicamente. | #7, #18–22, #27–28; #17, #5, #13, #16, #45 revalidar | Un mensaje externo sin consulta no dispara respuesta ni lead; referencia desconocida no hereda foco; conflicto requiere aclaración; atribución no se inventa. |
| 2.2 | Unificar resolución mediante buscador existente; título, siglas, alias, abreviación, tipo y vigencia; reforzar fallback antes de «no entendí». | #23–24 (según conciliación F0) | Exactos inequívocos resuelven; variantes coloquiales no confunden categorías; coincidencias temáticas ambiguas se presentan como candidatos; canceladas/ocultas no se ofrecen como vigentes. |
| 2.3 | Contexto multiinterés y comparaciones; preservar clave canónica, fuente y vigencia; distinguir foco exploratorio del pedido; decidir reglas de referencias «la otra», «ambas», «cuánto dura». | #22 y #36 como cruces | Regresión de conversación A→B→A, 2+ programas, reinicio, expiración y cambio de contexto desde anuncio. Si no hay referente único, preguntar. |

G2: no asignaciones erróneas en fixtures críticos, distinción tipo preservada y contexto consistente después de reinicio. Documentar estados de confianza, no métricas de confianza inventadas por LLM.

### F3 — Experiencia conversacional, extracción y multiintención (P0/P1/P2)

| Paquete | Trabajo | Issues principales | Criterio de aceptación |
|---|---|---|---|
| 3.1 | Explorar antes de pedir datos; aranceles por correo con explicación, captura voluntaria y progresiva; menú opcional. | #14, #30 | Una pregunta pública no abre pedido ni solicita datos; pedir información explícitamente sí; costo sin compromiso no activa formulario automáticamente. |
| 3.2 | Extracción híbrida: email determinista, validación por campo y modelo como propuesta; no destruir valores previos ante extracción inválida; resolver múltiples titulares/correos y typos solo con elección. | #31–33; #10, #11 revalidar | Mensaje con datos múltiples conserva todos los explícitos y válidos; campo rechazado se corrige sin perder otros; datos de terceros no se mezclan; no corregir correos por suposición. |
| 3.3 | Multiintención controlada, priorizar heurísticas y búsqueda; extender selector/plan/catálogo sin habilitar acciones arbitrarias. Separar intención informativa de transaccional. | #29, #98 (cruce); IG-007: buscar issue específico antes de crear uno | Tres preguntas compatibles: todas reciben respuesta, aclaración o escalado seguro; nunca precio no autorizado; un fallo parcial no cancela el resto; límites de llamadas medidos. |
| 3.4 | Continuidad tras registrar, cortesía, respuestas breves, longitud/estructura de fichas, comparación y enlaces. | #29 (compartido); #34, #36 (F1) | «Gracias», «ok», nueva pregunta y nueva solicitud funcionan sin reinicio indebido; no truncar en mitad de frase relevante; contenido verificable. |
| 3.5 | Presentación: botones, carruseles y formatos por canal; deduplicar tarjetas por clave y respetar límites. Terminología «mensaje directo» en Instagram. | #9, #12, #35, #125 | Tests de capacidades de Instagram/Messenger, texto de comentario correcto, sin opciones obsoletas, tarjetas duplicadas ni pérdida de enlace/CTA. |

G3: todos los escenarios IG-001–013 clasificados y probados o documentados como limitación/política/dato externo. No prometer que una ficha incluye un atributo no disponible; señalar inconsistencias de WordPress al responsable y no editar contenido real sin autorización.

### F4 — Integraciones Meta y control humano (P1/P2)

| Paquete | Trabajo | Issues principales | Criterio de aceptación |
|---|---|---|---|
| 4.1 | Revisar documentación oficial vigente de Meta antes de cambios; firma webhook vs appsecret_proof, permisos y App Review, URLs/suscripciones, tokens. Diferenciar lectura, configuración y activación autorizada. | #37, #41–43, #121 (documentación de contratos) | Matriz por canal/cuenta/evento, requisitos oficiales fechados, pruebas de firma, errores y permisos; no exponer credenciales ni modificar cuentas sin autorización. |
| 4.2 | Comentarios Facebook/feed y respuestas privadas; configuración por canal/interacción y exclusiones, dedup, evitar bucles. | #6, #38–40, #44; #45 revalidar | Eventos simulados propios/externos, comentarios duplicados, exclusiones y desactivación independiente funcionan. Confirmar formato, elegibilidad y ventana aplicable antes de prueba real. **Estado 2026-12-10:** implementado en código (webhook `feed`, privado + respuesta pública, moderación humana y respuesta a la pregunta del comentario); falta suscribir `feed` en la Página y la prueba con cuenta de ensayo (ver `docs/operacion.md`). |
| 4.3 | Handoff, pausa y reactivación manual; detectar intervención humana si existe señal fiable; propuesta de pausa 24 h pendiente de aprobación. | #65, #44 (cruce) | Bot no responde mientras pausa vigente; no reactiva por un mensaje del usuario; no confundir ecos propios con humanos; botón de reactivación autenticado/auditado; prueba de reloj y concurrencia. |
| 4.4 | Agrupar mensajes consecutivos acotadamente, respetando orden y sesión; no agrupar confirmaciones de seguridad con mensajes no equivalentes. | #48 | Fragmentos de una misma pregunta se resuelven juntos; no duplicar ni perder eventos, no alterar orden de cancelación/consentimiento. Ventana y latencia parametrizadas y justificadas. |
| 4.5 | Probar con cuentas de ensayo solo tras autorización específica, aislamiento y contrato de cada canal. | #47, #115 (F6) | Matriz de DMs/comentarios por canal, recibos verificados, sin contacto ni escritura reales fuera del ensayo. Si no hay permiso, tests con mocks + bloqueo explícito de validación real. |

G4: matriz Meta validada con evidencia; pausa humana fiable y comportamiento esperado en entorno de prueba. No usar `appsecret_proof` como sustituto de HMAC.

### F5 — Panel, arquitectura y calidad interna (P1/P2/P3)

| Paquete | Trabajo | Issues principales | Criterio de aceptación |
|---|---|---|---|
| 5.1 | Diagnóstico operativo: razones de silencio/descarte, resolución, operaciones inciertas, configuración efectiva, diagnóstico por canal y bitácora. | #63–64, #66–70, #73 | Operador distingue estado y motivo sin PII; conflictos de asociación visibles; acciones autenticadas, autorización y auditoría; secretos enmascarados. |
| 5.2 | Descomponer admin.py/admin_vistas.py y extraer componentes compartidos. Medir antes/después. | #71–72 | Sin cambios funcionales no autorizados; rutas, roles, CSRF y diseño se conservan; pruebas de vistas y autorización. |
| 5.3 | Recursos HTTP/DB, duplicación de consumidores, tipado, dependencias reproducibles. No introducir patrón sin beneficio demostrado. | #75–76, #79–81 | Ciclo de vida correcto de recursos; contratos tipados; lockfile reproducible; no romper aislamiento hexagonal. |
| 5.4 | Herramientas de calidad: Ruff, Pyright, mutación, código muerto, complejidad, duplicación, análisis estático, secretos/dependencias/imagen y límites de arquitectura. | #85–86, #89–97 | Configurar controles en PR separados; baseline y excepciones justificadas; corregir hallazgos reales; no bajar cobertura. Priorizar #93–96 si detectan exposición crítica, sin esperar F5. |
| 5.5 | Coordinación distribuida solo si métricas y necesidades la justifican. | #82 | Diseño y prueba multiworker con PostgreSQL/cola, cuotas y exclusión; hasta entonces un worker. Puede quedar diferido con justificación. |

G5: mantenibilidad medible, herramientas reproducibles y panel seguro. No tratar número de archivos o LOC como resultado funcional por sí solo. Reducir complejidad en componentes más críticos con pruebas.

### F6 — Observabilidad, operación y recuperación (P1/P2)

Esta fase puede comenzar en paralelo después de F0 para preparar el entorno aislado y los respaldos; sus garantías son obligatorias antes de cualquier rollout.

| Paquete | Trabajo | Issues principales | Criterio de aceptación |
|---|---|---|---|
| 6.1 | Backups PostgreSQL periódicos y cifrados externos, rotación, alertas y restauración de prueba. | #103–104; #102, #105 revalidar | Simular fallo en cada etapa; restauración aislada exitosa; secretos fuera de logs; RPO/RTO propuestos y aprobados. |
| 6.2 | Manifest de despliegue, SHA/digest exactos, rollback y smoke tests sin envíos reales. | #106–109 | Imagen identificable, manifest atómico, procedimiento de rollback probado sobre esquema compatible, smoke tests verificables. |
| 6.3 | Métricas de Gemini/Meta y negocio, alertas de colas, salud funcional independiente. | #110–113 | Panel/serie con latencia, cuota, estados inciertos, backlog, errores por canal; sin texto ni contacto; liveness/readiness correctos. |
| 6.4 | Contenedores de mínimo privilegio y entorno de ensayo aislado. | #114–115 | Build reproducible, secretos y volúmenes limitados, recursos configurados, entornos separados y verificables. |
| 6.5 | Documentación sincronizada de Meta, despliegue, estados y recuperación. | #116, #118–120; #121, #122 cruces | Diagramas, runbook, matriz de políticas y contratos reflejan código validado. Actualizar contradicciones, no solo añadir anexos. |

G6: restauración y rollback ensayados; observabilidad activa en ensayo; staging aislado; no errores críticos conocidos; criterios y políticas pendientes elevados al responsable.

### F7 — Evaluación de IA, validación integral y rollout (P1/P2)

1. Comparar baseline histórico reproducible con versión candidata mediante fixtures ficticios derivados de categorías reales. Separar corpus de ajuste y evaluación por conversación/familia; no contar variantes casi idénticas como muestras independientes. Ejecutar suite determinista con LLM simulado y evaluación estocástica separada con proveedor autorizado y datos sintéticos. Registrar modelo exacto, prompt, parámetros, versiones, latencia, consumo y costo. Sin permiso para Gemini real, documentar el bloqueante y conservar evaluación reproducible offline.
2. Evaluar variantes sin comprometer arquitectura: (A) reglas/búsqueda determinista y Gemini actual; (B) reglas más selector estructurado multiintención; (C) otro adaptador o clasificador local pequeño solo si B no satisface objetivos medidos. No introducir fine-tuning, embeddings externos ni modelos locales por defecto; primero determinar si errores se deben a datos, selección, estado o presentación. Justificar con precisión/recall por intención, entidades, abstención, costo y latencia; mantener política de privacidad y fallbacks.
3. Repetir regresiones en PostgreSQL, staging y, con autorización, cuentas de ensayo. Revisar todas las puertas G0–G6, matriz de incidencias, políticas y criterios de aceptación. Mantener pruebas de acciones de escritura bajo mocks hasta autorización.
4. Preparar entrega de release: commit/digest, cambios, rollback, respaldo, configuración efectiva redactada, riesgos y checklist. El responsable decide cuándo y qué canales activar. Proponer canary/activación gradual por canal o cuenta de ensayo; no activar producción automáticamente. Durante validación real, revertir ante un caso de consentimiento indebido, cruce de titular, duplicación o exposición; también ante acumulación de inciertos o degradación significativa según umbrales acordados.
5. Verificar métricas y estado posterior solo si hay acceso autorizado. Documentar las tareas P2/P3 diferidas y cerrar exclusivamente los issues con pruebas y evidencia suficiente. El plan no exige cerrar tareas de escalamiento innecesarias para declarar una release funcional.

## 6. Matriz de regresión mínima y trazabilidad histórica

Usar datos ficticios y IDs sintéticos; ejemplos representativos, no transcripciones reales. Cada escenario debe tener precondiciones, eventos, respuestas esperadas, estado final y conteo de escrituras/llamadas. Etiquetas `IG-*`, `BUG-*` y paquete de fase en tests o manifiesto.

| Caso | Incidencia / escenario | Aceptación inequívoca | Paquete / issue |
|---|---|---|---|
| R01 | IG-001: doble «Sí, enviar» secuencial/concurrente | Un pedido persistido; recibo o silencio coherente; nunca nueva captura por el replay. | 1.1, #78 |
| R02 | IG-002: corregir correo y cancelar edición | Datos anteriores conservados; resumen nuevo si corresponde. Cancelar pedido explícito borra datos temporales conforme política. | 1.1, #34/#36 |
| R03 | IG-003/004: título largo/parcial, nombre coloquial, sigla, tildes | Programa canónico exacto o aclaración; nunca registrar candidato dudoso. | 2.2, #23 |
| R04 | IG-005: varios datos en un mensaje, uno inválido | Conservar válidos, pedir solo faltantes/rechazados; no inferir valores. | 3.2, #31 |
| R05 | IG-006: doble postback con IDs de evento distintos, menú viejo | Una acción lógica, no mensajes/captura duplicados; no ejecutar opción obsoleta. | 1.1/1.2, #78/#100 |
| R06 | IG-007: título + modalidad + requisitos + aranceles | Cubrir cada pregunta con dato verificado, enlace o aclaración; aranceles por correo; no captación implícita. | 3.3, #98 |
| R07 | IG-008 / BUG-04: «maestría en educación» frente a diplomado parecido; Diploma/Diplomado | No sustituir tipo silenciosamente; sugerir con explicación o pedir aclaración. | 2.2, #8/#23 |
| R08 | IG-009 / BUG-10: «¿cuánto cuesta?» | Reconocer, explicar política, ofrecer registro voluntario, cero escrituras sin confirmación. | 3.1, #14/#30 |
| R09 | IG-010: hola, ok, gracias; antes/durante/después de pedido | Cortesía contextual, sin reinicio ni confirmación accidental; evaluar según estado. | 3.4 |
| R10 | IG-011: modalidad estructurada contradice descripción | No inventar ni elegir silenciosamente; dato inconsistente reportado; respuesta segura; responsable editorial valida. | 2.2/3.4, #24 |
| R11 | IG-012: descripción extensa | Ficha concisa y no truncada en frase crítica; enlace oficial; límites por canal. | 3.4/3.5, #29/#35 |
| R12 | IG-013: export sin texto/acción | Marcar no observable; fixture de postback separado, no contar como error confirmado. | 0.3, #98 |
| R13 | BUG-01, BUG-12: publicación externa o mención en historia sin pregunta | Política de silencio; ninguna escritura ni respuesta fuera de regla. | 2.1, #5/#16 |
| R14 | BUG-02: comentario Facebook feed | Normalización, elegibilidad y respuesta permitida solo una vez, según configuración. | 4.2, #6/#38/#39 |
| R15 | BUG-03: publicación compartida, anuncio con vínculo, vínculo contradictorio | Resolver referencia verificada; si conflicto, aclarar; no heredar foco erróneo. | 2.1, #7/#18–22/#28 |
| R16 | BUG-05/08: carrusel duplicado, formato Instagram | Tarjeta única por clave, presentación compatible; opciones correctas y links preservados. | 3.5, #9/#12 |
| R17 | BUG-06/07: dos titulares, dos emails o error de dominio | No fusionar, no corregir automáticamente; aclarar; no escritura hasta datos/consentimiento inequívocos. | 3.2, #10/#11 |
| R18 | BUG-09: foco antiguo A, nueva sigla inequívoca B | Resolver B; no cambiar pedido A sin explicitud; conflictivos requieren aclaración. | 2.1/2.3, #13/#22 |
| R19 | BUG-11: ecos y bots que cambian su texto | Cortacircuito, silencio y cuotas; sin cascada de respuestas. | 4.2, #15/#45 |
| R20 | Dos programas, «la otra», «ambas» y reinicio | Referencias coherentes; si tres candidatos y ambigüedad, aclarar. Cada nuevo pedido independiente. | 2.3 |
| R21 | Timeout antes/después de persistencia WordPress y caída antes de acuse | Resultado incierto visible; conservar clave; conciliación, sin falso éxito o repetición ciega. | 1.2, #46/#78/#99/#100 |
| R22 | Resumen desactualizado, texto «sí» fuera de revisión, postback caducado | Cero escrituras; resumen actualizado y confirmación requerida. | 1.1, #53 |
| R23 | Usuario modifica programa o datos luego de resumen | Versión previa invalidada; no reutilizar consentimiento; nuevas claves si cambio de identidad tras estado incierto según contrato. | 1.1/1.2 |
| R24 | Persona pide hablar con equipo; operador pausa/reanuda; echo del bot | Respuesta honesta; pausa fiable y auditada; no prometer transferencia no ejecutada. | 4.3, #65 |
| R25 | WordPress indisponible, caché antigua, cohorte cancelada, dato faltante | Fallback seguro, no inventar ni registrar oferta no verificada; no presentar fecha vigente sin evidencia. | 2.2, #24/#99 |
| R26 | Gemini devuelve tool desconocida, parámetros inválidos, inyección, timeout/cuota | Ninguna acción no autorizada; salida segura; fallback y presupuesto de llamadas; no filtrar datos. | 1.3/3.3, #61 |
| R27 | Firma inválida, canal desactivado, rol insuficiente, CSRF | Rechazo/silencio según protocolo; cero efectos externos. | 1.3/4.1/5.1 |
| R28 | Expiración y retención, reinicio y restauración | Datos temporales borrados cuando corresponda; claves de dedup no se eliminan prematuramente; recuperación reproducible. | 1.3/6.1 |
| R29 | Mensajes consecutivos fragmentados, cancelación y confirmación entre ellos | Orden preservado; consentimiento no sintetizado por concatenación ambigua. | 4.4 |
| R30 | Pregunta posterior al registro y «no me llegó» | Contexto público y ayuda sin segundo registro; no afirmar entrega no observada. | 3.4 |
| R31 | Dos usuarios/canales simultáneos y reinicio, misma clave textual | Aislamiento por conversación/cuenta; nunca cruzar identidad o foco. | 1.2/1.3 |
| R32 | Comentario Instagram de interés, terminología | Texto aprobado «mensaje directo» y sin afirmación falsa de envío. | 3.5, #125 |

**Validación:** para P0, comprobar efectos externos mediante doubles con conteo, no solo igualdad textual. Añadir tests de propiedades de transición, tablas parametrizadas, integración PostgreSQL, webhook→inbox→agente→outbox y contratos WordPress. Usar relojes fijos, fixtures de canal y respuestas LLM programadas; pruebas reales solo en suite independiente autorizada. Medir cobertura de ramas y calidad de assertions; 97 % de cobertura no prueba que una regla sea correcta.

## 7. Métricas y puertas cuantitativas

Los siguientes objetivos de producto son propuestas para aprobar luego de medir baseline; no representan resultados existentes. Separar métricas de ensayo y de producción; reportar ventana, muestra, denominador, intervalos/incertidumbre y versión. No usar contenido o PII como etiquetas métricas.

| Indicador | Definición / fuente | Objetivo inicial propuesto |
|---|---|---|
| Violaciones de consentimiento/titular | Escrituras sin autorización vigente o asociadas a otra persona / intentos de registro | 0 en pruebas y operación; detener rollout ante cualquier caso. |
| Duplicación lógica | Pedidos duplicados no intencionales / pedidos confirmados; conciliación WordPress | 0 en regresiones; objetivo operativo 0. |
| Falsos éxitos | Confirmaciones de éxito sin persistencia verificada / respuestas de éxito | 0. |
| Exactitud de identidad | Programa canónico correcto / casos con referencia inequívoca; ambigüedad etiquetada aparte | ≥95 % en corpus de evaluación; 100 % en casos críticos de consentimiento/asociación. |
| Cobertura multintención | Intenciones atendidas o explícitamente aclaradas/derivadas de forma apropiada / intenciones anotadas | ≥95 %; reportar exactitud semántica aparte. |
| No comprensión | Turnos con fallback no-entendido / turnos elegibles (excluir silencios y eventos no conversacionales) | <5 % solo tras baseline y corpus representativo; no reducir a costa de respuestas falsas. |
| Repetición indebida de dato | Campos válidos solicitados otra vez sin razón / campos válidos aportados | 0 en fixtures críticos. |
| Latencia | p50/p95 del evento elegible a salida preparada y al acuse remoto por separado | p50 <5 s como objetivo exploratorio; p95 a fijar tras baseline y ventana de agrupación. |
| Eficiencia LLM | Llamadas, tokens y costo por turno elegible/por lead válido | Reducir contra baseline sin sacrificar calidad; presupuesto configurable, no inventar costo. |
| Conversión | Leads confirmados únicos / conversaciones elegibles; separar preguntas informativas | Medir antes/después, sin maximizar a costa de consentimiento. |
| Abandono | Pedidos iniciados sin completar dentro de ventana definida / pedidos iniciados | Reducir frente a baseline; no confundir silencio con error. |
| Correo | Entregas verificadas / envíos observables en sistema responsable | Medir si existe telemetría; no usar aceptación WordPress como entrega. |
| Operación | Inciertos, antigüedad máxima de cola, fallos por canal, salud y recuperación | Alertas con umbrales aprobados; cero inciertos sin responsable. |
| Calidad CI | Cobertura configurada, tests PG, regresiones críticas, seguridad, dependencias | Mantener ≥97 % según política actual; CI verde sin degradar controles; cero hallazgos críticos sin mitigar. |

Registrar eventos técnicos mínimos: identificador opaco de correlación con acceso restringido, tipo de evento, versión del bot, origen/canal, resultado (silencio, aclaración, respuesta, registro confirmado/incierto), motivo enumerado y tiempos. No incluir cuerpo, correo, nombre, teléfono ni tokens. Evitar cardinalidad alta en métricas, aplicar retención acordada y separación entre logs operativos y dataset de evaluación.

## 8. Decisiones que requieren autorización institucional o técnica

| Decisión | Default del plan mientras no exista aprobación |
|---|---|
| Aranceles en chat | Mantener envío por correo; no publicar valores ni rangos. |
| Campos obligatorios, consentimiento y finalidad | Conservar contrato vigente, reducir fricción sin cambiar requisitos; no modificar marketing consent. |
| Duración/activación de pausa humana | Implementar control manual seguro; 24 h es propuesta histórica, no política ratificada. |
| Retención, exportaciones, entrenamiento IA y proveedor | Minimización, datos ficticios en tests, políticas vigentes; no enviar históricos reales a modelos ni compartir datasets. |
| Activar cuentas Meta, comentarios, permisos y scopes | No tocar producción; verificar docs vigentes y permisos con responsable. |
| Migrar DB, cambiar topología, subir workers | Sin cambios reales; migraciones ensayadas y coordinación distribuida como prerrequisito. |
| Costos de IA, uso de APIs y automatización de releases | Sin gastos nuevos ni rollout automático; presentar benchmark y solicitud de aprobación. |
| Correcciones editoriales WordPress (modalidad, fechas, programa) | Reportar inconsistencia y propuesta; no editar datos académicos reales. |
| Merge/depuración de backlog | PR y evidencia; no cerrar/reabrir issues ni fusionar sin delegación explícita. |

## 9. Definición de terminado y formato de entrega

Un paquete se considera terminado únicamente si: (a) existe evidencia inicial o justificación de no aplicabilidad, (b) PR enfocado y revisable, (c) pruebas automatizadas de comportamiento e integridad cuando corresponde, (d) CI vigente aprobada, (e) documentación y matriz actualizadas, (f) riesgos de migración/rollback descritos, (g) no se alteraron reglas institucionales sin aprobación. El agente debe distinguir `pendiente`, `en curso`, `bloqueado`, `validado localmente`, `PR abierto`, `fusionado`, `verificado en ensayo`, `verificado en producción` y `diferido justificado`. Nunca equiparar «cerrado» a «en producción».

Formato de actualización por paquete:

```yaml
paquete: F1.1
estado: pendiente
sha_base: pendiente_de_verificar
sha_resultado: null
issues: [78, 34, 36]
regresiones: [R01, R02, R05, R22, R23]
evidencia: []
comandos_y_resultados: []
pr: null
riesgos: []
bloqueos: []
requiere_aprobacion: false
siguiente: F1.2
```

### Primera acción concreta del agente

1. Abrir repo objetivo, comprobar `git status`, `git remote -v` (redactar cualquier credencial), `git rev-parse HEAD`, y comparar con SHA de corte. No trabajar sobre cambios ajenos sin preservarlos.
2. Leer instrucciones del repositorio, documentos operativos, configuración de CI y pruebas. Crear una rama independiente para documentación/baseline. Incorporar el presente plan a `docs/plan-maestro.md` y enlazarlo en el índice sin borrar informes históricos. El documento debe seguir siendo único; si ya existe un plan oficial, reconciliarlo en lugar de crear otro incompatible.
3. Consultar issues abiertos y cerrados, verificar PR/CI y reconciliar duplicados. Ejecutar suite con entorno aislado (`python -m pip install -e ".[dev,meta]"`, `pytest -q`, `pytest -q --cov-fail-under=97`; confirmar comandos reales en `pyproject.toml` y workflows), incluida PostgreSQL 17 según CI. No usar `.env` de producción.
4. Reproducir R01/R02/R05/R21/R22 y #14, además de regresiones de cerrados #10/#11/#13/#15. Crear pruebas faltantes y proponer la primera corrección de F1 en un PR separado. Si los fallos históricos ya están resueltos, adjuntar evidencia y pasar al siguiente paquete, no reimplementar.
5. Al finalizar la primera entrega, informar qué se confirmó, qué no se pudo reproducir, qué permanece bloqueado, y qué issue se abordará después. Continuar conforme a puertas de calidad y permisos de delegación.

**Cierre de la auditoría:** el principal riesgo no es la falta de un modelo más potente, sino la interacción entre identidad académica, contexto, captura de datos, consentimiento y efectos externos. El camino recomendado es consolidar pruebas y garantías transaccionales antes de ampliar la capacidad de comprensión, y después validar operación real de forma controlada. El plan cubre los 97 issues abiertos observados y revalida los 23 cerrados; puede evolucionar con evidencia sin convertirse en un segundo backlog.

## 10. Verificación del 9 de diciembre de 2026

Se contrastó cada afirmación del plan con tres fuentes, sin modificar nada externo: el repositorio en `3575f6e`, GitHub (lectura con `gh`) y la exportación de Instagram `meta-2026-Nov-20-16-12-44-20261210T020744Z-1-001.zip`. La exportación se leyó en memoria y no se copió al repositorio. Este documento no contiene nombres, usuarios, correos ni teléfonos; los hilos se citan solo por cantidad.

### 10.1 Repositorio y GitHub

| Afirmación del plan | Resultado |
|---|---|
| `main` en `3575f6e63023fdda543127a0854a0583d84b79ea` | Confirmado, en GitHub y en el clon local. |
| 120 issues: 97 abiertos y 23 cerrados, con el desglose de §2 | Confirmado, coincide fila por fila. No existe DOC-01: la numeración DOC empieza en #116 (DOC-02). |
| #23/#25 y #24/#26 tienen el mismo identificador | Confirmado. #25 y #26 se abrieron segundos después de los originales y se cerraron como `DUPLICATE`; su cuerpo solo dice que se conserva el original. Los criterios están únicamente en #23 y #24. No queda nada por conciliar. |
| 19 PR, cerrados; verificar si se fusionaron | **Corregido.** Los 19 están fusionados: #1–4, #124 y #126–139. El plan omitía #1–4. |
| #10, #11, #13 y #15 cerrados por PR | Confirmado: #137, #135, #134 y #136, fusionados el 28/11/2026. |
| #53 y #88 | Se cerraron a mano unos minutos después de fusionar #124, que los menciona; ningún PR los cierra. Se revalidan con pruebas (§11). |
| CI de `main` | Verde en `3575f6e`. Hubo un fallo en el merge de #135, corregido en los merges siguientes. |
| `flacso-meta-bot` redirige al bot anterior | Confirmado: redirige a `ivan1arriola/anterior_bot_flacso`, que es privado. |

### 10.2 Código

| ID | Resultado | Evidencia |
|---|---|---|
| A-02 | Confirmado. El selector devuelve la primera llamada válida y el turno ejecuta una sola plantilla. Ninguna prueba cubre un mensaje con varias intenciones. | `application/selector.py:60-62`, `application/agent.py:313,321` |
| A-03 | Confirmado. Historial de 6 mensajes de texto y un único `foco`. `ProcesoInformacion` también guarda un solo programa. Lo más parecido a varios intereses es `sesion.opciones`, un menú efímero de hasta 3 candidatos. | `selector.py:17-32`, `domain/conversacion.py:28-34`, `use_cases/programas.py:84,144` |
| A-04 | Parcial. No existe una acción para abandonar la corrección: las opciones son «Corregir un dato» o «Cancelar», y `cancelar` cierra el pedido entero. En cambio, **`continuar` no borra el pedido**: en revisión sin cambios vuelve a recopilación y conserva los datos. | `application/proceso_informacion.py:47-50,237,301-307` |
| A-05 | Confirmado. Tras registrar, el proceso queda en `None`. Una segunda confirmación llega al selector sin contexto: según lo que elija el modelo, contesta «no entendí» o reabre la captura con un `id_proceso` nuevo. No hay recibo del registro. La clave `eventId` enviada a WordPress evita el duplicado remoto solo mientras el `id_proceso` no cambie. Ninguna prueba cubre este caso. | `proceso_informacion.py:196-227,482`, `use_cases/consultas.py:23-46` |
| A-06 | Parcial. Si la extracción no valida, se descarta entera, pero un correo único se recupera por expresión regular. Los campos rechazados se vacían. | `proceso_informacion.py:270-277,515-520` |
| A-07 | Confirmado. La búsqueda determinista existe; en turnos ordinarios el selector actúa antes. | `use_cases/programas.py:42-145` |
| A-08 | Confirmado, con pruebas: consentimiento por frase o token, una persona por pedido, corte de bucles (ecos, respuestas automáticas, saludos repetidos, ráfagas) y cobertura de ramas. | `proceso_informacion.py:51-55,155-183`, `interfaces/meta/worker.py:133,189-204`, `application/guardrails.py:28` |
| A-10 | Confirmado. Todos los interruptores de canal valen `False` por defecto y el Compose de producción no enciende ninguno. El estado real depende del `.env` y de la tabla `configuracion_panel`, que no se inspeccionaron. | `config.py:55-69`, `deploy/compose.production.yml:31-36` |

Otros hechos comprobados:

- No existen la suspensión manual por conversación (#65), la pausa de 24 h ni el agrupamiento de mensajes consecutivos (#48).
- Las respuestas a comentarios existen solo para Instagram; no hay manejo de comentarios del feed de Facebook (#6, #38, #39).
- No hay Alembic: las tablas se crean con `create_all` y columnas nuevas con `ALTER TABLE` manual (#74).
- Los precios se filtran por código, no solo por instrucción al modelo (`application/respuestas/vistas.py:217-284`).
- La suite tiene 88 archivos y 1412 funciones de prueba.

### 10.3 Exportación de Instagram

| Afirmación del plan | Resultado |
|---|---|
| 54 hilos en las exportaciones del 20/11, 27/11 y 04/12 | **No se sostiene.** Hay 105 hilos con mensajes (49, 29 y 32; casi no se solapan, porque cada exportación cubre su semana). 90 tienen respuestas del bot y 62 tienen texto escrito por la persona y respuesta del bot. Ningún recorte razonable da 54. Además faltan datos: 33 carpetas no tienen JSON y el nombre del archivo (`-1-001`) indica la primera parte de una descarga dividida. |
| 17 revisados, 5 con fallos (29,4 %) | **Subestima.** Sobre los 62 hilos con texto y respuesta, 22 (≈35 %) muestran un fallo claro, y 30 (≈48 %) si se cuentan los dudosos. Son cotas inferiores: 141 filas del bot no tienen texto en la exportación (resúmenes, botones, carruseles). |
| Actividad del bot | Del 14/11 al 04/12/2026. Personal humano intervino en 14 hilos; no se encontró ningún caso en que el bot respondiera después. |

| Caso | Resultado | Hilos |
|---|---|---|
| IG-001 doble «Sí, enviar» | Confirmado: la segunda confirmación reinicia la captura. | 3 (y 1 sin resultado visible) |
| IG-002 cancelar una corrección | Confirmado: cancela el pedido entero y la persona vuelve a escribir todos sus datos. Ocurrió el 04/12, después de los merges del 28/11. | 1 |
| IG-003/004 títulos largos, parciales o coloquiales | Confirmado: «no entendí» o «no encontramos» con títulos reales o casi exactos. | 7 |
| IG-005 varios datos en un mensaje | Parcial: en un hilo se volvieron a pedir datos válidos; en otro solo se repidió el correo inválido. | 2 |
| IG-006 postback repetido | Confirmado: la petición de datos se envía dos veces. | 3 |
| IG-007 varias preguntas en un mensaje | Parcial: se responde solo una. | 3 |
| IG-008 maestría frente a diplomado | Parcial: una consulta por una maestría terminó en un diplomado de nombre parecido. | 1 |
| IG-009 costos | La política se cumple: nunca se muestra un monto. Falla cuando la pregunta llega junto a una publicación compartida: el bot pregunta por qué programa. | ≈26 consultas |
| IG-010 cortesía | Confirmado: «gracias» durante la captura provoca «Todavía necesitamos…»; tras confirmar, un dato suelto reinicia la captura; «ok» recibe «no entendí». | 4 |
| IG-011 modalidad contradictoria | Parcial: una ficha dice «semipresencial» y su descripción habla de plataforma virtual y Zoom. Es un dato de WordPress. | 1 ficha |
| IG-012 fichas largas | Confirmado: 680–980 caracteres, descripciones cortadas con «…». | 12 tipos de ficha |
| IG-013 filas sin texto | Confirmado. | 141 filas |
| Publicación o historia compartida sin pregunta | Confirmado: el bot pregunta «¿Sobre qué programa…?», también ante reacciones. | ≈10 |
| Tarjeta de carrusel duplicada | Confirmado. | 1 |
| Bucle con la respuesta automática de otra cuenta | Confirmado, en dos fechas. | 1 |
| Dos personas o dos correos mezclados; foco viejo frente a sigla nueva | No observado. Cubierto por #134 y #137. | 0 |

Fallos observados que el plan no lista:

- Publicación compartida más una pregunta real recibe «fuera de alcance» o «no podemos ver imágenes».
- Un tema equivocado inferido de una publicación compartida.
- La respuesta «1» al menú numerado no se reconoce.
- La misma pregunta se repite tres o cuatro veces (por ejemplo, el nivel académico cuando la persona responde con su profesión).
- Preguntas válidas reciben «No pudimos entender» (4 hilos).
- La respuesta pública a comentarios dice «mensaje privado» (#125).

**Límite:** no se sabe qué commit corría en producción cada día. El último despliegue documentado es del 10/11/2026 y el PR #2 sincronizó con producción el 27/11. Los hilos posteriores al 28/11 pueden reflejar o no los PR de ese día.

### 10.4 Prioridad ajustada por la evidencia

1. F1.1, confirmación y corrección (IG-001, IG-002, IG-006; #78, #34, #36): confirmados en conversaciones reales y afectan la única escritura del sistema.
2. Cortesía y preguntas repetidas (IG-010; #30, #31): frecuentes y de bajo costo.
3. Publicaciones compartidas con pregunta (#7, #18, #28) y resolución de títulos (#23): la mayor cantidad de hilos.
4. El resto sigue el orden de §5. La pausa humana (#65) se mantiene en P1: no se observó al bot responder tras una intervención.

## 11. Estado de seguimiento

```yaml
paquete: F0
estado: en curso
sha_base: 3575f6e63023fdda543127a0854a0583d84b79ea
sha_resultado: null
issues: [98, 122, 23, 24]
regresiones: [R01, R02, R04, R05, R09, R22]
evidencia:
  - "§10: verificación de repositorio, GitHub, código y exportación de Instagram"
  - "tests/application/test_regresiones_plan_maestro.py: 7 guardias que pasan y 4 xfail estrictos con la conducta observada"
comandos_y_resultados:
  - comando: "pytest -q --cov-fail-under=97 (Python 3.13 en contenedor, PostgreSQL 17, BACKUP_TEST_POSTGRES=1)"
    resultado: "1949 passed, 4 xfailed, cobertura 97,91 %. Falló test_backup_se_restaura_en_postgresql_17 porque el contenedor no tiene el cliente docker."
  - comando: "pytest -q tests/interfaces/deploy/test_backup_db.py (en el host, con docker y PostgreSQL 17)"
    resultado: "6 passed"
defectos_reproducidos:
  - "R01/IG-001: si el modelo elige pedir_informacion ante un segundo «Sí, enviar», se reabre la captura (no hay recibo del registro). Sin escritura duplicada."
  - "R02/IG-002: «Cancelar» después de «Corregir un dato» cancela todo el pedido y se pierden los datos."
  - "R04/IG-005: un nivel académico inválido descarta toda la extracción; solo sobrevive el correo."
  - "R09/IG-010: «gracias» durante la captura recibe el pedido genérico «Todavía necesitamos…»."
guardias_que_pasan: ["#53 consentimiento", "R01 con selector que no reabre", "R05 postback repetido", "R22 (4 casos, 0 escrituras)"]
pr: null
riesgos:
  - "La exportación está incompleta (33 carpetas sin JSON); las tasas son cotas inferiores."
  - "Se desconoce el commit desplegado en cada fecha de la exportación."
  - "R05 pasa al nivel del agente, pero IG-006 aparece en tres hilos reales. Falta probar el camino webhook → inbox → worker con dos postbacks de distinto timestamp, o confirmar que producción corría código anterior."
bloqueos: []
requiere_aprobacion: false
siguiente: F1.1
```

```yaml
paquete: F1.1
estado: PR abierto
sha_base: 359575f
issues: [78, 34, 36]
regresiones: [R01, R02]
evidencia:
  - "Recibo de un turno (EstadoConversacion.registro_reciente, evento ConsultaRegistrada): un «Sí, enviar» o token repetido tras registrar responde TEXTO_YA_REGISTRADA sin IA y sin reabrir la captura."
  - "En la corrección se ofrecen «Volver al resumen» y «Cancelar pedido»; «Cancelar» a secas vuelve al resumen con una confirmación nueva; la cancelación explícita cierra el pedido."
comandos_y_resultados:
  - comando: "pytest -q --cov-fail-under=97 (PostgreSQL 17, BACKUP_TEST_POSTGRES=1, en ubuntu-local)"
    resultado: "1957 passed, 2 xfailed (R04, R09), cobertura 97,89 %"
riesgos:
  - "El recibo solo se consume en un turno ordinario; una apertura por comentario en medio no lo limpia. Efecto: un «sí» posterior recibe el aviso «ya quedó registrada»."
cambios_de_esquema: "Campo nuevo registro_reciente en la sesión serializada; las sesiones sin la clave se leen con valor vacío."
rollback: "Revertir el commit; las sesiones guardadas con la clave nueva se siguen leyendo, porque desde_dict ignora claves desconocidas."
siguiente: "F1.2 (#46, #77, #99, #100) o cortesía y extracción (R04, R09)"
```
