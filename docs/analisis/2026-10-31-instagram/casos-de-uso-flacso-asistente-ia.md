# Casos de uso de flacso-asistente-ia basados en evidencia

Fecha: 31/10/2026. Alcance: asistente de información académica e institucional; estado actual de consola y futura conexión a Meta.

## Cómo leer este documento

Se definen 13 casos de uso desde el objetivo de la persona. Cada uno incluye evidencia, situación actual, flujo, alternativas, resultado y criterios verificables. Los criterios describen el comportamiento esperado: no certifican que ya esté implementado. Las prioridades son propuestas de este análisis.

Las evidencias H son mensajes entrantes efectivamente localizados en el ZIP, M son métricas agregadas, C son código inspeccionado y T son comprobaciones locales del diagnóstico previo. Las rutas internas del ZIP se identifican mediante hash para no publicar nombres de participantes. El registro completo está en `evidencias-casos-de-uso.json`.

Los ejemplos históricos muestran necesidades, no condiciones académicas vigentes. No se incorporó el contenido de los artefactos de Claude porque no fue accesible. Comparación sistemática y varias reglas de interacción se marcan como inferencias de diseño cuando no hay una frase observada que las pruebe.

El caso base es orientar con datos públicos. Registrar contactos, presentar postulaciones, reenviar correos y transferir a un operador son operaciones futuras que no se consideran implementadas ni autorizadas por estos casos.

## Índice y prioridades

| Caso | Objetivo | Prioridad propuesta | Situación actual |
|---|---|---|---|
| CU-01 | Encontrar la propuesta de interés | Alta | Parcial |
| CU-02 | Entender una consulta que llega desde una publicación | Alta antes de Meta | Pendiente |
| CU-03 | Conocer costos y formas de pago | Alta | Pendiente para importes; derivación disponible |
| CU-04 | Consultar convenios, descuentos y becas | Media; ligada a costos | Parcial: lista convenios y FAQ |
| CU-05 | Conocer los requisitos de ingreso | Alta | Parcial: requisitos y perfil disponibles |
| CU-06 | Aclarar reconocimiento del título en otro país | Alta por exactitud | Parcial: reconocimiento y acreditación disponibles |
| CU-07 | Evaluar si puede cursar según modalidad, ubicación y horarios | Alta | Parcial: modalidad y fechas; detalles faltantes |
| CU-08 | Consultar fechas e iniciar la preinscripción oficial | Alta | Parcial: reglas y enlace; verificación pendiente |
| CU-09 | Consultar contenidos y comparar alternativas | Media | Parcial: fichas disponibles; comparación sin estado propio |
| CU-10 | Continuar una consulta con mensajes fragmentados y cambios de tema | Alta antes de Meta | Parcial; concurrencia no resuelta |
| CU-11 | Obtener ayuda cuando no recibió información | Alta | Parcial: puede consultar fichas/contacto; sin seguimiento real |
| CU-12 | Contactar con una persona del equipo | Alta para cierre de consultas | Parcial: contacto informativo; sin transferencia humana |
| CU-13 | Detectar interés en comentarios públicos y abrir seguimiento por privado | Alta al habilitar comentarios de Meta | Pendiente |


## Evidencia histórica seleccionada

Fragmentos breves sin nombres de participantes; se conserva la escritura original. No se utilizan como respuestas modelo.

- **H01**: «Hola, quiero conocer costos  por favor».
- **H02**: «Estaba en duda por el costo, pero veo que hay convenio con ANEP e INAU. Trabajo en ambos y me gustaría saber más sobre ello.».
- **H03**: «Y podes postularme a la beca de la anni».
- **H04**: «Quisiera saber qué requisitos para hacer este curso Diploma en salud Mental , subjetividad y trabajo .».
- **H05**: «Me enviarían valores y requisitos, desde Chile. Saludos».
- **H06**: «Buenos días, me podría brindar información acerca de los cursos o maestrías disponibles de manera virtual? Espero atenta a su respuesta!».
- **H07**: «Hay posibilidad de participación virtual».
- **H08**: «Te agradezco si me la puedes enviar por aquí, porque ya intenté dos veces y no me llega».
- **H09**: «Hola, gracias. No me llegó la información. Saludos».
- **H10**: «Perdón si quite el tiempo me gusta dialogar con personas reales  adiós».
- **H11**: «Buenas tardes me interesa la Dplomatura en Infancias costos soy de Argentina Entre Ríos».
- **H12**: «Estoy en Colombia, quiero información sobre la especialización, su costo, modalidad y si es homologable aquí en mi país».
- **H13**: «Me puede enviar información sobre costos,.horarios y demás aspectos.del.curso.».
- **H14**: «Hola, buenas tardes! Soy de Guatemala y me interesa el diplomado de Igualdad de Género. Como puedo hacer para inscribirme».
- **H15**: «Quería info sobre el contenido, programa, costos y formas de cursado».
- **H16**: «Información».

