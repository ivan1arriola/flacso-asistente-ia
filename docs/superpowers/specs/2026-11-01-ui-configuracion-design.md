# Diseño: UI privada de configuración

> **REEMPLAZADO — no implementar.** Se descartó la pantalla web a favor de un comando por SSH: ver [diseño de `asistente-config`](2026-11-01-cli-configuracion-design.md). Se conserva como registro de lo evaluado.

## Intención

Dar a quien opera `flacso-asistente-ia` una pantalla pequeña para revisar el estado efectivo y preparar cambios comunes sin editar archivos a mano. El chat sigue recibiendo una configuración resuelta; `domain/` y `application/` no conocen esta interfaz, el canal ni el servidor.

## Alcance del MVP

- Pantalla accesible desde el servidor por túnel SSH, no publicada en el dominio.
- Mostrar salud de API y base, modo de prueba, modelo activo y si la clave de Gemini está configurada. No mostrar el valor de ningún secreto.
- Permitir preparar cambios de Gemini: clave (solo escribir o reemplazar), modelo principal, modelo de respaldo y nivel de razonamiento.
- Validar tipos y restricciones de `Settings` antes de preparar cambios; mostrar una vista previa que nombre las claves modificadas y oculte sus valores.
- Guardar un archivo de configuración pendiente con permisos restrictivos. La pantalla no activa el cambio ni reinicia contenedores. Mostrar el comando operativo para que un operador lo aplique por SSH, con respaldo previo y comprobación de salud.

## Fuera de alcance

No habilitar ni configurar desde la UI Instagram, Messenger, envíos reales o el registro de consultas a WordPress. No exponer `DATABASE_URL`, contraseñas, variables de Compose, políticas de límites/retención pendientes de aprobación, edición de versiones, logs, usuarios o roles. No guardar secretos en PostgreSQL, no hacer hot reload y no conceder al panel acceso al socket Docker ni permisos `sudo`.

## Enfoques considerados

1. **Panel dentro del proceso de chat y aplicación automática:** sencillo de navegar, pero el reinicio corta la petición que lo inició y el rollback no puede depender del proceso caído. Darle acceso a Docker también rompe el aislamiento del contenedor.
2. **Configuración y secretos en PostgreSQL con recarga dinámica:** evita reinicios, pero requiere rediseñar la configuración al arranque y el ciclo de vida de clientes; mezcla secretos operativos con la base de sesiones.
3. **Editor privado separado que prepara cambios y aplicación manual por SSH (elegido):** conserva la configuración de arranque y no necesita privilegios de host. Añade un paso operativo explícito, adecuado mientras la conexión real de Meta no está habilitada.

## Restricciones y decisiones

- `Settings` se carga al inicio y el servicio corre con un worker; cambios activos requieren recrear la API.
- Compose fija Meta y el registro institucional en apagado. La UI debe mostrar el estado efectivo y no insinuar que una variable de `.env` puede superar esos bloqueos.
- La UI no debe leer secretos existentes. Los secretos nuevos se validan, se escriben solo en el archivo pendiente y nunca aparecen en HTML, respuestas, errores, vista previa o logs.
- La lista de variables editables es cerrada. El archivo pendiente conserva permisos `0600`, se escribe atómicamente y el operador revisa el resumen antes de aplicar.
- La aplicación manual debe conservar una copia anterior, validar la configuración con el mismo `Settings` del servicio, recrear solo la API y comprobar salud; no debe tocar PostgreSQL ni otros servicios.

## Pendiente para quien implemente

Elegir la tecnología de la pantalla según las dependencias existentes. Mantenerla fuera de `application/` y `domain/`; separar el proceso/interfaz de administración del proceso del chat y enlazarlo solo a loopback. Documentar acceso por túnel SSH, creación, aplicación y recuperación de cambios. No desplegar ni activar credenciales reales como parte de esta primera versión.
