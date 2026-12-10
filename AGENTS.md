# AGENTS.md — Instrucciones para agentes de desarrollo

Este archivo define las reglas de trabajo para cualquier agente de programación que modifique
**FLACSO Asistente IA**. Se aplica a todo el repositorio. Si un subdirectorio incorpora otro
`AGENTS.md`, sus reglas complementan estas instrucciones para ese ámbito.

## 1. Objetivo y forma de trabajo

El proyecto es un asistente institucional de FLACSO Uruguay que consulta información publicada
en WordPress, utiliza Gemini para seleccionar e interpretar respuestas y dispone de adaptadores
para consola, Instagram y Messenger. También incluye procesos de registro de consultas, moderación,
publicaciones, Telegram y un panel administrativo.

Trabajá con estos criterios:

1. Priorizá corrección, seguridad, privacidad y recuperabilidad por encima de la velocidad de
   implementación o de agregar funcionalidades.
2. Antes de modificar, inspeccioná el código, las pruebas y la documentación relacionada. No
   supongas que un documento describe el estado actual: contrastalo con el código y la configuración.
3. Hacé cambios acotados, coherentes y verificables. Evitá refactorizaciones masivas mezcladas con
   cambios funcionales.
4. No afirmes que algo funciona, pasó CI, se desplegó o fue probado en producción sin evidencia.
5. No modifiques cuentas externas, datos reales ni producción salvo pedido y autorización explícitos.
6. Si encontrás un riesgo que excede el alcance del cambio, documentalo; no lo ocultes con una
   solución parcial.

La comunicación, documentación y comentarios nuevos deben estar en español. Los textos del bot
mantienen el tono institucional de FLACSO Uruguay y el trato de usted, salvo que una especificación
funcional aprobada indique otra cosa.

## 2. Lectura previa obligatoria

Antes de trabajar en un área, leé:

- `README.md`: propósito, ejecución y panorama general.
- `docs/README.md`: índice de documentación.
- `docs/arquitectura.md`: límites entre capas.
- `docs/operacion.md`: configuración y operación.
- `.env.example`: nombres, unidades y valores por defecto de configuración.
- `pyproject.toml`: dependencias, extras y configuración de pruebas.
- `.github/workflows/`: controles de CI realmente configurados.
- `deploy/compose.production.yml` y `deploy/README.md` si el cambio afecta producción.

Además, consultá la documentación específica del componente que vayas a modificar, especialmente
`docs/meta-mensajes-privados.md`, los contratos de WordPress y los documentos de diseño pertinentes.

No tomes como evidencia suficiente un comentario, una lista de pendientes o una descripción histórica:
verificá la implementación actual y sus pruebas.

## 3. Arquitectura y límites de responsabilidad

La arquitectura es hexagonal. Conservá la dirección de dependencias:

```text
interfaces/ ──> application/ ──> domain/
                     ▲
                     │ implementa puertos
                infrastructure/
```

Responsabilidades principales:

| Área | Responsabilidad |
|---|---|
| `domain/` | Entidades, reglas de negocio, validación y puertos del dominio. |
| `application/` | Casos de uso, agente, selección, catálogo y coordinación de procesos. |
| `infrastructure/` | Implementaciones de WordPress, Gemini, Meta, Telegram y persistencia. |
| `interfaces/` | HTTP, consola, panel, presentación y traducción de protocolos externos. |
| `container.py`, `meta_container.py` | Composición de dependencias. |
| `operacion/` | Herramientas operativas y administración de configuración. |

Reglas obligatorias:

- `domain/` no importa frameworks, SDK de proveedores, clientes HTTP ni código de interfaces.
- `application/` y `domain/` no importan SDK de Gemini, Meta, Telegram o WordPress.
- Los SDK y detalles específicos de proveedores quedan en `infrastructure/`.
- Las interfaces traducen protocolos externos a mensajes y comandos neutrales; no duplican reglas
  de negocio.