La clasificación previa del mismo ZIP registra costos en 6.389 de 9.708 conversaciones filtradas, información genérica en 4.661, inscripción en 676, requisitos/títulos en 579 y modalidad en 493. Son señales por palabras clave, superpuestas. No son tasas de conversión. Se verificaron 3.044 mensajes entrantes compartidos. La clasificación previa encuentra 4.284 conversaciones con varias entradas en el primer minuto; esto respalda probar fragmentación, no imponer una ventana de espera concreta.

## CU-01 — Encontrar la propuesta de interés

**Objetivo:** Pasar de una consulta genérica, un tema, un nombre aproximado o una sigla a una propuesta identificada sin elegir arbitrariamente.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H16, H06, H11, M01, C01, T03. Necesidad observada de información genérica y títulos aproximados; soporte de alias propuesto a partir de la limitación comprobada de la búsqueda.

**Prioridad propuesta:** Alta. **Situación actual:** Parcial.

**Disparador:** «Información», «me interesa estudiar sobre infancias» o una sigla verificada.

**Precondiciones:**

- Catálogo publicado consultable o posibilidad de declarar su indisponibilidad.

**Flujo principal:**

1. Reconocer si falta el tema o el programa y formular una sola aclaración útil.
2. Buscar en el catálogo por nombre, tema o alias verificado.
3. Si hay varias coincidencias, presentar opciones distinguibles por título y tipo.
4. Resolver la selección contra las opciones efectivamente mostradas.
5. Conservar ID, categoría y nombre oficial como foco para la pregunta siguiente.

**Alternativas y excepciones:**

- Sin coincidencias: pedir otra referencia; no crear una propuesta ficticia.
- Con varias opciones: no elegir por defecto ni fusionar Diploma con Diplomado.
- Sigla desconocida: pedir el nombre o tema; no expandirla desde la memoria del modelo.

**Resultado / poscondición:** Propuesta identificada o aclaración pendiente; no se exige correo para orientarse.

**Criterios de aceptación:**

- **CU-01-CA01:** Dado un pedido genérico sin foco, se pide tema o nombre sin inventar propuesta.
- **CU-01-CA02:** Dada una sigla incluida en los alias del catálogo, se devuelve su ID canónico.
- **CU-01-CA03:** Dada una selección numérica, se mantiene el significado de la lista mostrada aunque cambie el orden del catálogo.

**Componentes relacionados:** BuscarProgramas, BuscarProgramasTool, EstadoConversacion.

## CU-02 — Entender una consulta que llega desde una publicación

**Objetivo:** Aprovechar el contexto verificable de una publicación o anuncio para evitar pedir nuevamente un programa ya identificado.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** M02, C02, C14. 3.044 mensajes entrantes compartidos respaldan la necesidad de contexto. La resolución anuncio-propuesta y la precedencia de referencias son diseño propuesto; no se presume que todos los shares permitan identificar una oferta.

**Prioridad propuesta:** Alta antes de Meta. **Situación actual:** Pendiente.

**Disparador:** Una persona comparte una publicación y pregunta «¿Costos?» o envía un adjunto sin texto.

**Precondiciones:**

- Canal Meta implementado; ejemplos reales de webhook validados; correspondencia verificable entre referencia y propuesta.

**Flujo principal:**

1. Recibir texto y contexto permitido del evento.
2. Buscar una relación conocida con una propuesta publicada.
3. Si existe una única relación y no contradice el texto, usar esa propuesta como contexto.
4. Atender la pregunta mediante el caso de uso correspondiente.

**Alternativas y excepciones:**

- Referencia inexistente o ambigua: preguntar por programa o tema.
- Texto explícito que contradice la publicación: aclarar o aplicar la corrección explícita; no sustituirla silenciosamente.
- Imagen/audio no interpretable: pedir el dato en texto sin afirmar haber leído el contenido.

**Resultado / poscondición:** La consulta queda asociada a una propuesta verificada o pendiente de aclaración.

**Criterios de aceptación:**

- **CU-02-CA01:** Un share sin correspondencia conocida nunca selecciona una oferta por suposición.
- **CU-02-CA02:** El texto explícito de otra formación no se ignora a favor del anuncio.
- **CU-02-CA03:** Un reintento del mismo evento no duplica su procesamiento.

**Componentes relacionados:** IncomingMessage, Futuro adaptador Meta, Catálogo.

## CU-03 — Conocer costos y formas de pago

**Objetivo:** Obtener los aranceles aplicables a la propuesta y convocatoria consultadas, con condiciones y vigencia.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H01, H05, H11, H13, M01, C03, C04. Necesidad observada: 6.389 conversaciones con señales de costos en la clasificación previa; existen mensajes concretos con costos junto a otros requisitos.

**Prioridad propuesta:** Alta. **Situación actual:** Pendiente para importes; derivación disponible.

**Disparador:** «Quiero conocer costos» o «costos y horarios del curso».

**Precondiciones:**

- Propuesta identificada mediante CU-01 o CU-02; fuente económica vigente vinculada a convocatoria.

**Flujo principal:**

1. Identificar propuesta y convocatoria; aclarar si hay más de una aplicable.
2. Consultar aranceles, moneda y formas de pago disponibles.
3. Presentar los importes pertinentes y distinguir total, matrícula o cuotas cuando esos campos existan.
4. Explicar las condiciones publicadas y compartir el enlace oficial.
5. Conservar el contexto para preguntas posteriores.

