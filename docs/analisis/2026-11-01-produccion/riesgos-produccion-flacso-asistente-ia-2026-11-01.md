# Riesgos de producción de flacso-asistente-ia

**Revisión:** 01/11/2026, America/Montevideo. **Objetivo:** identificar qué puede fallar ante conversaciones como las del historial de Instagram, evaluando el código evolucionado y sus integraciones.

## Dictamen

Hay mejoras sustanciales: catálogo cerrado de respuestas, textos redactados por código, confirmación antes de registrar, redacción del historial dentro del proceso de información, bloqueo por conversación en una instancia y respaldo del proveedor. Las **151 pruebas existentes pasan**.

Persisten fallos que pueden producir consultas al destinatario incorrecto, impedir una solicitud nueva, perder contexto de selección y responder una FAQ que no corresponde. Las prioridades previas a atender personas reales son: corrección/confirmación de datos, identidad del pedido y recuperación de errores inciertos, recepción de datos espontáneos y contexto de las opciones. Además, la versión revisada todavía tiene consola como único transporte: el envío/recepción real de Meta y CU-13 de comentarios públicos siguen pendientes.

Se tomó como regla vigente del producto que **los precios se envían por correo** y que el formulario requiere nombre, apellido, correo, país y nivel académico, con profesión opcional. Este diagnóstico evalúa fallos dentro de ese diseño; no propone cambiar esa regla sin una decisión de producto.

## Qué versión y qué evidencia se revisaron

Se evaluó el working tree completo, incluidos cambios sin commit y archivos nuevos. El commit base es `cded490`, pero sus archivos por sí solos no representan lo revisado. `snapshot-auditoria-2026-11-01.json` contiene el SHA-256 de los fuentes. No cambiaron durante las comprobaciones.

Repositorio: `C:\Users\Iván\repositorios\FLACSO Uruguay\flacso-asistente-ia`.

Se usaron:

- Los 35.003 mensajes entrantes del ZIP, recorriendo otra vez sus JSON para identificar señales relevantes.
- Los mensajes seleccionados en la revisión anterior y sus necesidades, sin enviar conversaciones a proveedores.
- 16 comprobaciones de código/flujo con datos ficticios, selección de IA controlada y transportes simulados. Algunas demuestran una limitación o una condición de fallo; no son 16 errores independientes ni pruebas de que Gemini tome esas decisiones con cierta frecuencia.
- GET públicos, sin autenticación, al catálogo y a una muestra de dos ofertas y dos seminarios; se confirmó el tipo lista de los contactos. No se registró ninguna consulta externa.
- GET público a las 14 FAQ y evaluación local del buscador sobre consultas sintéticas. El texto de las consultas no se envió al sitio como búsqueda ni a Gemini.
- Contrato local del plugin institucional para comprobar la deduplicación y la persistencia de consultas.

### Señales del historial utilizadas

| Señal nueva, por expresiones regulares | Mensajes | Conversaciones con señal | Relación con el riesgo |
|---|---:|---:|---|
| Contenido con correo | 9.138 | 7.157 | Datos espontáneos, correcciones, conservación del dato |
| Costos/precios/aranceles | 9.749 | 6.372 | El flujo de más información concentra gran parte de la demanda |
| Costos junto a horarios/modalidad/fechas u otras palabras seleccionadas | 133 | 118 | Consultas con varios objetivos |
| Expresiones compatibles con no haber recibido respuesta/información | 250 | 238 | Seguimiento, nuevas solicitudes y reintentos |
| Contenido formado solo por un número de 1 a 10 | 162 | 113 | Selección escrita en vez de pulsar un botón |
| Mención de cambio/corrección del correo | 4 | 4 | Correcciones explícitas del destinatario |

Son señales aproximadas, superpuestas, con expresiones definidas en el script de auditoría. No se excluyeron todos los avisos de sistema ni se etiquetó manualmente cada resultado. No son tasas de fallo, conversión o entrega. Las diferencias respecto de cifras anteriores se deben a reglas de clasificación diferentes, no a evolución del tráfico. Los números aislados son candidatos de selección; no se comprobó que todos respondieran una lista.

## Hallazgos que priorizaría

