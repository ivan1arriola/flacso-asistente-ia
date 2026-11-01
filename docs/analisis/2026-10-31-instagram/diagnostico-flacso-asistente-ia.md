# Diagnóstico de flacso-asistente-ia a partir del historial de Instagram

Fecha de revisión: 31/10/2026 (America/Montevideo).
Repositorio principal: `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia`.

## Conclusión

El proyecto tiene una base útil para un asistente de consulta institucional: separa dominio, herramientas, proveedor de IA y persistencia; consulta WordPress y mantiene un foco conversacional. Todavía es una aplicación de consola. Para cubrir las necesidades del historial hay que priorizar la fidelidad de las respuestas y los contratos de datos, los costos y condiciones económicas, la continuidad de las consultas y el canal de Meta.

No hace falta reconstruirlo como un recolector de correos. Su prompt actual excluye pedir datos personales y sus seis herramientas son de lectura. El registro de consultas, la atención humana efectiva y las comunicaciones posteriores son ampliaciones de producto que requieren un circuito explícito con el sistema institucional. No deben aparecer como promesas del modelo mientras no exista ese circuito.

## Alcance y evidencia

Se revisaron los archivos de `src/asistente`, las dos suites existentes, README, configuración y Docker. Se contrastaron los contratos que consume con el código local de `flacso-uruguay-plugin`, especialmente el catálogo y las APIs académicas. La carpeta del asistente no contiene un repositorio Git reconocible: no pude fijar el diagnóstico a un commit de ese proyecto.

Se recorrió el ZIP completo localmente, se verificó su SHA-256 y se revisaron muestras de consultas recientes sobre costos, becas, requisitos, modalidad y falta de recepción. El hash coincide con el análisis agregado del 14/10 que está en `flacso-meta-bot/docs/analysis`. Ese proyecto se utilizó como referencia histórica y de integración, no como destinatario de este diagnóstico.

Los dos artefactos de Claude aportados requieren iniciar sesión en el navegador disponible. No se accedió a su contenido ni se atribuyen requisitos a esos documentos. Tampoco se verificó un despliegue del asistente, la disponibilidad del modelo configurado o respuestas reales de Gemini. Las comprobaciones nuevas usan datos ficticios, un modelo simulado y transportes controlados; no se enviaron conversaciones del ZIP a un proveedor de IA.

## Qué necesita la gente según el historial

El recuento independiente confirma:

- 10.246 carpetas de conversación y 77.549 mensajes.
- 35.003 mensajes de otros participantes y 42.546 del remitente institucional.
- Cero errores al leer los JSON de conversaciones.
- 3.044 mensajes entrantes con objeto compartido (`share`).
- Enero y febrero de 2026 concentran 59.811 mensajes: el 77,1% del total.

La clasificación previa del mismo ZIP usa 9.708 conversaciones con texto entrante filtrado. Sus categorías son aproximadas, superpuestas y no fueron reclasificadas manualmente en esta revisión:

| Necesidad | Conversaciones con señal | Porcentaje de esa base |
|---|---:|---:|
| Costos, aranceles y pagos | 6.389 | 65,8% |
| Información/interés genérico | 4.661 | 48,0% |
| Inscripción y cupos | 676 | 7,0% |
| Requisitos, títulos y reconocimiento | 579 | 6,0% |
| Modalidad | 493 | 5,1% |
| País, exterior o ubicación | 304 | 3,1% |
| Contenidos | 160 | 1,6% |
| Becas, descuentos y convenios | 115 | 1,2% |

El análisis previo detecta también mensajes fragmentados en el primer minuto en el 44,1% de esa base. El recuento nuevo incluye avisos de sistema cuando cuenta cualquier contenido; por eso sus bases de texto y fragmentación no deben mezclarse con los porcentajes anteriores.

Las muestras recientes confirman necesidades que no desaparecen al bajar el volumen: conocer condiciones de convenios con instituciones, averiguar requisitos desde otro país, consultar alternativas virtuales y recibir una respuesta dentro del chat cuando el correo no llega. El archivo no permite medir entrega de correos, inscripción final o conversión comercial. Sus promociones históricas no son condiciones vigentes.

Implicación de producto: identificar de qué propuesta se habla, responder primero la pregunta con una fuente vigente y ofrecer un paso siguiente concreto. Ante «¿Costos?» sin contexto, pedir la propuesta; ante «¿y la otra?», conservar las referencias; ante «no me llegó», ofrecer ayuda sin afirmar que se reenvió algo.

## Lo que ya está implementado

