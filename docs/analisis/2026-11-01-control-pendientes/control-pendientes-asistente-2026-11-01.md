# Control de pendientes del asistente actual

Fecha: 01/11/2026. Repositorio: `flacso-asistente-ia`.

## Alcance

Se controlaron los pendientes posteriores a la corrección de F01–F11: límite por persona, retención, búsqueda por siglas, cierre de recursos y restricción de una instancia. La adaptación a Meta se aplazó expresamente por indicación del usuario y queda fuera del trabajo de este control.

Este documento es una evaluación del código actual, no una implementación de los pendientes. No se cambiaron fuentes de aplicación, dependencias, configuración ni secretos. No se ejecutaron registros externos, envíos o llamadas a Gemini.

## Base verificada

- Commit revisado: `ce28114013fffcce069619e313fabd47994a4f22`.
- Al iniciar, el working tree estaba limpio. Los cambios de la evaluación anterior ya están versionados en esta base.
- Suite actual ejecutada: **241 tests pasan, 0 fallan**, en 8,30 segundos, con Python 3.14 y dependencias aisladas.
- La declaración del usuario sobre F01–F11 corregidos es la base funcional de esta revisión. La suite pasó, pero no se repitió una evaluación real de Gemini ni se certificó de nuevo cada hallazgo anterior.
- Se hicieron cinco comprobaciones adicionales con modelo simulado, base SQLite aislada y lecturas públicas del catálogo/ficha de WordPress.

## Resultado

| Pendiente | Estado actual | Qué se comprobó | Prioridad propuesta |
|---|---|---|---|
| Límite por persona | Sin implementación en el núcleo | 30 mensajes del mismo usuario generaron 30 llamadas al modelo simulado | Necesario antes de exponerlo a entradas no controladas |
| Retención / expiración | Primitiva manual disponible, política y ejecución pendientes | Una sesión de 180 días seguía recuperando pedido, contacto y opciones; la purga manual eliminó la sesión | Definir antes de guardar conversaciones de uso sostenido |
| Siglas / abreviaciones | La búsqueda solo utiliza nombre y tipo | MEDUTIC no encuentra la oferta 24160; el título completo sí | Mejora inmediata de identificación, independiente del canal |
| Cierre de recursos | No se coordina en la salida normal | `cli.main` no invocó cierres de componentes ficticios inyectados; los recursos reales tampoco se exponen como un ciclo de vida de aplicación | Resolver al estabilizar ejecución prolongada |
| Varios procesos | Restricción conocida: una instancia con su bloqueo local | El núcleo conserva `KeyedLock` en memoria y SQL sin exclusión que cubra todo el turno | Mantener un proceso; retomar al necesitar escalado |
| Adaptación a Meta | Aplazada por el usuario | No se implementó ni se probó transporte, webhooks o envíos | Fuera de alcance |

## 1. Límite por persona

**Evidencia P01:** se entregaron 30 mensajes consecutivos de la misma persona al agente, usando un modelo simulado. Se observaron 30 llamadas lógicas, sin rechazo ni diferimiento por frecuencia. No se gastó cuota ni se realizó una prueba de carga real.

`Agent.responder`, en `src/asistente/application/agent.py:65`, ordena por sesión mediante un bloqueo. Ese bloqueo evita solapamientos dentro de una instancia; no limita cuántos turnos se admiten ni su costo. No se encontró configuración o componente de cuota por persona en el núcleo actual.

**Relación con el historial:** los mensajes fragmentados son habituales. El análisis histórico anterior encontró 4.284 conversaciones con varias entradas durante el primer minuto, en su base filtrada de 9.708. Una ráfaga puede ser una forma normal de conversar, por lo que no conviene tratar toda repetición como spam.

**Qué definir al implementarlo:**

- Identidad a la que se aplica el límite y alcance entre canales.
- Ventana y capacidad de ráfaga basadas en el uso esperado; no se eligió un número en este control.
- Respuesta fija al alcanzar el límite y momento en que vuelve a admitir mensajes.
- Tratamiento de confirmaciones, correcciones y cancelaciones, especialmente si hay un pedido activo o un resultado incierto.
- Protección global de costo y tamaño de cola, además del límite individual.

**Criterio de aceptación:** una ráfaga controlada supera el umbral configurado sin seguir invocando al proveedor por cada mensaje rechazado; tras avanzar el reloj se recupera el servicio; otra persona no consume la misma cuota. Los fragmentos normales deben seguir permitiendo completar una consulta.

## 2. Retención y expiración

**Evidencia P02:** se guardó una sesión ficticia en SQLite en memoria, con un proceso en confirmación y una opción. Se simuló que `updated_at` era de hacía 180 días. `load` recuperó el proceso, sus datos de contacto y la opción sin aplicar expiración.

**Evidencia P03:** se ejecutó manualmente `purge_older_than` con un umbral sintético de 30 días. Borró una fila y la carga posterior devolvió una sesión sin pedido. Treinta días fue un valor de prueba, no una política acordada.

La función de borrado existe y funciona. `src/asistente/infrastructure/storage/sql.py:44` carga sesiones sin comprobar antigüedad, y `:70` define la purga. No se encontró una llamada de aplicación que la programe. El almacén de memoria tampoco caduca sesiones por tiempo.

**Implicación:** limitar el historial a una cantidad de mensajes no limita la edad de la conversación ni la conservación de los datos temporales del pedido. También pueden sobrevivir opciones antiguas y una revisión que ya no corresponda al contexto académico actual.

**Qué definir al implementarlo:**

