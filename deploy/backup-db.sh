#!/bin/sh
# Copia de PostgreSQL con rotación. Ejecutar desde /srv/apps/flacso-asistente-ia (p. ej. por cron diario):
#   17 3 * * * cd /srv/apps/flacso-asistente-ia && sh deploy/backup-db.sh >> logs/backup.log 2>&1
set -eu

DESTINO="${BACKUP_DIR:-backups/db}"
CONSERVAR="${BACKUP_DIAS:-14}"
ARCHIVO="$DESTINO/asistente-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"

umask 077
mkdir -p "$DESTINO"
TEMPORAL=$(mktemp -d "$DESTINO/.asistente-XXXXXXXX")
trap 'rm -f "$TEMPORAL/copia.sql" "$TEMPORAL/copia.sql.gz"; rmdir "$TEMPORAL"' EXIT
trap 'exit 1' HUP INT TERM

docker compose --env-file .env -f deploy/compose.production.yml exec -T db \
  pg_dump -U asistente -d asistente --clean --if-exists > "$TEMPORAL/copia.sql"
if [ ! -s "$TEMPORAL/copia.sql" ]; then
  echo "pg_dump devolvió un respaldo vacío" >&2
  exit 1
fi
gzip -c "$TEMPORAL/copia.sql" > "$TEMPORAL/copia.sql.gz"
gzip -t "$TEMPORAL/copia.sql.gz"
mv "$TEMPORAL/copia.sql.gz" "$ARCHIVO"
find "$DESTINO" -name 'asistente-*.sql.gz' -mtime "+$CONSERVAR" -delete
echo "$(date -u +%FT%TZ) copia $ARCHIVO"