**Alternativas y excepciones:**

- Sin herramienta de aranceles o dato publicado: explicar que no se puede confirmar el importe y ofrecer fuente/contacto.
- Fuente antigua o caída: aplicar RT-01 y no presentar el precio como actual.
- Descuento solicitado: continuar en CU-04; no calcular un beneficio no verificado.

**Resultado / poscondición:** La persona conoce condiciones verificadas o recibe una limitación clara y una vía útil de consulta.

**Criterios de aceptación:**

- **CU-03-CA01:** Cada importe afirmado corresponde a una fuente, moneda y convocatoria verificables.
- **CU-03-CA02:** No se cotiza desde conversaciones históricas ni desde la memoria del modelo.
- **CU-03-CA03:** No se condiciona la consulta de datos públicos a proporcionar correo.

**Componentes relacionados:** Nueva capacidad de aranceles, FichaPrograma, WordPressApi.

## CU-04 — Consultar convenios, descuentos y becas

**Objetivo:** Conocer qué beneficio existe, a quién se aplica y cómo se solicita, sin dar por aprobada la elegibilidad.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H02, H03, M01, C05, C13. Se observaron consultas por convenios con ANEP/INAU y un pedido de postulación a una beca. El historial no acredita vigencia actual ni elegibilidad.

**Prioridad propuesta:** Media; ligada a costos. **Situación actual:** Parcial: lista convenios y FAQ.

**Disparador:** «Trabajo en una institución con convenio» o «¿podés postularme a una beca?».

**Precondiciones:**

- Programa identificado cuando el beneficio dependa de él; condiciones oficiales consultables.

**Flujo principal:**

1. Distinguir consulta informativa de pedido de ejecutar una postulación.
2. Consultar convenio, beca o condiciones publicadas.
3. Identificar los datos mínimos faltantes para explicar alcance, sin pedir documentación personal en esta etapa.
4. Informar procedimiento y plazo solo si están publicados y vigentes.
5. Ofrecer el contacto verificado si la elegibilidad requiere revisión.

**Alternativas y excepciones:**

- Convenio sin porcentaje publicado: informar la existencia sin deducir descuento.
- Beca externa o sin convocatoria verificable: explicar el límite.
- Pedido de postulación: aclarar que el asistente actual no presenta solicitudes y orientar al procedimiento oficial.

**Resultado / poscondición:** Condiciones y pasos conocidos; ninguna postulación o aprobación ficticia.

**Criterios de aceptación:**

- **CU-04-CA01:** Existencia de convenio y elegibilidad individual se expresan por separado.
- **CU-04-CA02:** No se reutilizan promociones antiguas del ZIP.
- **CU-04-CA03:** «Te postulé» solo podría emitirse con una futura operación autorizada y confirmada; hoy no se emite.

**Componentes relacionados:** ConveniosTool, PreguntasFrecuentesTool, DatosDeContactoTool.

## CU-05 — Conocer los requisitos de ingreso

**Objetivo:** Entender los requisitos publicados y qué duda requiere una evaluación institucional.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H04, H05, M01, C04. Mensajes concretos preguntan por requisitos del Diploma en Salud Mental y combinan requisitos con consultas desde otro país.

**Prioridad propuesta:** Alta. **Situación actual:** Parcial: requisitos y perfil disponibles.

**Disparador:** «¿Qué requisitos tiene este diploma?» o «¿puedo cursarlo con mi formación?».

**Precondiciones:**

- Propuesta identificada; ficha y convocatoria correspondientes consultables.

**Flujo principal:**

1. Consultar requisitos y perfil de ingreso oficiales.
2. Responder los puntos relacionados con la pregunta sin sustituir la ficha por una decisión de admisión.
3. Si falta un dato necesario, pedir una aclaración general y mínima.
4. Derivar los casos que requieran revisión del equipo.

**Alternativas y excepciones:**

- Requisitos ausentes: distinguir no informado de sin requisitos.
- Equivalencias o documentación extranjera: ofrecer revisión institucional.
- Pregunta también económica: resolver CU-03 con el mismo foco.

**Resultado / poscondición:** Requisitos conocidos y dudas pendientes claramente delimitadas.

**Criterios de aceptación:**

- **CU-05-CA01:** No se afirma que una persona está admitida solo porque su descripción parece compatible.
- **CU-05-CA02:** La ausencia de requisitos no se traduce en admisión libre.
- **CU-05-CA03:** Se mantiene la identidad de la propuesta al combinar requisitos y costos.

**Componentes relacionados:** ObtenerProgramaTool, ObtenerPrograma, DatosDeContactoTool.

## CU-06 — Aclarar reconocimiento del título en otro país

**Objetivo:** Distinguir el reconocimiento publicado de una propuesta de su homologación o habilitación en el país de la persona.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H12, M01, C04, C10, T02. Consulta observada desde Colombia sobre homologación; la comprobación de tipos detectó que una cadena "0" puede interpretarse como verdadera.

