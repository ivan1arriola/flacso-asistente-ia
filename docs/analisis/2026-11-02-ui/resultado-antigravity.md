# Resultado — Parte de Antigravity (`admin_vistas.py`)

## Archivos creados / editados
- `src/asistente/interfaces/admin_vistas.py`: implementación completa de `SesionVista`, `css()`, `js()`, `vista_login`, `vista_palabras`, `vista_estado`, `vista_configuracion`, `vista_usuarios` y `vista_cambiar_clave`.
- `docs/analisis/2026-11-02-ui/resultado-antigravity.md`: este resumen.

## Decisiones de diseño

1. **Cumplimiento estricto de CSP (`default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'`)**:
   - No se incluyó ningún `<style>` ni `<script>` inline, ni atributos `style="..."` u `on*` en el HTML.
   - Todas las páginas enlazan `/admin/static/admin.css` y `/admin/static/admin.js` (con `defer`).

2. **Estética institucional, accesibilidad y diseño responsivo**:
   - Paleta sobria institucional para FLACSO Uruguay con soporte automático de modo claro y oscuro mediante `@media (prefers-color-scheme: dark)` y `color-scheme: light dark`.
   - Enlace «Saltar al contenido» (`.skip-link`), foco visible (`:focus-visible`), asociación explícita `<label for="...">` en cada control, y roles ARIA (`role="alert"`, `role="status"`, `aria-current="page"`, `role="listbox"`).
   - Las tablas (`.tabla-responsiva`) se transforman en tarjetas apiladas desde `720px` hacia abajo (probado para `360px` de ancho) mostrando la etiqueta de cada columna mediante `data-label`.

3. **Degradación elegante sin JavaScript y mejoras progresivas en `js()`**:
   - Todas las operaciones (login, salir, cambio de clave, alta/edición/alternar/quitar palabras clave, probar comentario, cerrar revisión, crear/desactivar/reiniciar usuario) funcionan mediante formularios HTML estándar (`application/x-www-form-urlencoded`) sin requerir JS.
   - **Confirmaciones (`data-confirmar`)**: las acciones destructivas o de cierre operativo (`/admin/palabras/quitar`, `/admin/estado/cerrar`, `/admin/usuarios/desactivar`, `/admin/usuarios/reiniciar`) llevan `data-confirmar` tanto en el `<form>` como en el `<button type="submit">`. El listener global de `submit` en `admin.js` invoca `window.confirm(...)` una sola vez y cancela el envío si la persona rechaza; sin JS el formulario se envía normalmente.
   - **Autocompletado de programas (`/admin/api/programas`)**: al escribir 2 o más caracteres en el campo `objetivo` (`#campo-objetivo`), `admin.js` consulta `/admin/api/programas?q=...` con debounce de 180 ms, completa tanto el `<datalist id="sugerencias-programas">` como la lista desplegable accesible (`#lista-sugerencias-programas`, máx. 8 resultados) y, al elegir un programa, completa su nombre y ajusta automáticamente el selector `tipo` si corresponde.
   - **Vista previa en tiempo real**: el bloque `#vista-previa-comentario` muestra la respuesta pública (`vistas.TEXTO_COMENTARIO_PUBLICO`) y el encabezado del mensaje privado (`vistas.TEXTO_COMENTARIO_APERTURA`), actualizando en vivo la condición de disparo y el resumen de parámetros a medida que se edita el formulario. Además, cada fila de la tabla incluye un botón «Editar» (`data-cargar-disparador`) que copia sus datos al formulario para facilitar reemplazos.

4. **Resiliencia en la integración con el backend de Codex**:
   - En `vista_palabras`, si `resultado` llega precalculado desde el backend se muestra directamente escapado; si `probar` viene con texto y `resultado` llega vacío, se calcula como respaldo con `domain.comentarios.resolver`.
   - En `vista_estado`, la clave de cada elemento en revisión se extrae buscando `clave_evento`, `event_key`, `comentario_id` o `id` para ser compatible tanto con `MetaEventStore.revisiones()` como con `ComentarioStore.revisiones()`. El formulario `POST /admin/estado/cerrar` solo se renderiza cuando `sesion.rol == "admin"`.
   - Todas las salidas dinámicas pasan por `html.escape(..., quote=True)`.

## Cumplimiento del contrato
- Se cumplieron todos los puntos del contrato especificado en `docs/analisis/2026-11-02-ui/encargo-ui-admin.md`, sin tocar archivos fuera del alcance asignado ni ejecutar comandos.
