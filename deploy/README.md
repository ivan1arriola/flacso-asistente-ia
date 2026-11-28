# Instalación en servidor-flacso

Instalada el 01/11/2026 en `https://ia.flacso.edu.uy` mediante el alias SSH `servidor-flacso`.
Es el backend/API: no incluye una interfaz web de chat para visitantes.

## Ubicación y versión

- Directorio: `/srv/apps/flacso-asistente-ia`.
- Release instalada: `20261101T185448Z-29094e9c`.
- `current` apunta a `releases/20261101T185448Z-29094e9c`.
- SHA256 del paquete: `29094e9c390d0f70d522034811dc966b541cecab2c640461b5f0515fa6f0b892`.
- Se empaquetó el árbol de trabajo actual, incluidos los cambios sin commit. No se copiaron
  `.env`, `.git`, historiales privados ni el ZIP de Instagram.
- Manifest: `/srv/apps/flacso-asistente-ia/deployment.json`.

## Servicio y base

Compose de producción: `deploy/compose.production.yml` en ese directorio del servidor.
Dos contenedores separados: `flacso-asistente-ia-api-1` y `flacso-asistente-ia-db-1`.
La API escucha únicamente en `127.0.0.1:8015`; PostgreSQL 17 no publica un puerto al host y usa
el volumen `flacso-asistente-ia_pgdata`. Ambos tienen `restart: unless-stopped`.

La imagen usa Python 3.13 y un solo worker. Límites de recursos: API 512 MiB/1 CPU;
PostgreSQL 256 MiB/0,5 CPU. Se rotan los logs de contenedores.

La configuración privada está en `/srv/apps/flacso-asistente-ia/.env`, modo 600, con clave
de PostgreSQL generada en el servidor. En la instalación inicial del 01/11/2026 no contenía todavía
clave de Gemini ni credenciales de Meta, y el Compose de esa instalación forzaba Instagram,
Messenger, envíos y registro institucional apagados.

En la versión actual de `deploy/compose.production.yml`, esos bloqueos de Meta ya no están en
`environment:`; en su lugar, el servicio `api` fija explícitamente:

- `RATE_LIMIT_ENABLED: "true"`
- `RETENTION_EXPIRATION_ENABLED: "true"`
- `RETENTION_PURGE_ENABLED: "true"`

Al desplegar este archivo, esos overrides de `environment:` prevalecen sobre `.env` para los tres
interruptores (salvo un ajuste posterior guardado desde `/admin/configuracion` en
`configuracion_panel`) y activan límites de frecuencia, expiración lógica al cargar sesiones y purga
periódica de `sesiones` con los valores de `.env` o los defaults del código. **Los plazos de
retención y límites siguen pendientes de aprobación institucional**, y la purga periódica de
`sesiones` no equivale a una política aprobada para las bandejas y tablas de Meta.

## Apache / ISPConfig

El virtual host existente de `ia.flacso.edu.uy` conserva su certificado y deriva a loopback:8015.
Las directivas se guardaron en el campo `apache_directives` del sitio 23 de ISPConfig y en su
vhost efectivo. Se preserva `/.well-known/acme-challenge/` para la renovación del certificado,
se redirige HTTP a HTTPS y se desactiva el access log de este sitio para no registrar el verify token.

Apache descarta el `X-Forwarded-For` entrante con `mod_headers` antes de que `mod_proxy`
agregue la IP de origen. Uvicorn usa esa IP para el límite de intentos de inicio de sesión
y acepta encabezados de proxy de pares en `172.16.0.0/12`, `192.168.0.0/16` y `127.0.0.1`.
Verificá que la puerta de enlace del puente de Docker esté dentro de los rangos indicados. Si usás otra red, ajustá
`--forwarded-allow-ips` al CIDR correspondiente. Mantené el puerto publicado en loopback.

Backup previo: `/srv/apps/flacso-asistente-ia/backups/20261101T185703Z/`, con el vhost anterior y
el valor anterior del campo de ISPConfig. No se modificaron certificados ni la configuración de
los otros sitios.

## Comprobaciones realizadas

- Suite local: **324 passed in 14.26s**.
- Suite dentro de un contenedor temporal de la imagen construida en el servidor: **324 passed in 6.70s**.
  Sin variables/secretos de producción y con los tests y `.env.example` montados como solo lectura.
- PostgreSQL accesible; creación de tablas de sesión y bandejas; cola vacía.
- API y base saludables; reinicio explícito de la API y salud pública posterior correctos.
- Configuración Apache: `Syntax OK`; recarga gradual.
- `/` y `/health`: 200 por HTTPS; HTTP redirige con 308.
- `/ready`: 503 con «Integración desactivada», deliberado hasta configurar el canal.
- Webhook Instagram: 404 con «Canal no habilitado», sin invocar chat ni enviar nada.
- Sitio institucional y bot anterior: HTTP 200 después del despliegue.

## Operación

Entrar con `ssh servidor-flacso` y ejecutar desde `/srv/apps/flacso-asistente-ia`:

```sh
# Despliegue de una nueva versión (actualiza RELEASE_ID, el enlace current y verifica salud)
sh deploy/deploy.sh <RELEASE_ID>

# Monitoreo y control del servicio
docker compose --env-file .env -f deploy/compose.production.yml ps
docker compose --env-file .env -f deploy/compose.production.yml restart api
docker compose --env-file .env -f deploy/compose.production.yml logs --tail=100 api
docker compose --env-file .env -f deploy/compose.production.yml exec -T api asistente-meta estado
```

No usar `down -v`: eliminaría los datos de PostgreSQL. Los logs de construcción están en `logs/`.
El script verifica que la versión exista en `releases/`, toma el mismo candado exclusivo
`.env.lock` que `asistente-config` y respalda `.env`. Confirma el despliegue con el contenedor
saludable, `/health` por HTTPS y HTTP 200 en `/ready`. También acepta HTTP 503 con el detalle
«Integración desactivada.» si `META_INSTAGRAM_ENABLED` y `META_MESSENGER_ENABLED` están
desactivadas en el entorno del contenedor. Ambas valen `false` si se omiten. El script borra
el respaldo si el despliegue se confirma. Si se agotan los reintentos, restaura `.env`, `current`
y la API anterior antes de liberar el candado.

Después de modificar configuración, usar `up -d --force-recreate api` con los mismos parámetros
de Compose; `restart` por sí solo no vuelve a cargar el archivo de entorno.
La política de backups periódicos de la base no se automatizó en esta instalación.

Para revertir solo el proxy, restaurar el vhost del backup y el valor anterior de
`apache_directives` del sitio 23, validar con `apache2ctl configtest` y recargar Apache.
Detener estos contenedores no requiere detener ni modificar los de otros proyectos.

Antes de habilitar conversaciones reales: configurar proveedor, cuentas/login, permisos y
suscripciones de Meta, revisar retención/cuotas y validar con cuentas de prueba. Ver
`docs/meta-mensajes-privados.md`. No se migraron webhooks del bot anterior ni se enviaron DMs,
correos o registros reales durante la instalación.