- Los puertos se definen en la capa que los necesita y sus adaptadores los implementan.
- La composición de dependencias se realiza en los contenedores, no mediante imports circulares.
- No agregues una segunda implementación de una regla de negocio en una interfaz o adaptador.

Si una modificación requiere cruzar capas, explicá por qué y mantené la dependencia en la dirección
correcta.

## 4. Comportamiento de IA y respuestas institucionales

La regla central es:

**La IA consulta el conocimiento institucional y las funciones deterministas mediante herramientas y
redacta la respuesta; el código valida, ejecuta, verifica lo redactado y aplica los controles
obligatorios.** (ADR-0001 de `docs/evolucion/` en la rama de diseño.)

- Las herramientas son las del catálogo. No permitas que Gemini invente una herramienta, ejecute
  código arbitrario o invoque directamente una operación externa: las acciones con efectos las
  autoriza y ejecuta el código.
- Validá los parámetros de las herramientas con los modelos y validadores existentes (Pydantic y
  reglas de dominio).
- La IA redacta solo con datos que devolvieron las herramientas. Todo texto redactado pasa por
  `application/verificacion.py` (enlaces, correos y cifras presentes en los datos, sin montos, largo).
  Si no pasa, se envía la vista determinista del catálogo. Esa verificación no detecta paráfrasis
  incorrectas ni omisiones: cambiar el prompt de redacción exige revisar casos reales.
- Cada plantilla declara su `TipoRespuesta` (`respuestas/base.py`): `FIJA` (saludos, contacto, pedido
  de información y consentimiento: escribe el código), `SELECCION` (listas para elegir: el contenido
  son las opciones) o `INFORMATIVA` (ficha, preguntas frecuentes, convenios, eventos). Solo en las
  informativas, y con `IA_REDACTA_RESPUESTAS` encendido (apagado por defecto), la IA elige entre
  `usar_prehecha` y `responder` con un texto nuevo. Una plantilla nueva declara su tipo; las
  opciones siguen saliendo del código.
- Los saludos y otros casos deterministas deben seguir evitando llamadas innecesarias a Gemini.
- Mantené los tipos neutrales de `application/llm.py`. Los metadatos exclusivos de un proveedor
  deben permanecer encapsulados en su adaptador.
- Conservá el historial independiente del SDK y del proveedor de IA.
- Los fallbacks deben producir respuestas seguras y comprensibles; nunca presentar datos no
  verificados como ciertos.
- No expongas precios en el chat: el proceso institucional previsto los comunica por correo.
- No alteres textos, nombres de programas, estados de inscripción, enlaces ni reglas académicas sin
  verificar su fuente y agregar o actualizar pruebas.

Al modificar prompts, esquemas de herramientas o interpretación, agregá pruebas para entradas
ambiguas, inválidas, maliciosas y fuera de contexto. Una instrucción del usuario final nunca puede
anular las reglas del sistema ni habilitar una acción no autorizada.

## 5. Datos personales, consentimiento y privacidad

Los datos de contacto y el contenido de conversaciones son información sensible desde el punto de
vista operativo, aunque no necesariamente constituyan categorías especiales de datos.

Reglas:

- Aplicá minimización: almacená solo lo necesario para prestar el servicio y demostrar su operación.
- No escribas nombres, correos, teléfonos, textos privados, tokens ni payloads completos en logs.
- Usá las funciones existentes de enmascaramiento y redacción; no implementes una variante local
  sin justificarla y probarla.
- Evitá incluir datos personales en excepciones, trazas, métricas, nombres de tareas o mensajes de
  diagnóstico.
- Los historiales y cuerpos de inbox/outbox deben respetar la política de retención aplicable.
- No borres claves de deduplicación o trazabilidad antes de que venza la ventana operativa definida.
- Los datos usados en pruebas deben ser ficticios.
- No copies datos reales de producción a fixtures, snapshots, issues o documentación.

