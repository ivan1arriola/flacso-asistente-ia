# Canales y presentación

Cómo se envían listas y botones sin que el agente sepa qué medio los muestra.

## El problema

Instagram, Messenger y WhatsApp admiten cosas distintas (respuestas rápidas, plantillas de
botones, carruseles) con límites distintos. Un canal de solo texto no admite nada de eso. Si el
agente decidiera la forma, habría que tocarlo con cada canal nuevo.

## La solución: una estrategia por canal

```text
Respuesta (neutral)  ──▶  Presentador del canal  ──▶  [Mensaje, ...]  ──▶  transporte
 texto + opciones          decide la forma             ya adaptados          solo traduce
 (application/respuesta)   (interfaces/presentacion)                        (consola, Meta)
```

### La respuesta neutral

`Agent.responder()` devuelve una `Respuesta`: un texto y una tupla de `Opcion`, sin ningún límite
de ningún medio.

| Campo de `Opcion` | Significado |
|---|---|
| `titulo` | Nombre completo de la opción. |
| `valor` | Lo que «dice» la persona al elegirla. Vacío = el título. |
| `url` | Si existe, es un botón de enlace: abrirlo no le envía nada al asistente. |
| `detalle` | Subtítulo. Si alguna opción lo tiene, se prefiere una lista. |
| `corto` | Nombre para botones chicos. Vacío = el título recortado. |

**Elegir una opción equivale a escribir su `valor`.** No hay un camino aparte para los botones: lo
que llega al asistente es un mensaje de texto y sigue el flujo de siempre. Por eso las opciones
nunca pueden hacer algo que la persona no podría pedir escribiendo. La persona también puede
elegir **escribiendo** su número o posición («2», «la segunda»): ver
[Conversación](conversacion.md#elegir-una-opción-escribiendo).

**De dónde salen.** Las generan las respuestas del catálogo (`Salida.opciones`, con datos reales
del sitio: ni los títulos ni las URL los inventa el modelo) y el proceso de más información (confirmar,
corregir, cancelar, niveles académicos). El primer saludo trae un menú.

### Los mensajes de salida

| Mensaje | Qué es |
|---|---|
| `MensajeTexto` | Solo texto. |
| `MensajeRespuestasRapidas` | Texto con botones efímeros debajo; solo acciones, no enlaces. |
| `MensajeBotones` | Plantilla de botones: acciones y/o enlaces, de pocos. |
| `MensajeLista` | Carrusel o lista de elementos con título, subtítulo y una acción cada uno. |

### Capacidades

`Capacidades` declara lo que admite un medio. Un cero significa «no lo soporta».

| Campo | Instagram | Messenger |
|---|---|---|
| `max_caracteres` (por mensaje) | 1000 | 2000 |
| `respuestas_rapidas` | 13 | 13 |
| `botones` (plantilla) | 3 | 3 |
| `enlaces` (botones que abren una URL) | sí | sí |
| `lista` (elementos del carrusel) | 10 | 10 |
| `max_boton` (texto de un botón) | 20 | 20 |
| `max_titulo_lista` | 80 | 80 |
| `max_texto_botones` (texto junto a una plantilla) | 640 | 640 |

> **A verificar.** Estos límites se cargaron de lo que se conocía de la documentación de Meta al
> escribirlos. Hay que confirmarlos contra la documentación vigente al construir el adaptador.

### Las estrategias

**`PresentadorConWidgets(capacidades)`** — para medios con botones. Elige la forma más rica que
entra y, si ninguna entra, degrada a texto:

1. Si hay opciones con `detalle` y el medio tiene lista → `MensajeLista` (hasta el tope; títulos
   completos hasta 80 caracteres).
2. Si caben en una plantilla (hasta 3, enlaces incluidos) → `MensajeBotones`. Si el texto es más
   largo de lo que admite la plantilla, se manda aparte y los botones llevan «Elija una opción».
3. Si son acciones y caben en las respuestas rápidas → `MensajeRespuestasRapidas`. Los enlaces
   pasan al texto, porque no se pueden abrir desde una respuesta rápida.
4. Si nada entra → texto con las opciones escritas debajo.

Además: si el medio no admite botones de enlace, las URL van en el texto; y el texto largo se
parte (**también cuando se le agregan enlaces u opciones como texto: ningún mensaje supera el tope
del canal**) (sin cortar palabras ni enlaces) y las opciones quedan en el **último** mensaje.

**`PresentadorTexto(max_caracteres)`** — para medios sin botones ni listas (y como respaldo de
un canal desconocido): el texto con las opciones escritas debajo, los enlaces como «título: URL».

Un texto de botón se acorta a su límite, pero lo que se **envía** al tocarlo es el `valor`
completo: recortar el rótulo no cambia el significado.

## Probar en la consola

La consola usa la misma estrategia que un canal real y simula un DM de Instagram:

```bash
asistente-consola                 # simula Instagram
asistente-consola --como messenger
asistente-consola --como texto    # medio sin botones ni listas
```

Las opciones se dibujan numeradas (`[1] Maestrías`, `1. Título` en las listas, `[enlace] …`) y
escribir el número equivale a tocarlas. Valen solo para el mensaje siguiente, como las
respuestas rápidas de Meta. `--como` cambia solo la presentación: el canal de la conversación
sigue siendo `consola`.

## Sumar un canal

1. **Capacidades:** declarar las de su medio y registrar su presentador en `PRESENTADORES`
   (`interfaces/presentacion.py`). Un canal sin presentador recibe solo texto.
2. **Transporte:** crear `interfaces/<canal>.py` que normalice cada mensaje entrante a
   `IncomingMessage`, llame a `app.agent.responder(...)`, pase la respuesta por
   `presentador_de(canal).presentar(...)` y traduzca cada `Mensaje` al formato del medio. No debe
   decidir cómo mostrar nada.
3. **Entrada de los botones:** el medio envía algo al tocar un botón (un *postback* o un
   `quick_reply`). Convertirlo en el `texto_al_elegir` de la opción y entregarlo como cualquier
   mensaje.
4. **Probar:** una prueba en `tests/test_presentacion.py` con las capacidades del medio.

El adaptador Meta está implementado y desactivado por defecto: valida firmas/cuentas, persiste
antes del 200, deduplica eventos, procesa con un consumidor y guarda cada parte de salida.
Ver [mensajes privados Meta](meta-mensajes-privados.md). No agrupa mensajes consecutivos todavía.
