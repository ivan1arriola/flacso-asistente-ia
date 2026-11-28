# Arquitectura

Hexagonal: el negocio no conoce a Gemini, a WordPress ni a ningún canal. Las dependencias
apuntan hacia adentro.

```text
interfaces/ ─▶ application/ ─▶ domain/
                    ▲
infrastructure/ ────┘   (implementa los puertos que definen domain/ y application/)
container.py / meta_container.py (composición del núcleo y del adaptador de mensajería)
```

| Carpeta (`src/asistente/`) | Qué hay |
|---|---|
| `domain/` | Entidades y reglas sin librerías externas: programas y sus tipos, búsqueda (títulos, abreviaciones oficiales, alias verificados y siglas derivadas), reglas de inscripción, estado de la conversación, datos y validación del proceso de pedir más información, puertos de datos. |
| `application/` | El agente, selector, catálogo, proceso de información, políticas, formato de texto neutral y casos de uso. Define puertos; no selecciona canales ni presentadores. |
| `infrastructure/` | `gemini/` (cliente), `wordpress/` (lectura y registro de consultas), `storage/` (sesiones en memoria o SQL). |
| `interfaces/` | Consola, entrada HTTP y consumidor Meta, presentación y atribución de cada medio. |

**Regla central:** `application/` y `domain/` no importan ningún SDK de proveedor. `google.genai`
solo aparece en `infrastructure/gemini/`. El agente habla con el modelo mediante los tipos
neutrales de `application/llm.py` (`Message`, `ToolCall`, `ToolSpec`, `LLMReply`).

## La idea: la IA elige, el código responde

El modelo **no escribe nada que vea la persona**. En cada mensaje hace una sola cosa: elegir cuál
de las respuestas del catálogo corresponde y completar sus parámetros con lo que la persona dijo.
Todo lo demás lo hace el código: buscar en el sitio, validar, armar el texto y las opciones, llevar
el estado y registrar la consulta.

```text
mensaje (conversación opaca, usuario, texto)
   │
   ▼  Agent.responder ── bloqueo por conversación (KeyedLock + tope de cola) ── carga la sesión
   │                  ── aplica expiración lógica (PoliticaRetencion) y límite (LimitadorFrecuencia)
   │
   ├─ ¿hay un proceso de pedir más información abierto? ──sí──▶ ProcesoInformacionFlow.continuar
   │                                                     (la IA interpreta; el código responde)
   ▼ no, o era otra consulta
   ¿solo un saludo, gracias o chau? ──sí──▶ respuesta «saludo»   (sin IA)
   │ no
   ▼
   Selector ── una llamada a la IA: «elegí una función y completá sus parámetros»
   │
   ▼  Catálogo.ejecutar(respuesta, parámetros)
   │       valida los parámetros ─▶ Plantilla.ejecutar ─▶ Salida (texto + opciones + eventos)
   │
   ▼  se guarda el turno y el estado ─▶ Respuesta neutral
   │
   ▼  Presentador del canal ──▶ mensajes del medio ──▶ transporte (consola, Meta)
```

Cada mensaje cuesta **una** llamada a la IA (cero si es un saludo o una cancelación determinista).
Dentro del pedido de más información, también una por mensaje, para interpretar lo que escribió la
persona.

## Piezas principales

### Catálogo de respuestas (`application/respuestas/`)
Cada respuesta es una `Plantilla`: un `name` y una `description` (que guían al modelo), unos
`Params` (Pydantic, lo único que aporta el modelo) y un `ejecutar` (lo que hace el código). Se
ofrecen al modelo como funciones. Las respuestas son **de solo lectura** y `Catalogo.ejecutar`
nunca lanza: un parámetro inválido, una respuesta inexistente, el sitio caído o un fallo
inesperado se convierten en un texto fijo. El detalle de cada respuesta está en
[Conversación](conversacion.md). Todos los textos viven en `vistas.py`.

