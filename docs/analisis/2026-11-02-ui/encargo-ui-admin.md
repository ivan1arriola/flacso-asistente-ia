# Encargo: panel de administración con usuarios (02/11/2026)

Leé primero AGENTS.md y `src/asistente/interfaces/admin.py` (panel actual: una sola clave compartida `ADMIN_TOKEN`, página de palabras clave) y `tests/test_admin_palabras.py`. Hoy hay 436 tests y pasan. El panel ya está desplegado en `https://ia.flacso.edu.uy/admin/palabras`.

**Objetivo:** convertirlo en un panel con **login por usuario y contraseña**, roles, y varias pantallas. Dos agentes trabajan **en paralelo sobre archivos distintos**: no toques los del otro. Cada uno respeta este contrato.

## Reglas comunes
- Sin dependencias nuevas (ni `python-multipart`, ni CDN, ni frameworks JS). HTML en el servidor, CSS y JS propios en archivos servidos desde `/admin/static/`.
- Español rioplatense (voseo) en el panel. Accesible (labels, foco visible, contraste), responsive desde 360 px, sin dependencia de JS para las operaciones básicas (el JS solo mejora: autocompletado y vista previa).
- Escapar siempre con `html.escape`. Nunca mostrar secretos (claves de Gemini, tokens, hashes).
- Fuera de alcance para ambos: despliegue, commit, push, tocar el servidor, Meta real, cambios en `domain/` y `application/` salvo lo indicado.

## Contrato entre los dos

**Archivo de Antigravity: `src/asistente/interfaces/admin_vistas.py`** (funciones puras que devuelven `str` con HTML completo; no importan FastAPI ni la base):

```python
@dataclass(frozen=True)
class SesionVista:
    usuario: str
    rol: str          # "admin" | "editor"
    csrf: str         # va en un <input type="hidden" name="csrf"> de CADA formulario POST

def css() -> str: ...    # se sirve en /admin/static/admin.css
def js() -> str: ...     # se sirve en /admin/static/admin.js  (autocompletado de programas + vista previa)
def vista_login(error: str = "") -> str: ...
def vista_palabras(sesion, disparadores: list[Disparador], probar: str = "", publicacion: str = "",
                   resultado: str = "", aviso: str = "", error: str = "") -> str: ...
def vista_estado(sesion, comentarios: dict[str, int], mensajes: dict[str, int],
                 revisiones_comentarios: list[dict], revisiones_mensajes: list[dict],
                 aviso: str = "", error: str = "") -> str: ...
def vista_configuracion(sesion, filas: list[tuple[str, str, str]]) -> str: ...   # (variable, valor visible o «configurada», nota)
def vista_usuarios(sesion, usuarios: list[dict], aviso: str = "", error: str = "") -> str: ...   # solo rol admin; dict: usuario, rol, activo(bool), ultimo_ingreso(str)
def vista_cambiar_clave(sesion, error: str = "", aviso: str = "") -> str: ...
```
Todas las vistas (salvo `vista_login`) comparten un marco: encabezado con nombre del panel, navegación (Palabras clave · Estado · Configuración · Usuarios [solo admin]), usuario conectado, «Cambiar clave» y «Salir» (POST con csrf). Las vistas con acciones destructivas piden confirmación (atributo `data-confirmar` que `js()` convierte en `confirm()`; sin JS el botón igual funciona).

**Nombres de rutas y campos de formulario** (Codex los implementa, Antigravity los usa en `action=`/`name=`). Todos los POST son `application/x-www-form-urlencoded`:

| Ruta | Método | Campos |
|---|---|---|
| `/admin/entrar` | GET, POST | `usuario`, `clave` |
| `/admin/salir` | POST | `csrf` |
| `/admin/clave` | GET, POST | `csrf`, `actual`, `nueva`, `repetir` |
| `/admin/palabras` | GET | query: `probar`, `publicacion` |
| `/admin/palabras/guardar` | POST | `csrf`, `id`, `palabras`, `respuesta`, `objetivo`, `tipo`, `publicacion` (igual que hoy) |
| `/admin/palabras/alternar`, `/admin/palabras/quitar` | POST | `csrf`, `id` |
| `/admin/estado` | GET | — |
| `/admin/estado/cerrar` | POST | `csrf`, `clave_evento`, `tipo` (`mensaje` o `comentario`) — solo admin |
| `/admin/configuracion` | GET | — (solo lectura) |
| `/admin/usuarios` | GET | — (solo admin) |
| `/admin/usuarios/crear` | POST | `csrf`, `usuario`, `rol`, `clave` — solo admin |
| `/admin/usuarios/desactivar`, `/admin/usuarios/reiniciar` | POST | `csrf`, `usuario` (`reiniciar` recibe además `clave`) — solo admin |
| `/admin/api/programas` | GET | query `q` → JSON `[{"nombre": str, "tipo": str}]`, máx. 8; lo consume `js()` para autocompletar el campo «Programa o tema» |
| `/admin/static/admin.css`, `/admin/static/admin.js` | GET | públicos, con `Cache-Control` corto |