| Capacidad | Evidencia | Alcance actual |
|---|---|---|
| Búsqueda de ofertas y seminarios | `application/use_cases/programas.py`, `tools/programas.py` | Catálogo canónico; coincidencia de todas las palabras |
| Ficha académica | `ObtenerProgramaTool` | Presentación, duración, horas, créditos, requisitos, modalidad, fechas e inscripción según entidad |
| Reglas de convocatoria | `domain/reglas.py` | Cohorte publicada y edición vigente; falta cobertura específica |
| Preguntas frecuentes, convenios y eventos | Herramientas registradas en `container.py` | Lectura desde WordPress |
| Contacto específico/general | `use_cases/contacto.py` | Devuelve un correo; no crea una solicitud ni avisa a un operador |
| Contexto conversacional | `domain/conversacion.py` | Etapa y un foco explícito; historial adicional para el modelo |
| Persistencia | Almacenes en memoria y SQL | Historial, resultados de herramientas y estado; PostgreSQL o SQLite |
| Independencia del proveedor | Puerto `LLMClient` | Gemini queda en infraestructura |
| Manejo básico de fallos | Registro de herramientas y agente | Errores de herramienta y respuesta alternativa del proveedor |

Estas capacidades deben conservarse y probarse. No corresponde listar modalidad o requisitos como funcionalidades totalmente ausentes.

## Correcciones prioritarias

### P1 — Corregir los correos del contrato WordPress

`infrastructure/wordpress/programas.py:92` y `:115` aplican `str(...)` al campo de correo. El plugin entrega `correo_oferta` y `correo_seminario` como listas de direcciones. El contrato se confirma en `class-academic-repositories.php:120`, `:131`, `class-oferta-academica.php:255` y `class-seminario.php:15`.

Comprobación local: una ficha con `correo_oferta: ["programa@example.invalid"]` termina en un contacto cuyo valor es `"['programa@example.invalid']"`. La herramienta entrega al modelo una representación de Python en lugar de una dirección o lista estructurada.

Cambio necesario: normalizar listas y valores heredados; devolver uno o varios contactos válidos de forma explícita. Si están vacíos, usar el contacto general configurado. Criterio de aceptación: ningún contacto contiene corchetes o comillas de una representación de Python.

### P1 — Hacer efectiva la política de datos personales

`application/prompts.py:18` indica que no se pidan ni almacenen datos personales. Sin embargo, `application/agent.py:44`, `:50` y `:72` agregan el texto al historial, lo envían al modelo y guardan la sesión sin filtrarlo. El almacén SQL serializa ese mismo texto.

Comprobación: «Mi correo es persona@example.invalid» llegó íntegro al modelo simulado y quedó en la sesión. No se envió ese dato ficticio a Gemini.

Cambio necesario: decidir y documentar qué datos conserva el asistente; si se mantiene la política actual, filtrar antes del modelo y del almacenamiento, no solo mediante una instrucción al modelo. Definir caducidad y ejecutar la purga: existe `purge_older_than`, pero no hay un proceso que la programe en la aplicación actual. Si luego se incorpora captación, mantener ese registro en un flujo explícito con confirmación e integración institucional.

### P1 — Distinguir información vigente de caché antigua

`infrastructure/wordpress/api.py:41` devuelve la última copia ante una caída sin límite de antigüedad ni metadatos de vigencia. El TTL de 300 segundos controla cuándo se intenta actualizar, pero no la edad máxima aceptada durante una falla.

Comprobación con reloj simulado: tras avanzar un año y hacer fallar la fuente, se sigue devolviendo una ficha con preinscripción abierta, sin indicación de que es una copia antigua. Esto no demuestra que haya ocurrido en producción; demuestra que el comportamiento está permitido por el código.

Cambio necesario: limitar antigüedad por clase de dato y transmitir fecha de consulta y estado de la fuente. Inscripción, aranceles, becas y fechas no deben afirmarse como actuales cuando ya no se pueden verificar. La presentación general puede tolerar una copia más antigua.

### P1 — Validar tipos y ausencia de datos de WordPress

El adaptador aplica `bool(...)` a reconocimiento MEC y acreditación. En Python, `bool("0")` y `bool("false")` son verdaderos. El repositorio PHP utiliza metadatos de WordPress y no normaliza todos estos campos en el DTO final.

Comprobación de contrato: `reconocido_mec: "0"` produce `True`. La presencia de ese formato en registros reales no se verificó. Además, un campo ausente se convierte en `False`, perdiendo la diferencia entre «no reconocido» y «no informado».

