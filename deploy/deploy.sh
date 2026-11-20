#!/bin/sh
set -eu

if [ $# -lt 1 ] || [ -z "$1" ]; then
  echo "Uso: $0 <RELEASE_ID>" >&2
  exit 1
fi
RELEASE_ID="$1"
case "$RELEASE_ID" in .|..|*[!A-Za-z0-9._-]*) echo "RELEASE_ID inválido" >&2; exit 1;; esac

cd /srv/apps/flacso-asistente-ia
[ -d "releases/$RELEASE_ID" ] || { echo 'La versión indicada no existe' >&2; exit 1; }
# asistente-config usa creación exclusiva, sin flock.
if ! (umask 077; set -C; : > .env.lock) 2>/dev/null; then
  echo 'No se pudo tomar .env.lock. Verificá si hay un despliegue o un cambio de configuración en curso.' >&2
  exit 1
fi
liberar_candado() { rm -f .env.lock; }
trap liberar_candado EXIT
trap 'exit 1' HUP INT TERM
old=$(readlink current)
[ "$(grep -c '^RELEASE_ID=' .env)" -eq 1 ]
backup=".env.bak-$(date +%Y%m%dT%H%M%S)-$$"
cp -p .env "$backup"
rollback() {
  cp -p "$backup" .env &&
  ln -sfn "$old" current &&
  docker compose --env-file .env -f deploy/compose.production.yml up -d --no-deps api
}
trap 'rollback || echo "Falló la restauración" >&2; liberar_candado' EXIT
sed -i "s/^RELEASE_ID=.*/RELEASE_ID=$RELEASE_ID/" .env
ln -sfn "/srv/apps/flacso-asistente-ia/releases/$RELEASE_ID" current
docker compose --env-file .env -f deploy/compose.production.yml up -d --no-deps api
verificar_ready() {
  respuesta=$(curl -sS --max-time 10 -w '\n%{http_code}' https://ia.flacso.edu.uy/ready) || return 1
  case "$respuesta" in
    *'
200') return 0 ;;
    '{"detail":"Integración desactivada."}
503')
      docker compose --env-file .env -f deploy/compose.production.yml exec -T api python -c '
import os
from pydantic import TypeAdapter

booleano = TypeAdapter(bool)
canales = ("META_INSTAGRAM_ENABLED", "META_MESSENGER_ENABLED")
raise SystemExit(any(booleano.validate_python(os.environ.get(canal, "false")) for canal in canales))
'
      ;;
    *) return 1 ;;
  esac
}
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
  status=$(docker inspect --format '{{.State.Health.Status}}' flacso-asistente-ia-api-1 2>/dev/null || true)
  if [ "$status" = healthy ] &&
    curl -fsS --max-time 10 -o /dev/null https://ia.flacso.edu.uy/health &&
    verificar_ready; then
    trap liberar_candado EXIT
    rm -f "$backup"
    echo 'API saludable y control HTTPS correcto'
    exit 0
  fi
  sleep 4
done
echo 'Falló el control de salud o disponibilidad; se restaura la versión anterior' >&2
exit 1