| ID | Prioridad propuesta | Qué puede pasar | Evidencia |
|---|---|---|---|
| F01 | P1 | Enviar al correo anterior tras una corrección o confirmar datos sin nueva revisión | R09–R12, flujo real con IA controlada |
| F02 | P1 | Una solicitud legítima futura queda bloqueada como duplicada | R13 y retorno temprano del plugin local |
| F03 | P1 | Informar que no se registró/envió nada cuando un timeout deja el resultado incierto | R14 y contrato de persistencia |
| F04 | P2, alto alcance | Perder los datos que ya vinieron en el primer mensaje | R01, aun con programa seleccionado correctamente |
| F05 | P2 | No poder interpretar de forma fiable «la segunda», «2» o «la otra» | R02: dos listas diferentes producen idéntica entrada al selector |
| F06 | P1 para política de datos | Guardar correo espontáneo en historial o PII completa en logs de modo prueba | R03 y R16 |
| F07 | P2 | Mostrar una FAQ real pero ajena a la consulta; o recapturar datos ante seguimiento | FAQ pública y R04/R08 |
| F08 | P1 ante fuente caída | Informar inscripción/datos como vigentes desde una copia demasiado antigua | R15 |
| F09 | P2 | Mostrar un contacto mal formado; interpretar mal metadatos booleanos | Contrato público + R07; booleano problemático no observado en muestra real |
| F10 | P1 si hay varias instancias | Volver a perder mensajes al escalar pese al bloqueo local | R05 |
| F11 | P2 antes del transporte real | Generar mensajes que exceden el tope configurado tras agregar opciones/enlaces | R06 |

P1 significa atender antes de habilitar el escenario afectado; P2 requiere corregir o delimitar con pruebas. La prioridad es un juicio técnico según impacto y exposición, no una frecuencia observada de incidentes.

## F01 — Corrección y confirmación pueden enviar datos no revisados

**Recorrido reproducido:** el resumen muestra `lucia@example.org`. La persona escribe «Sí, pero mi correo es nuevo-invalido». Se controla una interpretación posible: `accion=confirmar`, `correo=nuevo-invalido`. El validador rechaza el nuevo correo, conserva el anterior y el flujo registra a `lucia@example.org` de todos modos. R09 prueba que hubo un registro al correo viejo.

También se reprodujeron:

- Una corrección inválida sin confirmar vuelve a mostrar el dato anterior sin avisar que la corrección fue rechazada (R10).
- Confirmar aportando un correo nuevo válido registra directamente ese nuevo dato sin mostrar un resumen actualizado (R11).
- «No, no está bien» produce «¿Qué dato desea corregir?», pero el estado sigue confirmando. Un «sí» posterior registra sin haber corregido nada (R12).

**Causa:** `application/proceso_informacion.py:132` recibe `rechazados`, pero `:145` permite enviar si no faltan datos, sin bloquear por rechazos o cambios. `_pedir_datos`, desde `:201`, prioriza el resumen completo antes del aviso de rechazo. No existe una fase de corrección que invalide la confirmación anterior.

**Relación con Instagram:** correos espontáneos y correcciones explícitas están presentes. Un «sí, pero...» es un escenario derivado para probar; no se afirma que sea una cita recuperada o que Gemini lo interprete siempre como confirmar.

**Qué pedir como condición de salida:** toda corrección rechazada bloquea el envío; toda modificación de datos exige mostrar el nuevo resumen y una confirmación posterior inequívoca; un rechazo del resumen invalida la confirmación previa. Verificar con correo válido/ inválido y cambios de programa.

## F02 — La identidad del pedido es permanente, no por solicitud

`application/use_cases/consultas.py:34` calcula el ID con canal, usuario, categoría, programa y correo. No incluye identidad de un pedido, fecha ni convocatoria. La consulta de hoy y una solicitud del año siguiente, con los mismos datos, tienen el mismo ID.

En el plugin local, `modules/consultas/services/class-flacso-offer-inquiry-service.php:68` encuentra la consulta previa y retorna `duplicate=true` antes de actualizar datos o crear una nueva entrega. El servicio de seminarios hace lo mismo. No se ejecutó una escritura real contra producción.

**Impacto:** «No me llegó», volver a pedir información o preguntar por otra cohorte del mismo programa puede acabar en «Ya teníamos registrada su consulta», sin generar un pedido nuevo ni actualizar apellido/país/profesión.

**Condición de salida:** cada pedido legítimo confirmado tiene su propia identidad persistida, estable solo para sus reintentos. Separar «reintentar un envío incierto» de «crear una solicitud nueva». No basta con agregar una fecha calculada en cada intento, porque rompería la recuperación.

## F03 — Un timeout se interpreta como ausencia de efectos remotos