Cambio necesario: conversores explícitos y estados de dato desconocido. Aplicar pruebas a tipos reales del contrato. Separar reconocimiento institucional/publicado de homologación o habilitación profesional en otro país.

### P1 antes de Meta — Serializar cada conversación

`Agent.reply` realiza lectura, modificación y guardado sin exclusión por sesión. El almacén SQL hace un upsert de toda la sesión, sin control de versión. Dos ejecuciones pueden partir del mismo historial y sobrescribirse.

Comprobación: dos mensajes concurrentes de una misma sesión dejaron solo uno de los dos fragmentos en memoria. La consola actual procesa en serie, por lo que este problema aparece al agregar un canal concurrente, no en el recorrido normal de la CLI.

Cambio necesario: orden por conversación, deduplicación por evento y política de concurrencia compatible con el despliegue. La clave de sesión debe incluir cuenta institucional/canal/participante cuando se conecte Meta. Verificar el almacén SQL además del de memoria.

## Implementaciones y mejoras funcionales

### 1. Costos y condiciones económicas

Es la necesidad más frecuente y está excluida explícitamente en el prompt. No hay entidad, caso de uso ni herramienta de aranceles en el asistente. WordPress ya tiene referencias a `tabla_precio_id` en cohortes/ediciones y un dominio de tablas de precios; hay una base que inspeccionar y normalizar, no que transcribir desde chats antiguos.

Agregar una herramienta de aranceles vinculada a oferta y convocatoria concretas. Debe informar moneda, matrícula/cuotas cuando correspondan, alcance de cada importe, condiciones y vigencia. Para convenios y becas, distinguir existencia de un convenio de elegibilidad o descuento aplicable. Si falta una condición, derivar sin calcular ni prometer un beneficio.

Aceptación: un costo nunca se toma de la memoria del modelo o del ZIP; cada respuesta económica se puede rastrear al dato vigente de WordPress.

### 2. Identificación por siglas, temas y contexto

La búsqueda exige todas las palabras y solo compara nombre/tipo. `abreviacion` se carga al obtener una oferta, pero no participa en la búsqueda inicial del catálogo. Una búsqueda controlada de DAVIA no devolvió la oferta cuyo título completo sí se encontraba. Esto demuestra una limitación de la herramienta, no que Gemini siempre vaya a fallar: el modelo puede reformular, pero el sistema carece de una resolución garantizada de alias.

Agregar alias canónicos y siglas verificadas; tolerar errores comunes y consultas por temas sin mezclar Diploma/Diplomado. Devolver IDs, motivo de coincidencia y ambigüedad. Evitar una elección automática por aproximación cuando existan varias propuestas.

El mensaje normalizado solo contiene canal, usuario y texto. Para Instagram faltan identificador de evento, cuenta, fecha y contexto de publicaciones, anuncios y adjuntos. El ZIP acredita que hay contenido compartido, pero no define qué campos entregará el webhook real. Validar ejemplos de Meta y resolver únicamente correspondencias verificadas. El nombre que la persona escribe debe tener prioridad o provocar aclaración si contradice el contexto del anuncio.

### 3. Completar las fichas para las preguntas reales

Las fichas ya cubren varios datos, pero omiten campos que el plugin expone: descripciones detalladas de modalidad, calendario académico, encuentros sincrónicos, instancias presenciales y otros componentes. «Modalidad virtual» no resuelve si las clases son en vivo, qué días hay encuentros o si una persona desde otro país podrá participar.

Incorporar esos campos mediante DTOs validados y ofrecer respuestas por necesidad, no una ficha entera. Diferenciar fecha exacta de una previsión; país de la persona y zona horaria de la actividad; títulos/certificados y habilitación profesional. Mostrar el enlace de preinscripción solo cuando corresponda a una convocatoria confirmada.

### 4. Continuidad, opciones y comparación

El estado explícito guarda un único foco. El historial puede permitir comparaciones, pero las opciones mostradas, sus números y las propuestas anteriores no tienen una representación propia resistente al recorte de historial.

Agregar memoria acotada de propuestas y opciones, con referencias estables para «la otra», «la segunda» y cambios de tema. Evitar atribuir una pregunta vieja a una propuesta nueva. Probar mensajes breves y fragmentados. En las respuestas, pedir una aclaración a la vez y evitar repetir el contacto después de una derivación, sin impedir nuevas preguntas.

### 5. Seguimiento y atención humana

