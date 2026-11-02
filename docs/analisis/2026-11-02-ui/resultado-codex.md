# Resultado de Codex: backend del panel de administración

## Implementado

- Login con usuario y contraseña, cookies `HttpOnly`, `Secure`, `SameSite=Strict`, sesión de 8 horas y token CSRF por sesión.
- Usuarios persistidos en `admin_usuarios`, con `hashlib.scrypt` (sal aleatoria, `N=16384`, `r=8`, `p=1`), comparación de hash en tiempo constante, roles `admin`/`editor`, estado activo y último ingreso.
- Bloqueo creciente por intentos fallidos por nombre de usuario e IP, en memoria del proceso. Los logs de seguridad no incluyen contraseñas ni comentarios.
- Bootstrap: si la tabla está vacía, `ADMIN_TOKEN` permite entrar como `admin` únicamente para definir una clave definitiva de al menos 12 caracteres. No se admite conservar `ADMIN_TOKEN` como clave; después del cambio deja de autenticar.
- CLI `asistente-usuarios crear USUARIO --rol admin|editor`, `listar` y `desactivar`; solicita las claves sin eco y requiere `DATABASE_URL` persistente.
- Rutas de palabras clave, estado, configuración, usuarios, cambio de clave, autocompletado de programas, salida y recursos estáticos. Los permisos se validan en las rutas, incluyendo el estado actual de la cuenta activa.
- El estado y el cierre de revisiones funcionan también con la integración Meta desactivada. Cerrar marca `operator_resolved`; no reintenta envíos. `ComentarioStore` ahora ofrece `revisiones()` sin texto y `cerrar_revision()`.
- Encabezados CSP, `nosniff`, `no-referrer` y `no-store` en páginas del panel. Configuración solo lectura y secretos expuestos únicamente como “configurada”/“vacía”.
- `/admin/api/programas` reutiliza `WordPressApi` y `WordPressProgramasRepository`, con caché de proceso; ante falla devuelve `[]`.

## Operación

Instalá el paquete como siempre y ejecutá `asistente-usuarios crear admin --rol admin` para crear la primera cuenta. En el primer uso podés usar `ADMIN_TOKEN` como bootstrap solamente si todavía no existe ningún usuario. La tabla nueva se crea con `create_all`; `meta_disparadores` no se modifica. No requiere dependencias nuevas.

## Verificación

`python -m compileall -q src/asistente` terminó sin errores.

Suite completa: **434 passed, 7 skipped**. Comando ejecutado en Windows: `.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-release -p no:cacheprovider`.

Los temporales de pytest se guardaron bajo el repositorio porque el directorio temporal global del entorno rechazó permisos.

## Notas y límites

- El limitador de intentos es local a un proceso, en línea con la restricción actual de una sola instancia.
- Cuando `ADMIN_TOKEN` está vacío, el secreto de firma de cookies se genera al crear el router; un reinicio invalida sesiones activas.
- No se desplegó, ni se hizo commit o push.