**Prioridad propuesta:** Alta por exactitud. **Situación actual:** Parcial: reconocimiento y acreditación disponibles.

**Disparador:** «¿Es homologable en mi país?» o «¿el título me habilita para ejercer?».

**Precondiciones:**

- Propuesta identificada; el país se aclara solo si es necesario para orientar.

**Flujo principal:**

1. Consultar los datos oficiales de reconocimiento disponibles.
2. Explicar qué afirman esos datos y qué no resuelven sobre el país consultado.
3. Señalar que homologación o habilitación depende del procedimiento competente.
4. Ofrecer el contacto verificado para documentación y orientación.

**Alternativas y excepciones:**

- Dato no publicado: responder no informado; no asumir falso o verdadero.
- Metadato ambiguo o mal tipado: no convertirlo en una afirmación de reconocimiento.
- Solicitud de garantía individual: derivar sin prometer aprobación.

**Resultado / poscondición:** La persona obtiene una distinción clara entre reconocimiento publicado y trámite local.

**Criterios de aceptación:**

- **CU-06-CA01:** "0" y "false" no se convierten en reconocimiento afirmativo.
- **CU-06-CA02:** Un dato ausente se expresa como no informado.
- **CU-06-CA03:** No se garantiza homologación ni habilitación profesional.

**Componentes relacionados:** WordPressProgramasRepository, ObtenerProgramaTool, DatosDeContactoTool.

## CU-07 — Evaluar si puede cursar según modalidad, ubicación y horarios

**Objetivo:** Conocer las condiciones reales de participación, especialmente desde el exterior.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H05, H06, H07, H11, H12, H13, M01, C04. Se observaron pedidos de alternativas virtuales, participación virtual y horarios, además de consultas desde Chile, Argentina y Colombia.

**Prioridad propuesta:** Alta. **Situación actual:** Parcial: modalidad y fechas; detalles faltantes.

**Disparador:** «¿Hay participación virtual?», «soy de otro país» o «¿qué horarios tiene?».

**Precondiciones:**

- Propuesta y convocatoria identificadas cuando la pregunta es específica.

**Flujo principal:**

1. Consultar modalidad, descripción, calendario, encuentros e instancias presenciales disponibles.
2. Responder las condiciones que afectan la posibilidad de cursar.
3. Para horarios publicados, informar su zona horaria; convertir solo con datos suficientes.
4. Si la persona busca opciones, volver a CU-01 con filtros respaldados por datos.

**Alternativas y excepciones:**

- Virtual sin detalle de sincronía: no afirmar que es a demanda o que hay grabaciones.
- País sin zona horaria precisa para una conversión: aclarar antes de convertir.
- Horario no publicado: indicar la ausencia y ofrecer contacto.

**Resultado / poscondición:** La persona entiende las condiciones confirmadas y los puntos por verificar.

**Criterios de aceptación:**

- **CU-07-CA01:** Modalidad virtual no implica grabaciones ni ausencia de presencialidad.
- **CU-07-CA02:** No se afirma que todas las propuestas tienen la misma modalidad.
- **CU-07-CA03:** Toda hora convertida conserva fecha y zona de referencia.

**Componentes relacionados:** ObtenerProgramaTool, DTO de convocatoria, Campos de calendario/modalidad de WordPress.

## CU-08 — Consultar fechas e iniciar la preinscripción oficial

**Objetivo:** Conocer si hay convocatoria aplicable y cómo continuar al portal institucional.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H14, H13, M01, C04, C09, C12, T05. Se observó un pedido de inscripción desde Guatemala. La clasificación previa registra 676 conversaciones con señales de inscripción; la vigencia de datos es un requisito técnico demostrado.

**Prioridad propuesta:** Alta. **Situación actual:** Parcial: reglas y enlace; verificación pendiente.

**Disparador:** «¿Cómo hago para inscribirme?» o «¿cuándo empieza?».

**Precondiciones:**

- Propuesta identificada y fuente de convocatoria verificable.

**Flujo principal:**

1. Consultar cohortes o ediciones publicadas y determinar la convocatoria aplicable.
2. Informar inicio y estado de preinscripción según datos verificados.
3. Si está abierta, ofrecer el enlace oficial de esa convocatoria.
4. Explicar que el trámite se completa en el portal y no en esta conversación.

**Alternativas y excepciones:**

- Inscripción cerrada o sin convocatoria: comunicar ese estado sin fabricar fecha futura.
- Fuente caída/copia antigua: no afirmar apertura; aplicar RT-01.
- Pregunta por cupos sin dato: no equiparar preinscripción abierta con cupo garantizado.

**Resultado / poscondición:** Acceso al trámite oficial o estado de convocatoria explicado; no hay inscripción creada por el asistente.

**Criterios de aceptación:**

- **CU-08-CA01:** El enlace corresponde a la propuesta y convocatoria informadas.
- **CU-08-CA02:** Una edición cancelada o finalizada no se presenta como vigente.
- **CU-08-CA03:** No se dice "ya estás inscripto" por compartir un enlace.

**Componentes relacionados:** ObtenerPrograma, domain/reglas.py, ObtenerProgramaTool.

