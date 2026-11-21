# Contrato con el plugin de WordPress

Qué lee hoy el asistente de `https://flacso.edu.uy` y qué campos le faltan al plugin para que el chat
conteste mejor. **La lectura es tolerante**: si un campo nuevo no está, el asistente se comporta
como antes. Todo es solo `GET`, sin autenticación (salvo el registro de consultas, que ya existe).

## Orden de prioridad para el equipo del plugin

1. **Inscripción de los eventos** (`/flacso-charlas/v1/eventos`): con eso el chat manda un botón
   «Inscribirme» directo al formulario, en lugar de explicar cómo hacerlo.
2. **`abreviacion` siempre presente en `/flacso/v1/chatbot/catalogo`** (aunque vacía): evita una
   llamada extra a `/ofertas` en cada actualización del catálogo.
3. **Cabeceras de paginación** `X-WP-Total` y `X-WP-TotalPages` en `/ofertas`, `/cohortes` y
   `/ediciones`: hoy el asistente pide 200 por página y se detiene cuando una página viene corta.
4. **El resto**: `estado` y `gratuito` en eventos, `link_preinscripcion` en cohortes.

## Cómo lo usa el asistente (caché)

- Una respuesta se considera fresca 5 minutos; pasado ese tiempo se vuelve a pedir al sitio.
- Si el sitio falla, se usa la última copia (en memoria o, con base de datos, la guardada) de hasta
  24 horas, y durante 60 segundos no se reintenta.
- Los endpoints paginados se leen completos (hasta 10 páginas de 200) y se guardan como una sola lista.

## `/wp-json/flacso-charlas/v1/eventos`

Respuesta actual: `{"data": {"items": [...]}}`. El asistente pide `per_page`, `order=asc`, `search`
(texto libre de la persona) y `desde` con formato `YYYY-MM-DDT00:00` (el día completo; la hora fina
se filtra en el asistente).

| Campo | Tipo | Estado | Uso |
|---|---|---|---|
| `id` | entero | requerido | Si falta o no es numérico, el ítem se descarta y se registra. |
| `titulo`, `inicio`, `modalidad`, `duracion_minutos`, `lugar_nombre`, `direccion`, `descripcion`, `evento_permalink` / `post_permalink` | | ya existen | Sin cambios. |
| `inscripcion` | objeto `{abierta: bool, url: string}` | **nuevo** | Si `abierta` y hay `url`, el botón del chat lleva ahí. |
| `estado` | string (`programado`, `reprogramado`, `cancelado`) | ya existe | Con `cancelado` el evento no se ofrece. |
| `gratuito` | bool (`true`/`"1"`) | ya existe | El chat agrega «Gratuito.». |

```json
{
  "data": {
    "items": [
      {
        "id": 31877,
        "titulo": "Charla sobre género",
        "inicio": "2026-11-25T18:00:00",
        "modalidad": "virtual",
        "duracion_minutos": 90,
        "evento_permalink": "https://flacso.edu.uy/charlas/genero/",
        "inscripcion": {"abierta": true, "url": "https://formularios.flacso.edu.uy/f/charla-genero/"},
        "estado": "programado",
        "gratuito": true
      }
    ]
  }
}
```

El formulario observado en la página de un evento sigue el patrón
`https://formularios.flacso.edu.uy/f/<slug>/`; esa es la `url` esperada.

## `/wp-json/flacso/v1/chatbot/catalogo`

`{"items": [{id, kind, title, type, url, abreviacion?, alias?}]}`, con `kind` `offer` o `seminar`.

| Campo | Tipo | Estado | Uso |
|---|---|---|---|
| `id` | entero | requerido | Un ítem sin id numérico se descarta y se registra. |
| `abreviacion` (o `abbreviation`) | string | **siempre presente** en las ofertas, vacía si no hay | La **presencia de la clave** evita la llamada a `/ofertas`; sin ella el asistente la completa con las ofertas publicadas. |

```json
{"id": 24160, "kind": "offer", "title": "Maestría en Educación, Innovación y Tecnologías",
 "type": "maestria", "url": "https://flacso.edu.uy/formacion/maestrias/medutic/", "abreviacion": "MEDUTIC"}
```

## `/wp-json/flacso/v1/ofertas`, `/cohortes` y `/ediciones`

Listas (`per_page` hasta 200 y `parent_id` en cohortes y ediciones). **Hoy el plugin ignora `page`**: hay que soportarlo junto con `X-WP-TotalPages`; mientras tanto el asistente pide 200 y corta si una página repite ítems.

| Campo | Tipo | Estado | Uso |
|---|---|---|---|
| cabecera `X-WP-TotalPages` | entero | **nuevo** | Cuántas páginas pedir. Con ella, cualquier fallo (400, 404, 5xx, timeout) en una página ≤ total deja la fuente no disponible y se conserva la última copia completa: nunca se guarda una lista parcial. Sin ella, el fin se reconoce solo por la respuesta estándar de WordPress (400 con `code` `rest_post_invalid_page_number`), una página con menos ítems que `per_page` o una página sin ítems nuevos; cualquier otro 400/404 es no disponible. |
| `id` | entero | requerido | Si falta, el ítem se descarta y se registra. |
| `estado_publicacion` | string | recomendado | **Si falta se toma como publicada**, igual en ofertas, seminarios, cohortes y ediciones. Cualquier valor distinto de `publish` oculta el ítem. |
| `preinscripcion` | `{abierta, url}` | ya existe | Prioridad sobre `link_preinscripcion`. |
| `link_preinscripcion` | string (URL) | **nuevo en cohortes** (ya lo leen las ediciones) | Se usa si `preinscripcion.url` viene vacía. |
| `abreviacion` | string | ya existe en `/ofertas` | Ver catálogo. |

```json
{"id": 100, "numero": 6, "oferta_academica_id": 24160, "estado": "abierta", "estado_publicacion": "publish",
 "fecha_inicio": "2027-04-07", "preinscripcion": {"abierta": true, "url": ""},
 "link_preinscripcion": "https://formularios.flacso.edu.uy/f/medutic-vi/"}
```

## Preguntas frecuentes y convenios (REST estándar)

`/wp/v2/pregunta-frecuente` y `/wp/v2/convenio`: se exige `id` numérico y `title.rendered`; una fila
sin alguno de los dos se descarta y se registra (sin datos personales). `content.rendered`,
`excerpt.rendered` y `link` son opcionales.