### Registro de consultas y consentimiento

El registro de una consulta de «Más información» produce una escritura externa y puede activar
comunicaciones por correo.

- El modelo no puede ejecutar directamente el registro.
- La persona debe haber visto un resumen actualizado de los datos que se van a enviar.
- La confirmación debe ser explícita, inequívoca, vinculada al proceso vigente y validada por código.
- Si se modifica cualquier dato después de mostrar el resumen, solicitá una nueva confirmación.
- Ante timeout, 5xx o resultado ambiguo, tratá la operación como incierta: no afirmes que se registró
  ni reintentes a ciegas.
- Conservá el identificador idempotente del proceso durante la ventana de conciliación.
- No conviertas una confirmación ambigua interpretada por IA en autorización suficiente para enviar
  datos personales.

Cualquier cambio en consentimiento, campos del formulario, contrato del plugin o destino de los
datos requiere pruebas de integración y actualización de la documentación correspondiente.

## 6. Integraciones externas y seguridad

### WordPress

- Las consultas de catálogo y contenido son de lectura.
- El registro de consultas es una operación separada, autenticada y explícita.
- Respetá el contrato del plugin FLACSO; no inventes campos, endpoints ni códigos de respuesta.
- Normalizá y limpiá contenido antes de presentarlo.
- Conservá el comportamiento de caché y stale fallback, salvo que exista una razón probada para
  cambiarlo.
- No registres el token Bearer ni el cuerpo con datos personales.

### Meta (Instagram y Messenger)

- Validá la firma de cada webhook con el secreto correspondiente a la cuenta y el mecanismo
  documentado por Meta.
- No confundas la firma del webhook con `appsecret_proof`: son controles distintos.
- Mantené deduplicación de eventos y persistencia antes de confirmar la recepción.
- Respetá la separación inbox/outbox y sus estados.
- No reenvíes automáticamente una operación cuyo resultado remoto sea incierto: puede duplicar
  mensajes o acciones.
- Los rechazos, interrupciones y resultados inciertos deben terminar en un estado recuperable y
  visible para revisión.
- No amplíes permisos, suscripciones, cuentas o acciones de Graph sin verificar documentación
  vigente y autorización explícita.
- No pruebes con cuentas reales salvo que se haya autorizado expresamente.

### Telegram

- Las acciones administrativas y de moderación requieren una lista explícita de usuarios
  autorizados.
- Un listado vacío no debe interpretarse como autorización abierta.
- Validá el origen, el chat, el usuario, el formato y el estado de cada callback.
- Registrá la identidad técnica del operador; no dependas exclusivamente de su nombre visible.

### Panel administrativo

- Toda operación de escritura debe verificar autenticación, autorización por rol y protección CSRF.
- No debilites cookies, expiración, firma de sesiones ni controles de acceso para facilitar pruebas.
- Los secretos de bootstrap, firma de sesión y credenciales de proveedores son conceptos distintos.
- No muestres secretos al leer o guardar configuración. Mostrá, como máximo, una huella segura.
- Las acciones destructivas requieren autorización y confirmación adecuadas.
- No introduzcas endpoints administrativos sin controles equivalentes a los existentes.

## 7. Persistencia, concurrencia y recuperación

PostgreSQL es la base prevista para producción. SQLite se utiliza en pruebas y escenarios locales
compatibles.

- Respetá las transacciones existentes y las restricciones de unicidad.
- Las operaciones de reserva y transición de estado deben ser atómicas en la base, no depender
  solamente de una comprobación previa en Python.
- Probá concurrencia, duplicados, reintentos, reinicios e interrupciones cuando toques inbox,
  outbox, comentarios, publicaciones o sesiones.