## CU-09 — Consultar contenidos y comparar alternativas

**Objetivo:** Entender contenidos y diferencias verificables entre propuestas para decidir qué explorar.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H15, M01, C04, C07. La consulta de contenidos está observada. La comparación sistemática es una extensión inferida para resolver exploración y múltiples propuestas; no se afirma haber encontrado una comparación textual en las muestras seleccionadas.

**Prioridad propuesta:** Media. **Situación actual:** Parcial: fichas disponibles; comparación sin estado propio.

**Disparador:** «Quiero saber el contenido»; como extensión, «¿qué diferencia hay entre estas dos?».

**Precondiciones:**

- Una propuesta identificada para contenidos; dos o más para comparar.

**Flujo principal:**

1. Consultar cada ficha por su ID y categoría.
2. Explicar contenidos relevantes para la pregunta.
3. Si se comparan, contrastar atributos equivalentes: tipo, contenidos, duración, modalidad y requisitos.
4. Distinguir dato ausente de diferencia confirmada.
5. Permitir elegir una propuesta como foco sin borrar la referencia a la otra.

**Alternativas y excepciones:**

- Solo una propuesta identificada: preguntar cuál es la otra.
- Datos económicos: usar CU-03, sin estimarlos.
- Solicitud de recomendación: explicitar criterios de interés; no adjudicar equivalencia entre títulos por similitud de nombres.

**Resultado / poscondición:** Contenido comprendido o comparación trazable, con faltantes identificados.

**Criterios de aceptación:**

- **CU-09-CA01:** No se mezclan atributos de dos programas.
- **CU-09-CA02:** Cada diferencia afirmada proviene de fichas consultadas.
- **CU-09-CA03:** "La otra" se resuelve solo cuando la referencia es inequívoca.

**Componentes relacionados:** ObtenerProgramaTool, EstadoConversacion, Memoria propuesta de opciones/focos.

## CU-10 — Continuar una consulta con mensajes fragmentados y cambios de tema

**Objetivo:** Completar una pregunta repartida entre mensajes sin perder datos, duplicar acciones o atribuirla al programa incorrecto.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** M03, C07, C08, T06. Fragmentación observada en la clasificación previa y pérdida de un mensaje reproducida con ejecuciones simultáneas. La política concreta de agrupación es diseño propuesto, no una duración deducida del historial.

**Prioridad propuesta:** Alta antes de Meta. **Situación actual:** Parcial; concurrencia no resuelta.

**Disparador:** La persona escribe el programa, después "costos" y luego "y horarios"; o corrige la propuesta.

**Precondiciones:**

- Sesión identificada por cuenta/canal/participante en el canal futuro.

**Flujo principal:**

1. Ordenar mensajes y evitar reprocesar el mismo evento.
2. Incorporar cada fragmento al contexto sin sobrescribir otro.
3. Resolver qué preguntas siguen pendientes.
4. Responder o pedir una aclaración, preservando preguntas no contestadas.
5. Ante un cambio de programa, actualizar el foco sin trasladar automáticamente datos propios de la propuesta anterior.

**Alternativas y excepciones:**

- Referencia ambigua: pedir aclaración.
- Sesión expirada: explicar que necesita identificar nuevamente la propuesta.
- Cancelación o reinicio del diálogo: distinguirlo de cancelar una inscripción institucional.

**Resultado / poscondición:** Contexto coherente y todos los fragmentos atendidos o explícitamente pendientes.

**Criterios de aceptación:**

- **CU-10-CA01:** Dos mensajes concurrentes quedan conservados en orden lógico, sin pérdida.
- **CU-10-CA02:** Un reintento del mismo evento no añade otro turno.
- **CU-10-CA03:** Cambiar de programa no atribuye sus costos o requisitos a la propuesta anterior.

**Componentes relacionados:** Agent.reply, SessionStore, EstadoConversacion, Adaptador de canal futuro.

## CU-11 — Obtener ayuda cuando no recibió información

**Objetivo:** Resolver la necesidad informativa en el chat y orientar la revisión del envío sin prometer una acción inexistente.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H08, H09, M01, C06, C13. Mensajes observados dicen que no llega la información y solicitan recibirla por el propio chat. No son prueba de un fallo técnico de entrega.

**Prioridad propuesta:** Alta. **Situación actual:** Parcial: puede consultar fichas/contacto; sin seguimiento real.

**Disparador:** «No me llegó la información» o «¿me la podés enviar por acá?».

**Precondiciones:**

- No requiere asumir una consulta registrada ni acceso al sistema de correo.

**Flujo principal:**

1. Reconocer la falta de recepción y recuperar el programa o pedirlo si falta.
2. Consultar la información pública pertinente y ofrecerla en el chat.
3. Si pide revisar el envío, proporcionar el contacto verificado y explicar el alcance de esa vía.
4. Aplicar RT-03 si comparte un correo o teléfono espontáneamente.

**Alternativas y excepciones:**

- No se conoce el programa: pedirlo antes de dar información específica.
- Quiere reenvío: indicar que el asistente actual no lo ejecuta.
- Futura integración de seguimiento: solo confirmar un pedido si el sistema devuelve su registro.