## Parte de Antigravity — diseño y pantallas (SOLO editar archivos; NO ejecutes comandos)
Creá `src/asistente/interfaces/admin_vistas.py` con el contrato de arriba.
- Diseño sobrio e institucional, legible, modo claro y oscuro con `prefers-color-scheme`. Tablas que en móvil se convierten en tarjetas.
- **Palabras clave:** tabla + formulario de alta; autocompletado del programa (JS contra `/admin/api/programas`); «vista previa»: texto que recibiría la persona (usá `vistas.TEXTO_COMENTARIO_APERTURA` de `application/respuestas/vistas.py`, solo para mostrar el encabezado) y caja «Probar un comentario» con el resultado ya calculado (`resultado` llega listo).
- **Estado:** recuentos por estado (mensajes privados y comentarios), lista de elementos en revisión con su código técnico y botón «Cerrar revisión» (solo admin) que envía `clave_evento` y `tipo`; explicá en una línea qué significa cerrar (no reintenta nada).
- **Configuración:** tabla de solo lectura; aclaración visible de que los cambios se hacen por SSH con `asistente-config`.
- **Usuarios:** alta, desactivar, reiniciar clave.
- Escribí un resumen breve en `docs/analisis/2026-11-02-ui/resultado-antigravity.md` con decisiones de diseño y cualquier cosa del contrato que no pudiste cumplir. No agregues tests: los escribe Codex.

## Parte de Codex — backend, login, usuarios, rutas, tests
Reescribí `src/asistente/interfaces/admin.py` (podés dividirlo en `interfaces/admin_*.py` salvo `admin_vistas.py`, que es de Antigravity) y agregá lo necesario fuera de `domain/`:
- **Usuarios en SQL** (tabla nueva en la misma base, creada con `create_all`; sin romper `meta_disparadores`): usuario único, hash de contraseña con `hashlib.scrypt` (sal por usuario, parámetros razonables, comparación en tiempo constante), rol `admin|editor`, activo, último ingreso. Mínimo 12 caracteres de contraseña.
- **Arranque:** CLI `asistente-usuarios` (`crear USUARIO --rol admin`, pide la contraseña sin eco; `listar`; `desactivar`). Además, si **no hay usuarios** y existe `ADMIN_TOKEN`, el login con usuario `admin` y esa clave entra y obliga a crear su contraseña definitiva (después `ADMIN_TOKEN` deja de servir para entrar). Documentalo.
- **Sesiones:** cookie firmada HttpOnly/Secure/SameSite=Strict (como la actual), vencimiento de 8 h, token CSRF por sesión que vale para los formularios. Cerrar sesión. Bloqueo por intentos fallidos (por usuario e IP, en memoria, con espera creciente). Registrar eventos de seguridad (login fallido, alta, baja) **sin** contraseñas ni textos de comentarios.
- **Roles:** `editor` solo ve y modifica palabras clave y ve estado y configuración; `admin` además cierra revisiones y gestiona usuarios. Verificar rol en cada ruta (no solo ocultar botones).
- **Encabezados:** `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'` (por eso el CSS/JS van en archivos, nada inline), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` en páginas.
- **Datos para las vistas:** estado desde `MetaEventStore.recuentos()/revisiones()` y `ComentarioStore.recuentos()` (agregá `revisiones()` a `ComentarioStore` con la misma forma que la de `MetaEventStore`, sin textos privados); configuración desde `Settings` mostrando solo variables no secretas y «configurada»/«vacía» para secretos (nunca valores); cerrar revisión con `cerrar_revision` (agregá el equivalente en `ComentarioStore`).
- **Autocompletado `/admin/api/programas`:** reutilizá el catálogo de WordPress ya existente (`WordPressApi`/repositorio de programas, caché incluida); si el sitio no responde devolvé `[]`.
- Las rutas siguen devolviendo 404 si no hay base persistente. El panel no depende de que Instagram esté activo.
- **Tests** (reemplazá/ampliá `tests/test_admin_palabras.py`; httpx + `ASGITransport` + SQLite temporal): login correcto/incorrecto, bloqueo por intentos, vencimiento, CSRF, rol editor sin acceso a usuarios y a cerrar revisiones, alta/baja de usuario, hash correcto, bootstrap con `ADMIN_TOKEN`, encabezados de seguridad, escape de HTML, ningún secreto en las páginas. Mientras `admin_vistas.py` no exista o esté incompleto, probá con un doble mínimo de las vistas (no esperes a Antigravity), y cuando exista corré todo.
- Corré `pytest -q` y reportá el resultado exacto. Resumen en `docs/analisis/2026-11-02-ui/resultado-codex.md`.