`infrastructure/wordpress/consultas.py:42` traduce errores HTTP, incluido `ReadTimeout`, a `no_disponible`. El flujo responde en `application/proceso_informacion.py:278` que no se registró y «no se envió ningún correo».

R14 reproduce ese texto con un timeout simulado. Un timeout después de mandar el POST no demuestra que WordPress no haya guardado. El servicio local persiste la consulta y su entrega pendiente antes de devolver la respuesta.

**Impacto:** la persona puede cancelar creyendo que no pasó nada o corregir el correo y generar un segundo ID, mientras el pedido anterior ya está en cola. No se provocó este incidente en el sitio real; el resultado remoto del escenario es deliberadamente desconocido.

**Condición de salida:** estado incierto y mensaje «No pudimos confirmar el registro», identidad/payload conservados y una estrategia de conciliación. No asegurar cancelación ni ausencia de envío hasta saber el resultado.

## F04 — El primer mensaje pierde datos que ya estaban presentes

R01 usa un programa resuelto correctamente y un primer mensaje con nombre, apellido, correo, país, profesión y nivel. El proceso vuelve a pedirlos todos y conserva `correo=''`.

**Causa:** `PlantillaPedirInformacion` solo recibe programa/tipo; `ProcesoInformacionFlow.iniciar`, en `application/proceso_informacion.py:109`, parte de datos previos o vacíos y no recibe el texto del primer mensaje para interpretarlo. La extracción recién se hace en el turno siguiente.

**Impacto:** repetición innecesaria y riesgo de abandono en el flujo de mayor demanda. No se puede calcular ese abandono con el ZIP. El análisis previo del mismo archivo detectaba correos desde el primer mensaje en 293 conversaciones; la nueva señal general confirma que compartir correos es habitual.

**Condición de salida:** conservar los datos voluntarios del mensaje que abrió el proceso, validarlos y pedir solo lo faltante, manteniendo la política de privacidad y la confirmación final.

## F05 — Las opciones mostradas no llegan al contexto del selector

`application/agent.py:107` guarda texto de la respuesta; las opciones quedan fuera del historial y del estado. `application/selector.py:17` solo recibe los últimos seis mensajes de texto y un foco que no incluye opciones.

R02 compara dos conversaciones: una muestra Género/Infancias y la otra Género/Salud Mental. Al recibir «La segunda», ambas entregan exactamente el mismo historial y prompt al selector, aunque la segunda opción es distinta. La información necesaria ya no está disponible para el modelo.

La consola traduce números usando una variable local (`interfaces/cli.py:90`). Eso cubre el número inmediatamente siguiente en esa consola, pero no una respuesta escrita en lenguaje natural ni una lista recuperada tras reiniciar. Un botón que devuelve su valor completo puede funcionar; no cubre a quien escribe.

**Condición de salida:** persistir el mapa de opciones mostrado por sesión y hacer accesible la referencia a la segunda/anterior. Resolver números de forma determinista, incluyendo reinicios y cambios del catálogo.

## F06 — La redacción de datos personales depende de la ruta elegida

Dentro del proceso de información hay una mejora efectiva: se redactan turnos en el historial. Fuera de él, `application/agent.py:107` guarda el texto tal cual si `salida.redactar` es falso. R03 demuestra un correo ficticio guardado en una consulta de exploración; ese texto también estuvo en la entrada al selector. No se llamó a Gemini.

Además, `SimuladorRegistroConsultas.registrar`, `infrastructure/wordpress/consultas.py:73`, escribe nombre, apellido, correo, país, profesión y nivel en un log INFO. La consola habilita ese logger. R16 captura nombre y correo ficticios en el log.

**Exposición histórica:** los correos aparecen en miles de conversaciones y no siempre donde el bot los pide. No es suficiente confiar en que el usuario seguirá las etapas del formulario.

**Condición de salida:** política uniforme para datos espontáneos y logs; distinguir los datos temporales necesarios del pedido de un historial conversacional reutilizable. El simulador no debería volcar contactos completos. La purga SQL existe, pero no se programa y no hay expiración funcional de sesiones: definir su operación antes de uso sostenido.

## F07 — El texto puede ser correcto pero responder otra cosa

El buscador FAQ usa coincidencias de palabras con cualquier puntaje mayor que cero (`application/use_cases/institucional.py:15`). La plantilla elige la primera y muestra la respuesta íntegra sin validar si resuelve la pregunta (`application/respuestas/institucional.py:69`).

Con las **14 FAQ públicas actuales**, la recuperación local produjo:

| Consulta sintética | Primera FAQ recuperada |
|---|---|
| «No me llegó la información» | «¿Cuál es la diferencia entre los posgrados?» |
| «¿Tienen WhatsApp?» | «¿Los títulos y su envío tienen costo?» |
| «¿Puedo inscribirme sin título?» | «¿Los títulos y su envío tienen costo?» |

La recuperación es reproducible. La aparición al usuario depende de que el selector enrute esa consulta a FAQ. Las preguntas sobre un programa pueden ir por otra plantilla; no se afirma que Gemini elija FAQ en todos esos ejemplos.

El catálogo tampoco tiene una respuesta específica para seguimiento de envío. R04 muestra que una selección de `pedir_informacion` para «no me llegó» vuelve a pedir datos. Elegir `contacto` solo ofrece un correo; no revisa la entrega. Los ejemplos H08/H09 del registro histórico respaldan esta necesidad.

**Condición de salida:** relevancia mínima verificable para FAQ y salida explícita cuando no hay respuesta; recorrido específico para falta de recepción que no se convierta automáticamente en captación nueva ni prometa revisar o reenviar algo que no ejecuta.

## F08 — La caché puede mantener una verdad antigua sin avisar

`infrastructure/wordpress/api.py:41` reutiliza la última copia ante una caída sin edad máxima. El TTL de cinco minutos controla cuándo se consulta otra vez; no limita cuánto tiempo se sigue sirviendo una copia fallida de actualizar.

R15 simula una copia de un año y una fuente caída: sigue devolviendo inscripción abierta, sin metadatos de antigüedad. No se encontró una caché real de un año; es una prueba del comportamiento permitido. El foco también conserva `inscripcion_abierta` del momento de consultar y puede reutilizarse después para ofrecer la carta sin refrescar esa bandera.

**Condición de salida:** política de vigencia por dato, especialmente inscripción/fechas; si no se puede verificar, no presentar certeza actual. Actualizar la información sensible cuando se utiliza para una acción posterior.

## F09 — Los adaptadores todavía no normalizan todo el contrato real

La lectura pública confirmó `correo_oferta`/`correo_seminario` como listas en dos ofertas y dos seminarios. El adaptador actual aplica `str(...)` en `infrastructure/wordpress/programas.py:119` y `:142`. R07 demuestra el resultado `['programa@example.org']`. Esta forma termina en las respuestas de contacto y de datos no publicados.

El mismo adaptador usa `bool(...)` para reconocimiento/acreditación. Con `"0"`, R07 termina afirmando «Es una propuesta reconocida por el MEC». **La muestra pública no contenía ese valor problemático:** sus campos estaban como cadenas vacías. Por eso ese segundo fallo se clasifica como riesgo de contrato probado con fixture, no como falsa afirmación observada en el sitio actual.

**Condición de salida:** convertir listas a contactos estructurados/válidos y booleanos con semántica explícita, conservando desconocido/no informado. Probar datos reales grabados del contrato además de fixtures.

## F10 — El bloqueo nuevo protege una instancia, no todos los workers

El bloqueo por sesión implementado corrige la colisión dentro de un mismo `Agent`. Las pruebas actuales verifican ese caso y pasan. `KeyedLock` vive en memoria del agente; el almacén SQL sigue haciendo un upsert de toda la sesión, sin versión ni transacción que cubra todo el turno.

R05 ejecuta dos instancias de `Agent` con un almacén compartido y una barrera de concurrencia. Solo queda uno de los dos mensajes. La prueba usa el almacén de memoria para aislar la secuencia de lectura/escritura; el riesgo del almacén SQL se desprende de su implementación y debe validarse con PostgreSQL y la topología elegida.

**Condición de salida:** delimitar producción a una única instancia con orden de mensajes asegurado, o establecer exclusión/control de versión compartido entre workers. El historial contiene fragmentación suficiente para que este recorrido deba probarse.

## F11 — La presentación puede superar su propio límite

`PresentadorConWidgets` divide el texto antes de construir el último mensaje. En `application/presentacion.py:145` agrega enlaces después; en `:148` también agrega opciones en la degradación a texto sin volver a dividir.

R06 genera un mensaje de **1.018 caracteres** para un presentador cuyo tope declarado es 1.000. No se intentó enviarlo a Instagram: demuestra una violación del límite interno. Los límites reales y las formas de plantillas deben verificarse al implementar el transporte.

**Condición de salida:** comprobar el tamaño del resultado final de todas las ramas, después de agregar opciones/enlaces, y recuperar entregas parciales sin reenviar todo el turno.