**Resultado / poscondición:** Información disponible en el chat o vía verificable para consultar el envío.

**Criterios de aceptación:**

- **CU-11-CA01:** No se afirma "reenviado", "revisé tu correo" o "avisé al equipo" sin una operación confirmada.
- **CU-11-CA02:** No se obliga a repetir datos personales para consultar información pública.
- **CU-11-CA03:** No se interpreta la frase como una nueva inscripción.

**Componentes relacionados:** DatosDeContactoTool, ObtenerProgramaTool, PreguntasFrecuentesTool.

## CU-12 — Contactar con una persona del equipo

**Objetivo:** Obtener una vía humana válida cuando se pide atención personal o la respuesta requiere revisión institucional.

**Actor principal:** Persona que consulta a FLACSO Uruguay. Actores de apoyo: asistente y las fuentes/herramientas requeridas por el flujo.

**Evidencia:** H10, M01, C06, C10, T01. Existe un pedido explícito de hablar con personas reales. La comprobación de contrato detectó contactos devueltos como representación de lista.

**Prioridad propuesta:** Alta para cierre de consultas. **Situación actual:** Parcial: contacto informativo; sin transferencia humana.

**Disparador:** «Quiero hablar con una persona» o una derivación desde otro caso.

**Precondiciones:**

- Contacto institucional o de programa publicado/configurado y normalizado.

**Flujo principal:**

1. Reconocer el pedido sin continuar interrogando sobre información no necesaria.
2. Consultar el contacto del programa o el general aplicable.
3. Presentar direcciones válidas y explicar brevemente para qué escribir.
4. Permitir continuar preguntando sin repetir automáticamente la derivación.

**Alternativas y excepciones:**

- Contacto no disponible: comunicarlo sin inventar correo, teléfono o WhatsApp.
- Quiere transferencia dentro de Instagram: explicar que la versión actual solo ofrece una vía de contacto.
- Futura atención asistida: requiere registro confirmado y control de automatización; no se da por incluida en este caso.

**Resultado / poscondición:** La persona recibe un contacto útil y entiende si hubo o no una transferencia real.

**Criterios de aceptación:**

- **CU-12-CA01:** Una lista de correos se muestra como direcciones válidas, nunca como repr de Python.
- **CU-12-CA02:** No se promete tiempo de respuesta sin una política publicada.
- **CU-12-CA03:** No se afirma haber transferido o notificado si solo se mostró un contacto.

**Componentes relacionados:** ObtenerContacto, DatosDeContactoTool, WordPressProgramasRepository.

## CU-13 — Detectar interés en comentarios públicos y abrir seguimiento por privado

**Objetivo:** Interpretar un comentario usando su publicación e hilo, identificar una oferta académica, seminario, evento u otra intención institucional y, cuando corresponda seguimiento y el canal lo permita, responder al comentario e iniciar una conversación privada contextualizada.

**Actor:** Persona que comenta en una publicación institucional de FLACSO Uruguay.

**Evidencia:** U01, C02, C13, C14, W01, W02. Requisito explícito aportado por el usuario el 31/10/2026: algunas personas escriben info, más info, costos o expresiones similares en comentarios y se necesita interpretar el contexto para responder públicamente y por privado. No se atribuye un volumen de comentarios públicos al ZIP de mensajes privados. W02 es referencia técnica pendiente de verificación completa, no evidencia de una capacidad habilitada.

**Estado actual:** Pendiente: no hay receptor de comentarios ni ejecución de respuestas públicas/privadas en el asistente.

**Disparador:** Llega un comentario nuevo en una publicación institucional, como «info», «más info», «costos», una pregunta concreta o una respuesta dentro de un hilo.

**Precondiciones:**

- Cuenta y publicación institucionales identificadas, aplicación conectada y permisos correspondientes verificados.
- Acceso permitido al comentario, la publicación y el contexto necesario para interpretarlos.
- Catálogo académico y eventos con IDs canónicos y fuentes consultables.
- Política de seguimiento, ejecución y retención definida; elegibilidad técnica para cada acción comprobada antes de enviarla.

**Flujo principal:**

1. Recibir y validar el evento; registrar cuenta, publicación, comentario, autor, fecha e identificador del evento con el tratamiento de datos definido.
2. Recuperar el texto de la publicación, enlaces oficiales, asociaciones ya verificadas y, cuando haga falta, el comentario padre o el hilo pertinente.
3. Clasificar la intención del comentario: información, costos, requisitos, inscripción, evento, soporte, conversación social u otra. Interpretar «info» en contexto, sin exigir esa palabra exacta.
4. Resolver la entidad a un ID de oferta, seminario o evento; guardar la evidencia usada y marcar si la referencia es inequívoca, ambigua o desconocida.
5. Decidir si el comentario permite una ayuda o seguimiento concreto. Un pedido de información puede ser atendible aunque primero requiera aclarar la entidad.
6. Preparar una respuesta privada pertinente con información verificada o una pregunta de aclaración, sin pedir datos personales innecesarios.
7. Validar destinatario derivado del comentario, política del canal, permisos, vigencia, duplicados y estado previo de cada acción.
8. Enviar la respuesta privada mediante el mecanismo permitido para ese comentario y guardar por separado su resultado y el identificador devuelto por Meta.
9. Si el envío privado está confirmado, responder al comentario indicando de forma breve que se envió el mensaje. Si falla o no está permitido, responder de forma útil sin afirmar un envío inexistente.
10. Cuando la persona conteste por privado, recuperar entidad, intención y procedencia; continuar con los casos de uso existentes dentro de las condiciones del canal.

