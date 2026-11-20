#!/bin/sh
set -eu

if [ $# -lt 1 ] || [ -z "$1" ]; then
  echo "Uso: $0 <RELEASE_ID>" >&2
  exit 1
fi
RELEASE_ID="$1"
case "$RELEASE_ID" in *[!A-Za-z0-9._-]*) echo "RELEASE_ID inválido" >&2; exit 1;; esac

cd /srv/apps/flacso-asistente-ia
old=$(readlink current)
[ "$(grep -c '^RELEASE_ID=' .env)" -eq 1 ]
backup=".env.bak-pre-$(date +%Y%m%d)"
cp -p .env "$backup"
rollback() {
  cp -p "$backup" .env
  ln -sfn "$old" current
  docker compose --env-file .env -f deploy/compose.production.yml up -d --no-deps api
}
trap 'rollback' EXIT
sed -i "s/^RELEASE_ID=.*/RELEASE_ID=$RELEASE_ID/" .env
ln -sfn "/srv/apps/flacso-asistente-ia/releases/$RELEASE_ID" current
docker compose --env-file .env -f deploy/compose.production.yml up -d --no-deps api
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
  status=$(docker inspect --format '{{.State.Health.Status}}' flacso-asistente-ia-api-1 2>/dev/null || true)
  if [ "$status" = healthy ] && curl -fsS -o /dev/null https://ia.flacso.edu.uy/health; then
    trap - EXIT
    echo 'API saludable y control HTTPS correcto'
    exit 0
  fi
  sleep 4
done
echo 'La API no alcanzó estado saludable; se restaura la versión anterior' >&2
exit 1
