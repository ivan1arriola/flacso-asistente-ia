# Auditoría del panel `/admin`

Revisión del panel web (bloque C del plan): qué se encontró, qué se arregló y qué queda como trabajo futuro.

## Hallazgos y arreglos

| Hallazgo | Arreglo |
|---|---|
| `/` devolvía un JSON | `/` redirige (302) a `/admin`, y `GET /admin` redirige a `/admin/estado`, que sin sesión lleva a la pantalla de entrada. Con el panel inactivo (sin usuarios ni token, o sin base persistente) `/admin` responde 404. |
| Cada guardado de la configuración reinicia la recepción | Se mantiene, pero con drenado ordenado: `ConsumidorMeta.close()` y `ConsumidorComentarios.close()` esperan hasta 10 s a que termine el paso en curso; si no termina se cancela y, al arrancar la integración nueva, ese mensaje o comentario queda en `review`. El formulario avisa antes. |
| Opciones peligrosas mezcladas con el resto | Sección «Zona de riesgo» con `meta_send_enabled`, `retention_purge_enabled`, `retention_expiration_enabled` y `flacso_inquiries_token`. Cualquier cambio efectivo (incluido «volver al valor del .env») exige escribir `CONFIRMAR`; se valida en el backend (`ConfiguracionViva.aplicar`, comparando el valor efectivo nuevo con el anterior). El rol editor no la ve. `flacso_inquiries_token` pasó a `SecretStr`. |
| `public_base_url` estaba en Telegram | Nueva sección «Servidor» con `public_base_url` y `meta_verify_token`, con la advertencia de que deben coincidir con la app de Meta y con el webhook de Telegram. |
| La cookie `Secure` rompía el login local por HTTP | `secure = entorno == "produccion" or request.url.scheme == "https"`. `/admin/salir` borra la cookie con los mismos flags. |
| CSS y JS en strings de Python | Pasaron a `src/asistente/interfaces/static/admin.{css,js}`, servidos por las mismas rutas (con el panel activo, `Cache-Control` y CSP), leídos con `importlib.resources` y cacheados. `package-data` los incluye en la distribución. |
| `meta_review_retention_days` no era editable aunque su interruptor sí | Ahora se edita junto a `meta_review_retention_enabled`. |
| `type("SesionVista", (), s)()` repetido en cada ruta | Dependencias `sesion_actual` y `sesion_admin` que devuelven `SesionVista`. |
| Editor de publicaciones rechazaba un programa o seminario vinculado que salió del catálogo | Se conservan los programas y seminarios ya vinculados, igual que los eventos. |
| La lista de publicaciones filtraba por estado después de traer las 200 más nuevas | `PublicacionStore.listar` filtra en SQL (uno o varios estados) antes del límite. |
| El buscador de casillas no ocultaba nada (`display: inline-flex` pisaba `hidden`) | `label.casilla[hidden] { display: none }`. |

## Pendiente

- Verificar con `docker build` que la imagen sirve `admin.css` (el test comprueba la configuración de `package-data`, no construye la imagen).
- La clave de sesión se regenera en cada arranque si no hay `ADMIN_TOKEN`: las sesiones no sobreviven a un reinicio.

## Propuesta futura: Jinja2 + htmx

`admin_vistas.py` arma el HTML concatenando strings (unas 2.000 líneas). Funciona y está probado, pero es difícil de leer y de cambiar. Una reescritura posible, por etapas y sin tocar la lógica de `admin.py`:

1. Plantillas Jinja2 con autoescape (`templates/*.html`, con una base común para el marco y la navegación), una pantalla por vez empezando por Configuración, que es la más larga.
2. htmx para lo que hoy hace el JS a mano (buscador de publicaciones, chat de prueba, filtros), servido localmente para respetar la CSP `script-src 'self'`.
3. Mantener `SesionVista` como único contexto de plantilla y los tests de ruta como red de seguridad: el HTML cambia, los contratos (rutas, CSRF, roles) no.

Costo estimado: de uno a dos días por pantalla grande. Beneficio: menos código, escape automático y diseño editable sin tocar Python. No se hizo porque los arreglos de este bloque no lo necesitan.