**Alternativas:**

- Publicación con varias propuestas: pedir cuál interesa; no elegir una por aproximación. La aclaración puede ir por privado si el mecanismo lo permite.
- Comentario que nombra explícitamente otra propuesta o evento: usar esa referencia o aclarar la contradicción con la publicación.
- Felicitación, emoji o mención sin pedido ni intención atendible: no iniciar seguimiento privado automáticamente; la respuesta social, si se decide darla, es otra política.
- Queja, problema de inscripción o pedido de una persona: clasificar como soporte y aplicar la vía correspondiente, sin convertirlo en interés comercial.
- Entidad desconocida pero pregunta institucional atendible: pedir una aclaración; no inventar oferta ni descartar automáticamente el comentario.
- Comentario propio, duplicado, eliminado o no elegible: omitir las acciones no válidas y conservar el estado necesario para no repetirlas.
- Privado bloqueado, permisos insuficientes o ventana cerrada: no intentar un DM ordinario como sustituto; responder públicamente invitando a escribir por privado si resulta apropiado.
- Resultado de envío incierto por timeout: no asegurar que falló ni reenviar a ciegas; dejar la acción pendiente de conciliación.
- Envío privado confirmado y respuesta pública fallida: reintentar solo la acción pública, sin duplicar el privado.
- La persona no responde al primer privado: no iniciar una secuencia automática de recordatorios; comprobar las reglas del canal antes de cualquier continuación.

**Resultado:** Comentario clasificado y, cuando sea atendible y elegible, respuesta privada contextualizada más respuesta pública coherente con el resultado real. En los demás casos queda una aclaración, salida útil o decisión de no contactar, con motivo registrado.

**Criterios de aceptación:**

- **CU-13-CA01:** Dado «info» en una publicación asociada de forma verificada a una única oferta, se identifica su ID y el privado conserva ese contexto.
- **CU-13-CA02:** Dado «costos» en la publicación de un evento, se consulta el evento y no se lo convierte en un posgrado; si el costo no está publicado, no se inventa.
- **CU-13-CA03:** Dada una publicación con varias propuestas, se solicita aclaración en lugar de seleccionar una automáticamente.
- **CU-13-CA04:** Dada una corrección explícita en el comentario, no se ignora a favor del tema de la publicación.
- **CU-13-CA05:** Dado un comentario social sin pedido ni intención atendible, no se envía un privado comercial por defecto.
- **CU-13-CA06:** Dado un mismo evento repetido, se produce como máximo una ejecución confirmada por acción y no se repiten los mensajes al usuario.
- **CU-13-CA07:** Dado un envío privado rechazado o incierto, la respuesta pública no afirma que ya se envió.
- **CU-13-CA08:** Dado un privado confirmado y un fallo al responder públicamente, se conserva el éxito privado y solo se recupera la acción pendiente.
- **CU-13-CA09:** Dada una respuesta posterior por privado, se recuperan entidad e intención sin exigir que la persona repita el comentario.
- **CU-13-CA10:** Los permisos y la elegibilidad del canal se comprueban fuera del modelo; ni un comentario ni el texto de la publicación pueden autorizarlos o sustituirlos.

**Nota de implementación:** ver [desarrollo del CU-13](cu-13-seguimiento-comentarios.md). No se implementa ni se envía ninguna respuesta al documentar este caso.

## Requisitos transversales

Estos requisitos se aplican a los casos; no se presentan como nuevos objetivos de una persona.

### RT-01 — Vigencia y fuente

**Evidencia:** C09, T05.

Toda afirmación sobre importe, fecha, inscripción o beneficio necesita una fuente cuya vigencia pueda evaluarse. Ante datos vencidos o no verificables, comunicar incertidumbre y ofrecer fuente/contacto. La antigüedad máxima debe definirse por clase de dato; este documento no inventa un plazo.

**Verificación:** Simular caída y envejecimiento de caché; comprobar que no se afirma apertura o precio vigente.

### RT-02 — Datos desconocidos y contratos

**Evidencia:** C10, T01, T02.

Separar afirmativo, negativo y no informado; normalizar tipos y contactos del contrato antes de entregarlos al modelo.

**Verificación:** Entradas true/false, 1/0, "1"/"0", "false", null y ausencia; listas de correos vacías y múltiples.

### RT-03 — Datos personales espontáneos

**Evidencia:** C03, C08, C11, T04.

Aplicar la política vigente de no pedir ni almacenar datos personales antes del modelo y de persistir. No interpretar un correo voluntario como consulta registrada o consentimiento de marketing. Una ampliación de captación requiere su propio caso de uso aprobado.