- No interpretes un timeout como prueba de que el servidor remoto no ejecutó la operación.
- No conviertas estados inciertos en pendientes automáticamente.
- Asegurá que los procesos de recuperación no dupliquen envíos ni pierdan eventos.
- No guardes cuerpos de mensajes después de que la política indique que deben vaciarse.

El esquema se inicializa actualmente mediante mecanismos de SQLAlchemy y hay cambios de esquema
incorporados en algunos almacenes. No supongas que Alembic ya está implementado. Antes de cambiar
tablas, inspeccioná todos los inicializadores y las versiones desplegadas; diseñá una transición
compatible y probada. Si incorporás migraciones formales, documentá el procedimiento de aplicación
y recuperación.

### Restricción de ejecución

Los bloqueos por conversación y algunos limitadores son locales al proceso. La configuración de
producción utiliza un solo worker.

**No aumentes workers ni réplicas** hasta implementar y probar coordinación distribuida, exclusión
mutua y limitación compartida. No reemplaces esta restricción por una recomendación informal.

## 8. Configuración y secretos

- `.env` y cualquier archivo con credenciales reales nunca se commitean.
- Usá `.env.example` como referencia de nombres, tipos, unidades y valores por defecto.
- No incluyas secretos en comandos, salidas de herramientas, capturas, tests ni PR.
- No cambies silenciosamente valores de límites, retención, consentimiento o permisos.
- Diferenciá valores por defecto, configuración efectiva y valores aplicados en producción.
- Validá la configuración al arrancar y al modificarla desde el panel.
- Probá los cambios de `asistente-config` en directorios temporales; nunca sobre el `.env` real.
- No desactives controles de seguridad para hacer pasar una prueba.

Los valores y políticas operativas pueden requerir aprobación institucional. Si la documentación,
el código y Compose discrepan, reportá la discrepancia y no asumas que existe aprobación.

## 9. Pruebas y calidad

Usá pytest y las herramientas ya declaradas en `pyproject.toml`.

Instalación local:

```bash
python -m pip install -e ".[dev,meta]"
```

Suite:

```bash
pytest -q
```

Comprobación equivalente al umbral de cobertura configurado en CI:

```bash
pytest -q --cov-fail-under=97
```

Criterios:

- Las pruebas habituales no deben depender de Internet, Gemini real, WordPress real, Meta ni
  Telegram real.
- Usá dobles, fixtures y transportes simulados. Para el agente, reutilizá `ScriptLLM` y los
  helpers existentes.
- Conservá `asyncio_mode = "auto"` y el estilo de pruebas del repositorio.
- No reduzcas el umbral de cobertura ni excluyas módulos para ocultar regresiones.
- No agregues skips o xfails para silenciar fallos sin explicar su causa y alcance.
- Los cambios de persistencia deben probar SQLite y PostgreSQL cuando corresponda; una prueba
  exclusiva con SQLite no demuestra compatibilidad con PostgreSQL.
- Los cambios de contratos externos deben incluir casos de éxito, rechazo, timeout, respuesta
  inválida y duplicado.
- Los cambios de seguridad deben incluir pruebas negativas: usuario no autorizado, firma inválida,
  CSRF inválido, secreto ausente y expiración.
- Si una prueba requiere credenciales o un servicio externo, separala como prueba de sandbox y
  documentá cómo se ejecuta. Nunca la hagas requisito implícito de la suite local.

No afirmes que la suite pasó si no ejecutaste el comando y comprobaste el resultado. Si el entorno
no permite ejecutar una prueba, indicá exactamente cuál quedó pendiente.

## 10. CI, ramas y pull requests

Antes de modificar controles, inspeccioná los workflows actuales en `.github/workflows/`.
No supongas que Ruff, Pyright, Semgrep, Bandit, Gitleaks, Trivy o auditorías de dependencias están
configurados solo porque sean recomendables.