`datos_de_contacto` ofrece una dirección; no revisa recepción, no reenvía información y no crea un pedido para el equipo. El historial incluye personas que solicitan recibir información en el propio chat porque el correo no llega.

Para la primera versión, responder con la información disponible y un contacto verificable, explicando el límite. Si se quiere una derivación efectiva, integrar una solicitud institucional con identificador, estado y responsable. Si se incorpora registro, aprovechar el puente de Consultas de WordPress y el circuito Mautic existente, con confirmación y sin duplicar sus responsabilidades.

El valor predeterminado de `INSCRIPCIONES_EMAIL` está vacío. Validar una vía de contacto utilizable al iniciar o comunicar claramente su ausencia. No asumí que la configuración local o productiva esté incompleta: esta observación corresponde al valor predeterminado.

### 6. Canal y operación

Solo existe `interfaces/cli.py`. Para operar en Instagram/Messenger hacen falta recepción HTTP, verificación de firma, respuesta rápida al webhook, procesamiento durable, envío de mensajes, idempotencia y observabilidad. Mantener esas piezas fuera de dominio y aplicación.

Agregar límites de duración total, llamadas, tamaño de resultados y costo por interacción; el límite actual de rondas no es un presupuesto de tokens ni de tiempo. Cerrar recursos HTTP y SQL al apagar. Validar parámetros de configuración. Incorporar salud/disponibilidad, alertas sobre fallos y purga programada.

El contenido procedente de WordPress debe tratarse como datos, con evaluación de resistencia a instrucciones incluidas en textos. El prompt manda usar herramientas, pero esa instrucción por sí sola no verifica que una respuesta concreta esté respaldada por una fuente.

## Pruebas y evaluación que faltan

Las 10 pruebas existentes pasan con Python 3.14 en un entorno aislado creado para esta revisión. Cubren el bucle básico con modelo simulado, la firma de razonamiento y el almacén SQL con SQLite. No prueban por sí solas la exactitud académica, los contratos WordPress, PostgreSQL real o conversaciones reales con Gemini.

Priorizar:

1. Contratos de ofertas/seminarios: correos como listas, booleanos, campos ausentes, errores y fuentes antiguas.
2. Reglas de negocio: cohortes publicadas, numeración, ediciones planificadas/en curso/canceladas y preinscripción.
3. Búsqueda y diálogo: siglas, errores, ambigüedad, opciones numéricas, comparación y cambios de foco.
4. Privacidad y persistencia: dato personal voluntario, caducidad, reinicio y mensajes simultáneos.
5. Evaluación conversacional con casos sintéticos derivados del historial: herramientas elegidas, respaldo de cada dato, aclaraciones, brevedad, derivación y ausencia de promesas de acciones no ejecutadas.
6. Después, una evaluación controlada del proveedor real y del canal, con datos ficticios y un entorno de prueba.

No es necesario usar el ZIP como conjunto de entrenamiento. Sirve para construir una taxonomía de necesidades y casos de evaluación anonimizados/parafraseados. La información académica vigente debe seguir viniendo de WordPress.

## Orden de trabajo recomendado

| Orden | Entrega | Criterio para darla por terminada |
|---|---|---|
| 1 | Contratos y confiabilidad | Correos válidos, booleanos correctos/desconocidos, caché con vigencia y datos personales tratados según una política efectiva |
| 2 | Evaluación del dominio | Casos de historia y contratos, reglas de inscripción y búsqueda con resultados revisables |
| 3 | Aranceles y fichas completas | Respuestas a costos, horarios y condiciones con fuente y convocatoria verificables |
| 4 | Conversación | Siglas, opciones, comparación, cambios de tema y mensajes fragmentados sin perder contexto |
| 5 | Meta | Eventos autenticados, ordenados e idempotentes; envío y errores probados de punta a punta |
| 6 | Derivación/registro opcional | Solicitud realmente creada, estado verificable y comunicación institucional coherente |

La preparación de concurrencia e idempotencia es requisito previo a habilitar Meta; no debe quedar para después de exponer el canal.

## Archivos de evidencia adjuntos

- `metricas-verificadas.json`: recuento independiente del ZIP, con definición de método.
- `comprobaciones-asistente.json`: seis comprobaciones locales y sus resultados, usando datos ficticios.
- `casos-evaluacion-asistente.json`: casos propuestos y criterios de evaluación; no son pruebas ya aprobadas del proveedor.

No se implementaron cambios funcionales ni se desplegó el asistente durante esta revisión. Se instalaron las dependencias de desarrollo en un entorno aislado para poder ejecutar sus pruebas.