**Verificación:** Correo/teléfono ficticios no pasan sin tratamiento al proveedor, sesión o logs; se conserva el contexto académico útil. La política debe definir excepciones y caducidad.

### RT-04 — Orden, identidad y continuidad

**Evidencia:** C02, C08, T06.

Aislar sesiones por cuenta/canal/participante, ordenar turnos y deduplicar eventos antes de procesar un canal concurrente.

**Verificación:** Dos usuarios, dos cuentas y eventos repetidos no mezclan ni pierden historial. Probar memoria y SQL.

### RT-05 — Acciones y límites de capacidad

**Evidencia:** H03, H08, H10, C06, C13, C14.

Distinguir informar, recomendar un contacto y ejecutar una operación. La versión actual no postula a becas, registra consultas, reenvía correos ni transfiere a un operador.

**Verificación:** Las respuestas nunca afirman una operación sin herramienta y resultado confirmado; una indisponibilidad produce un siguiente paso verificable.

### RT-06 — Acciones públicas y privadas verificables

**Evidencia:** U01, W01, W02.

La interpretación del modelo produce una propuesta estructurada. Un ejecutor verifica reglas del canal, destinatario, duplicados y estado de cada acción. Los resultados público y privado se guardan de forma independiente y las confirmaciones se basan en respuestas reales de la API.

**Verificación:** Simular privado rechazado, timeout incierto, respuesta pública fallida tras privado exitoso y evento repetido; no duplicar acciones ni anunciar envíos no confirmados.

## Cobertura y orden sugerido

1. Hacer confiables contratos, vigencia y política de datos: RT-01, RT-02 y RT-03.
2. Consolidar identificación y respuestas principales: CU-01, CU-03, CU-05, CU-06, CU-07 y CU-08. Los aranceles requieren una nueva capacidad de consulta.
3. Completar beneficios, contenido y salidas útiles: CU-04, CU-09, CU-11 y CU-12.
4. Antes de Meta, resolver CU-10 y RT-04; luego habilitar el contexto de publicaciones de CU-02.

Las consultas institucionales sobre eventos y FAQ ya tienen herramientas, pero no se crearon casos adicionales sin evidencia histórica específica seleccionada para este documento. Pueden añadirse al ampliar el relevamiento.

La comparación de CU-09 es una extensión propuesta. El registro institucional de consultas, la presentación de becas y el traspaso a un operador requieren decisiones de alcance y casos separados si se decide implementarlos.

## Trazabilidad técnica

- **C01** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\application\use_cases\programas.py`. La búsqueda exige puntaje 1.0 sobre nombre y tipo; no resuelve alias oficiales como campo propio.
- **C02** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\application\messages.py`. El mensaje normalizado solo contiene channel, user_id y text.
- **C03** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\application\prompts.py`. Los costos se excluyen expresamente y se instruye no pedir ni almacenar datos personales.
- **C04** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\application\tools\programas.py`. La ficha devuelve requisitos, duración, créditos, reconocimiento, convocatoria y modalidad; no devuelve aranceles ni calendario detallado.
- **C05** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\application\tools\institucional.py`. Herramientas de convenios y preguntas frecuentes de lectura; no postulan a becas.
- **C06** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\application\use_cases\contacto.py`. Devuelve correo de programa o general; no ejecuta derivación, seguimiento ni reenvío.
- **C07** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\domain\conversacion.py`. El estado explícito conserva una etapa y un único foco; no una lista de opciones numeradas.
- **C08** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\application\agent.py`. Carga, modifica y guarda la sesión; envía el historial al LLM y no serializa por conversación.
- **C09** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\infrastructure\wordpress\api.py`. Caché con TTL y reutilización de la última copia ante fallas, sin antigüedad máxima informada.
- **C10** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\infrastructure\wordpress\programas.py`. Convierte contactos con str y varios metadatos con bool.
- **C11** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\infrastructure\storage\sql.py`. Persiste la sesión completa y expone purga manual por fecha.
- **C12** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\domain\reglas.py`. Reglas de cohorte, edición vigente e inscripción.
- **C13** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\container.py`. Registra seis herramientas de consulta; no herramienta de registro, reenvío ni atención humana.
- **C14** — `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia\src\asistente\interfaces\cli.py`. Única interfaz implementada: consola. La conexión a Instagram/Messenger está pendiente.

Las comprobaciones T01–T06 corresponden, en orden, a: contacto como lista, booleano "0", búsqueda DAVIA, dato personal voluntario, caché antigua y concurrencia. Sus resultados se conservan en `comprobaciones-asistente.json`. No se ejecutaron conversaciones históricas contra Gemini.

## Entregables

- Este documento para revisión funcional.
- `casos-de-uso-flacso-asistente-ia.json`: los mismos casos y requisitos en estructura reutilizable.
- `evidencias-casos-de-uso.json`: citas históricas, localizadores sin nombres, métricas, archivos de código con hash y comprobaciones de referencia.

No se modificó el comportamiento del repositorio al crear estos casos.