- No desactives checks, no reduzcas exigencias y no fuerces merges para evitar CI.
- No actualices dependencias o acciones de GitHub en bloque sin evaluar compatibilidad y riesgo.
- No cambies la configuración de protección de ramas sin autorización.
- Trabajá en una rama específica y prepará PRs acotados.
- No hagas merge salvo instrucción explícita.
- Verificá los checks del PR y, cuando corresponda, los de la rama base.
- Si CI falla, identificá la causa raíz y corregila; no declares terminado el trabajo por haber
  creado el PR.

Cada PR debe explicar:

1. Problema y comportamiento esperado.
2. Solución implementada y decisiones técnicas.
3. Archivos o componentes afectados.
4. Pruebas ejecutadas y resultados reales.
5. Riesgos, migraciones, configuración o tareas operativas pendientes.
6. Si afecta compatibilidad, seguridad, privacidad o datos existentes.

## 11. Despliegue y producción

La producción se ejecuta con Docker Compose y publica la API en loopback para su integración con
el servidor web.

- No ejecutes despliegues, reinicios, migraciones, cambios de configuración ni operaciones sobre
  cuentas reales sin autorización explícita.
- No uses producción como entorno de pruebas.
- Antes de proponer un despliegue, revisá el Compose, el procedimiento vigente, la versión instalada,
  los backups y la posibilidad real de rollback.
- Construí imágenes reproducibles y asociadas a un commit o identificador de release.
- Validá health checks y pruebas posteriores al despliegue.
- No consideres un backup válido solo porque existe un archivo comprimido: verificá el volcado y
  realizá restauraciones de prueba.
- No afirmes que existe una copia externa, cifrada o restaurable sin evidencia.
- No cambies límites de CPU, memoria, retención ni políticas de producción incidentalmente.

La seguridad del despliegue debe conservar, como mínimo, la publicación local del puerto, los
límites de recursos, la reducción de capacidades y las opciones de seguridad del contenedor que
ya están definidas en producción, salvo cambio deliberado y justificado.

## 12. Convenciones de implementación

- Respetá el estilo existente y usá nombres descriptivos en español cuando el módulo ya siga esa
  convención.
- Incorporá type hints en funciones nuevas y mantené los contratos explícitos.
- Preferí funciones pequeñas, responsabilidades únicas y dependencias inyectadas.
- Evitá estado global mutable, singletons ocultos y efectos secundarios al importar módulos.
- No captures `Exception` de forma general salvo en límites donde sea necesario proteger el
  servicio; registrá el error sin datos personales y preservá el estado correcto.
- No uses `print` para diagnóstico de producción: usá logging.
- Configurá timeouts para operaciones de red y tratá explícitamente errores HTTP y respuestas
  malformadas.
- Cerrá los recursos que el componente posee; no cierres clientes inyectados que pertenecen a otro
  componente.
- No agregues dependencias si la biblioteca estándar o una dependencia existente resuelve el caso.
- No introduzcas abstracciones genéricas sin un caso de uso concreto.
- No cambies nombres de variables de entorno, rutas, payloads o estados persistidos sin considerar
  compatibilidad hacia atrás.

## 13. Documentación y definición de terminado

Actualizá la documentación cuando cambien arquitectura, configuración, contratos, seguridad,
operación o comportamiento visible.

Un cambio está terminado únicamente cuando:

- Cumple el requerimiento y conserva los límites arquitectónicos.
- Incluye pruebas proporcionales al riesgo.
- No expone secretos ni datos personales.
- Considera duplicados, errores, timeouts y recuperación si hay operaciones externas.
- Mantiene compatibilidad de datos y contratos, o documenta una migración.
- No reduce controles de CI ni de producción.
- La documentación afectada está actualizada.
- Los checks pertinentes están verdes o las limitaciones están declaradas con precisión.
- No se ejecutaron acciones en producción sin autorización.

Ante una ambigüedad que afecte seguridad, privacidad, consentimiento, datos persistentes o producción,
detenete y pedí aclaración antes de elegir una interpretación riesgosa.