### Selector (`application/selector.py`)
La única llamada a la IA en un turno normal. Le pasa al modelo los últimos mensajes (solo texto),
la fecha de hoy y el programa en foco, y lo obliga a llamar a una función del catálogo. Si no
elige ninguna válida, se responde «no pudimos entender su consulta» con el menú.

### Agente (`application/agent.py`)
Orquesta el turno. `responder()` devuelve una `Respuesta` (texto y opciones); `reply()` devuelve
solo el texto. Ante un error del proveedor responde `FALLBACK_REPLY`. Controla la frecuencia por
conversación y el tope global de llamadas al modelo (`LimitadorFrecuencia`), informa si un pedido
anterior venció por inactividad (`TEXTO_PEDIDO_EXPIRADO`), guarda el historial recortado
(`HISTORY_MAX_MESSAGES`) y aplica `a_texto_plano` al texto.

### Estado de la conversación (`domain/conversacion.py`)
Una etapa (`inicio`, `explorando`, `en_programa`, `derivado`), el programa en foco y, si existe, el
proceso de pedir más información en curso (`ProcesoInformacion`, con marcas de `confirmacion_expirada`
y `registro_incierto`). Lo mueven los eventos que emiten las respuestas y las reglas de expiración.

### Sesión y retención (`application/ports.py`, `application/retencion.py`, `infrastructure/storage/`)
Historial (solo texto) y estado por clave `canal:usuario`. `InMemorySessionStore` para desarrollo;
`SqlSessionStore` (PostgreSQL o SQLite) guarda un documento JSON por conversación en la tabla
`sesiones`, con `updated_at`. Solo con `RETENTION_EXPIRATION_ENABLED=true`, al cargar (`load`)
se aplica `aplicar_expiracion` con la
`PoliticaRetencion` configurada (expiración de confirmación tras inactividad, expiración de pedido
pendiente y reinicio de sesión vencida, preservando la identidad de pedidos con
`registro_incierto=True` durante su ventana de conciliación). En los **defaults del código**, la
purga física periódica (`PurgarSesionesVencidas` / `TareaPurgaPeriodica`) y la expiración lógica
están desactivadas (`RETENTION_PURGE_ENABLED=false` y `RETENTION_EXPIRATION_ENABLED=false`), al
igual que `RATE_LIMIT_ENABLED=false`. Sin embargo, `deploy/compose.production.yml` fija los tres
interruptores en `"true"` sobre `.env` al desplegar, aplicando los valores configurados en `.env` o
los defaults técnicos (salvo override en `/admin/configuracion`), pese a que los plazos y límites
siguen **pendientes de aprobación institucional** (esa purga alcanza solo a `sesiones` y no implica
aprobación ni borrado automático para las bandejas de Meta; ver
[Operación](operacion.md#parámetros-propuestos-de-límites-y-retención-pendientes-de-aprobación)).
El formato guardado está versionado (`serialization.py`, v2) y lee los anteriores.

### Concurrencia y restricción de un solo proceso (`application/locks.py`)
`KeyedLock` serializa los mensajes de una misma conversación y expone `en_espera(key)` para acotar
la cola por conversación; conversaciones distintas corren en paralelo. Es un bloqueo **en memoria
del proceso**: es seguro únicamente con **un solo proceso** (por ejemplo, `uvicorn --workers 1` y
una sola réplica). El escalado horizontal con múltiples procesos o réplicas **no está habilitado**
y requerirá bloqueo transaccional en PostgreSQL (`SELECT … FOR UPDATE` o advisory locks en
`SqlSessionStore`) y estado compartido para límites de frecuencia.

### Cierre coordinado de recursos (`container.py`, `interfaces/cli.py`)
`Aplicacion.close()` (y su soporte de `async with Aplicacion`) cierra de forma idempotente y
ordenada la tarea de purga periódica (si estuviera activa), el cliente de IA (`GeminiClient` o
`LLMConRespaldo`, cerrando tanto el principal como el de respaldo), el cliente HTTP de lectura de
WordPress (`WordPressApi`), el de registro de consultas (`WordPressRegistroConsultas` o simulador)
y el almacén de sesiones (`SqlSessionStore` / `InMemorySessionStore`). En `cli.py`, el ciclo de
vida corre dentro de un único `asyncio.run(...)` con `try ... finally` para garantizar el cierre en
salida normal, `KeyboardInterrupt`/`EOFError` o excepción no controlada, sin filtrar secretos ni
datos personales en los logs si algún cierre falla.

### Datos de WordPress (`infrastructure/wordpress/`)
Solo GET sin autenticación, con caché de 5 minutos por proceso. Si el sitio falla se sirve la
última copia válida **solo si tiene hasta una hora** (`max_stale_segundos`): pasado ese tiempo, con
el sitio caído, se dice que no se pudo consultar en lugar de informar datos viejos. Los textos se
limpian (`texto.py`) y los contactos y banderas se normalizan al leer (`correo()` convierte la lista
que entrega el sitio en direcciones; `booleano()` entiende `"0"`, `"false"`, `"1"`). El catálogo de
programas (`WordPressProgramasRepository.listar`) enriquece las ofertas publicadas con el campo
oficial `abreviacion` de `/wp-json/flacso/v1/ofertas` (por ejemplo, `MEDUTIC` en la oferta `24160`).

## Resiliencia

| Falla | Qué pasa |
|---|---|
| El proveedor tarda o da 429/5xx | El cliente de Gemini reintenta 3 veces (timeout de 25 s por pedido). |
| Sigue sin responder y hay `GEMINI_FALLBACK_MODEL` | `LLMConRespaldo` conmuta al modelo de respaldo y deja descansar al principal 60 s. Solo ante fallos transitorios (`ProveedorNoDisponible`): un pedido inválido no conmuta. |
| Falla todo | Se responde `FALLBACK_REPLY` y se registra el error. |
| Ráfaga de mensajes o exceso de cola | `LimitadorFrecuencia` devuelve `RATE_LIMIT_REPLY` sin gastar llamadas al modelo, manteniendo un margen adicional cuando hay un pedido de información activo y permitiendo cancelar en forma determinista. |
| El modelo elige mal o inventa una respuesta | Parámetros inválidos o respuesta inexistente → «no pudimos entender su consulta» con el menú. Nunca se ejecuta algo fuera del catálogo. |
| WordPress no responde | Se usa la copia en caché; sin copia, texto fijo: «no pudimos consultar el sitio». |
| Falla el registro de una consulta | Se informa que no se pudo confirmar el registro, se marca `registro_incierto=True` conservando el `id_proceso` (y por lo tanto el `eventId` para no duplicar si se reintenta) y el proceso queda abierto. |

## Decisiones de diseño

- **El modelo es un enrutador, no un redactor.** Elegir una función y completar parámetros es una
  tarea acotada y verificable; redactar no. Con textos fijos el asistente no puede alucinar un
  precio, un enlace ni una promesa, y el mismo dato produce siempre el mismo mensaje.
- **El código decide lo que importa.** Valida cada dato, lleva las etapas, arma los enlaces y
  dispara el registro. Nada que cambie datos o muestre una URL depende de que el modelo se porte
  bien.
- **La escritura no es una respuesta elegible.** Registrar la consulta la hace
  `RegistrarConsultaInformacion` después de una confirmación explícita.
- **Catálogo cerrado.** Lo que el asistente puede decir está enumerado, es revisable y probable con
  textos exactos. El costo: no puede contestar lo que no esté previsto (ver el límite en
  [Conversación](conversacion.md#lo-que-el-asistente-no-hace)).
- **Respuesta neutral, presentación por canal.** El agente no sabe qué soporta cada medio (ver
  [Canales y presentación](canales-y-presentacion.md)).
- **Datos personales fuera del historial.** Durante el proceso de pedir más información, los mensajes de la
  persona y las respuestas con sus datos se guardan redactados; el modelo sí recibe lo que escribe
  para interpretarlo.