## Riesgos de producto/operación que necesitan una prueba distinta

1. **Varias preguntas en un mensaje.** La nueva arquitectura elige una sola plantilla y un solo aspecto. Hay 133 mensajes candidatos que combinan costos con horarios/modalidad/fechas. Debe evaluarse si quedan preguntas sin responder o sin una promesa de siguiente paso. Que haya una sola respuesta no implica por sí mismo fallo, si explícitamente encamina el conjunto de la consulta.
2. **Carga y latencia de proveedor.** Saludos funcionan sin modelo, pero el flujo de datos sí interpreta cada turno. Si un turno del proceso resulta ser otra consulta, se llama al intérprete y luego al selector: dos llamadas lógicas antes de los reintentos/respaldo. No hay deadline global de turno. Medir cola y latencia bajo carga con la configuración real; no se midió aquí ni se certificó capacidad por segundo.
3. **Configuración de producción.** Sin token se activa el simulador y sin `DATABASE_URL` se usa memoria. Son valores válidos para probar, pero producción debe detectar explícitamente esas condiciones al iniciar. No se leyó `.env`, así que no se afirma que falte la configuración local o remota.
4. **Canal Meta y comentarios.** No hay transporte de producción, validación de eventos reales, deduplicación de webhooks, cola durable, recuperación de envíos ni implementación de CU-13 en el código revisado. El catálogo y los presentadores no sustituyen esas piezas. Queda por probar cuenta/publicación/comentario → entidad → privado → respuesta pública con resultado real. No se verificaron políticas vigentes de la API ni se hicieron envíos.
5. **Persistencia y apagado.** Los fallos de `SessionStore.load/save` quedan fuera del `try` que responde con fallback. Una caída de PostgreSQL puede propagar el error al futuro transporte. La CLI tampoco cierra todos los recursos de aplicación. Probar desconexión de base y apagado con solicitudes en curso.

## Qué quedó mejor respecto del diagnóstico anterior

- El modelo ya no redacta libremente información académica: selecciona una plantilla y los textos salen del código.
- Hay un bloqueo efectivo por conversación para una instancia.
- El flujo puede recopilar campos separados, validarlos y pedir confirmación.
- La redacción del historial dentro del proceso existe y tiene pruebas.
- Se mantuvo separación de proveedor, dominio y presentación.
- Hay cobertura mayor: 151 pruebas, incluidas opciones, formato, resiliencia y registro con transportes controlados.

Estas mejoras reducen riesgos concretos; no se volvieron a presentar como ausentes. El catálogo cerrado desplaza el foco de la revisión hacia datos de entrada, estado, selección y efectos remotos.

## Orden de resolución recomendado

1. **Antes de registrar contactos reales:** F01, F02, F03 y tratamiento de datos de F06. Probar corrección, rechazo, reintento incierto, solicitud nueva y pérdida de respuesta tras persistir.
2. **Antes de un piloto de Instagram:** F04, F05, F07, F09 y tamaño final de F11, junto con transporte autenticado y recuperación de envíos.
3. **Antes de escalar o tolerar caídas prolongadas:** F08 y F10, retención, health/readiness, deadline global y pruebas con PostgreSQL.
4. **Prueba conversacional real controlada:** datos ficticios, Gemini real y cuenta de prueba. Medir clasificación y abandono por separado de fallos de código. No cargar el ZIP entero ni enviar conversaciones privadas a un proveedor para suplir esa evaluación.

## Límites de este dictamen

No se ejecutó el asistente con personas reales, no se llamó a Gemini, no se registró una consulta ni se mandó un correo. Los GET públicos verifican el contrato de lectura, no el estado del despliegue de escritura o Mautic. No se midió entrega de correo, carga de producción, cuotas de modelos o cumplimiento de reglas actuales de Meta.

Las reproducciones usan decisiones de IA controladas. Permiten afirmar «con esta salida válida del selector/intérprete el código hace esto», y, en varios casos, demostrar pérdida de información independiente de la decisión. No permiten estimar qué porcentaje de usuarios sufrirá cada problema.

## Evidencia adjunta

- `evidencia-riesgos-produccion-2026-11-01.json`: 16 comprobaciones, resumen de suite y lecturas públicas.
- `senales-instagram-produccion-2026-11-01.json`: recuento nuevo de señales, definición del método y hash del ZIP.
- `snapshot-auditoria-2026-11-01.json`: hashes del código evaluado y commit base.

No se modificó código funcional, configuración, secretos o datos institucionales. Los cambios locales del usuario se preservaron.