- Tiempo de inactividad para retomar una sesión, separado del plazo de conservación.
- Plazos para historial, opciones y datos personales de un pedido pendiente.
- Tratamiento especial de solicitudes con resultado remoto incierto: borrar su identidad demasiado pronto puede impedir conciliar o reintentar sin duplicar.
- Limpieza programada y observable, con métricas sin datos personales.
- Comportamiento tras expirar: informar que debe revisar/reiniciar los datos necesarios, sin reutilizar una confirmación antigua.

**Criterio de aceptación:** con reloj controlado, una sesión expirada no continúa una confirmación antigua; la limpieza elimina solo lo que corresponde; las sesiones activas no se borran; el caso de un pedido incierto preserva lo necesario para recuperarlo.

## 3. Búsqueda por siglas y abreviaciones

**Evidencia P04:** se leyó el catálogo público, que devolvió 66 entradas, y la ficha pública de la oferta 24160:

- Nombre: **Maestría en Educación, Innovación y Tecnologías**.
- Campo `abreviacion`: **MEDUTIC**.
- Búsqueda local de `MEDUTIC`: ningún resultado.
- Búsqueda local de `MEIT`: ningún resultado.
- Búsqueda local del título completo: oferta **24160**.

`MEDUTIC` es el caso respaldado por el campo oficial. `MEIT` es una sigla derivada usada en las pruebas; no se la presenta como abreviación oficial de esa ficha. DAVIA no se utiliza para afirmar un falso negativo actual: no se verificó su propuesta en el catálogo publicado durante este control.

La búsqueda en `src/asistente/application/use_cases/programas.py:32` usa resúmenes del catálogo y compara nombre/tipo. `abreviacion` se carga al obtener la ficha en `src/asistente/infrastructure/wordpress/programas.py:120`, demasiado tarde para participar en la resolución inicial. El modelo podría reformular alguna consulta, pero eso no equivale a una resolución garantizada por el dominio.

**Qué definir al implementarlo:**

- Incorporar alias verificados al contrato que utiliza la búsqueda, conservando el ID canónico.
- Prioridad para abreviación oficial y nombre exacto; siglas derivadas solo con reglas explícitas y comprobación de ambigüedad.
- No fusionar Diploma y Diplomado ni seleccionar arbitrariamente cuando un alias corresponde a más de una propuesta.
- Consultar únicamente propuestas publicadas: una sigla histórica no prueba que la oferta siga activa.

**Criterio de aceptación:** `MEDUTIC` y su título identifican el mismo ID; variaciones de mayúsculas se normalizan; un alias ambiguo pide aclaración; una sigla de una propuesta ausente no genera un programa ficticio.

Fuentes públicas consultadas mediante GET, sin autenticación:

- `https://flacso.edu.uy/wp-json/flacso/v1/chatbot/catalogo`.
- `https://flacso.edu.uy/wp-json/flacso/v1/ofertas/24160`.

## 4. Cierre de recursos

**Evidencia P05:** se ejecutó `cli.main` sustituyendo construcción, configuración y bucle por componentes ficticios. Al terminar normalmente no llamó a `store.close()` ni al cierre del cliente de modelo inyectado. No se abrieron conexiones externas en esta comprobación.

La inspección complementaria muestra que `Aplicacion`, en `src/asistente/container.py:68`, expone agente, almacén y modo de prueba, sin un cierre coordinado. `build_catalogo` crea el cliente HTTP de WordPress como recurso interno. La CLI hace `asyncio.run(...)` en `src/asistente/interfaces/cli.py:132`, sin un bloque de cierre de esos recursos. `GeminiClient.close` y `SqlSessionStore.close` existen, pero no se invocan desde ese ciclo de vida.

Esto no demostró una fuga concreta en producción: confirma que falta el cierre explícito. Conviene tener un ciclo de vida de aplicación que cierre modelo principal y respaldo, clientes HTTP y almacén, incluso si el bucle termina por error o interrupción.

**Criterio de aceptación:** spies de cierre llamados una vez al terminar normalmente y al fallar; la aplicación espera esos cierres antes de destruir el event loop; no se registran secretos ni contactos al informar errores de cierre.

## 5. Restricción de un solo proceso

Se mantiene el alcance documentado de F10: una instancia de agente dispone de bloqueo por conversación. Para varias instancias, un bloqueo SQL debe cubrir la operación completa que necesita exclusión, no solo una lectura desconectada del guardado posterior. También debe resolver la creación concurrente de una sesión inexistente.

No se implementó bloqueo distribuido y no se ejecutó PostgreSQL en este control. Mantener un único proceso es una restricción operativa aceptada, no una corrección distribuida que ya esté disponible.

## Orden sugerido, sin adaptación a Meta

1. Búsqueda de abreviaciones oficiales: mejora concreta para los usuarios actuales y con un ejemplo público comprobable.
2. Política de expiración/retención y ejecución de limpieza: definir los plazos antes de implementarlos.
3. Ciclo de vida y cierre de recursos: independiente del canal.
4. Límite por persona y capacidad global: dejarlo listo antes de admitir entradas no controladas, respetando las consultas fragmentadas.
5. Mantener un solo proceso; implementar concurrencia compartida solo cuando cambie esa restricción.

Este orden es una propuesta del control. No se eligieron plazos de retención, cuotas ni infraestructura nueva, ni se implementaron estas funciones al producir el informe.

## Archivos de evidencia

- `evidencia-control-pendientes-2026-11-01.json`: cinco comprobaciones, resultado de suite y hashes de los fuentes.
- Este informe: explica alcance, impacto y criterios de aceptación.

El informe F01–F11 del mismo día se conserva como fotografía anterior a las correcciones. Este control no vuelve a presentarlo como el estado actual.
