# Arquitectura

Hexagonal: el negocio no conoce a Gemini, a WordPress ni a ningún canal. Las dependencias
apuntan hacia adentro.

```text
interfaces/ ─▶ application/ ─▶ domain/
                    ▲
infrastructure/ ────┘   (implementa los puertos que definen domain/ y application/)
container.py            (único lugar donde se conectan las piezas concretas)
```

| Carpeta (`src/asistente/`) | Qué hay |
|---|---|
| `domain/` | Entidades y reglas sin librerías externas: programas y sus tipos, reglas de inscripción, estado de la conversación, datos y validación del proceso de pedir más información, puertos de datos. |
| `application/` | El agente, el selector, el catálogo de respuestas (`respuestas/`), el proceso de pedir más información, la presentación por canal, el formato de texto y los casos de uso. Define los puertos `LLMClient` y `SessionStore`. |
| `infrastructure/` | `gemini/` (cliente), `wordpress/` (lectura y registro de consultas), `storage/` (sesiones en memoria o SQL). |
| `interfaces/` | Un adaptador por canal. Hoy solo `cli.py`. |

**Regla central:** `application/` y `domain/` no importan ningún SDK de proveedor. `google.genai`
solo aparece en `infrastructure/gemini/`. El agente habla con el modelo mediante los tipos
neutrales de `application/llm.py` (`Message`, `ToolCall`, `ToolSpec`, `LLMReply`).

## La idea: la IA elige, el código responde

El modelo **no escribe nada que vea la persona**. En cada mensaje hace una sola cosa: elegir cuál
de las respuestas del catálogo corresponde y completar sus parámetros con lo que la persona dijo.
Todo lo demás lo hace el código: buscar en el sitio, validar, armar el texto y las opciones, llevar
el estado y registrar la consulta.

```text
mensaje (canal, usuario, texto)
   │
   ▼  Agent.responder ── bloqueo por conversación (KeyedLock) ── carga la sesión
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

Cada mensaje cuesta **una** llamada a la IA (cero si es un saludo). Dentro del pedido de más
información, también una por mensaje, para interpretar lo que escribió la persona.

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
solo el texto. Ante un error del proveedor responde `FALLBACK_REPLY`. Guarda el historial recortado
(`HISTORY_MAX_MESSAGES`) y aplica `a_texto_plano` al texto.

### Estado de la conversación (`domain/conversacion.py`)
Una etapa (`inicio`, `explorando`, `en_programa`, `derivado`), el programa en foco y, si existe, el
proceso de pedir más información en curso. Lo mueven los eventos que emiten las respuestas.

### Sesión (`application/ports.py`, `infrastructure/storage/`)
Historial (solo texto) y estado por clave `canal:usuario`. `InMemorySessionStore` para desarrollo;
`SqlSessionStore` (PostgreSQL o SQLite) guarda un documento JSON por conversación en la tabla
`sesiones`, con `updated_at` para purgar (`purge_older_than`, que todavía nadie programa). El
formato guardado está versionado (`serialization.py`, hoy v2) y lee los anteriores.

### Concurrencia (`application/locks.py`)
`KeyedLock` serializa los mensajes de una misma conversación; conversaciones distintas corren en
paralelo. Es un bloqueo **en memoria del proceso**: es seguro con **un solo proceso** (por ejemplo,
`uvicorn --workers 1`); con varios hace falta un bloqueo en la base (`SELECT … FOR UPDATE` en
`SqlSessionStore`).

### Datos de WordPress (`infrastructure/wordpress/`)
Solo GET sin autenticación, con caché de 5 minutos por proceso. Si el sitio falla se sirve la
última copia válida **solo si tiene hasta una hora** (`max_stale_segundos`): pasado ese tiempo, con
el sitio caído, se dice que no se pudo consultar en lugar de informar datos viejos. Los textos se
limpian (`texto.py`) y los contactos y banderas se normalizan al leer (`correo()` convierte la lista
que entrega el sitio en direcciones; `booleano()` entiende `"0"`, `"false"`, `"1"`).

## Resiliencia

| Falla | Qué pasa |
|---|---|
| El proveedor tarda o da 429/5xx | El cliente de Gemini reintenta 3 veces (timeout de 25 s por pedido). |
| Sigue sin responder y hay `GEMINI_FALLBACK_MODEL` | `LLMConRespaldo` conmuta al modelo de respaldo y deja descansar al principal 60 s. Solo ante fallos transitorios (`ProveedorNoDisponible`): un pedido inválido no conmuta. |
| Falla todo | Se responde `FALLBACK_REPLY` y se registra el error. |
| El modelo elige mal o inventa una respuesta | Parámetros inválidos o respuesta inexistente → «no pudimos entender su consulta» con el menú. Nunca se ejecuta algo fuera del catálogo. |
| WordPress no responde | Se usa la copia en caché; sin copia, texto fijo: «no pudimos consultar el sitio». |
| Falla el registro de una consulta | Se informa que **no** se envió y se ofrece reintentar o escribir a Inscripciones. El proceso queda abierto. |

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
