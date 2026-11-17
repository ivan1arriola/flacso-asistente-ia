#!/bin/sh
set -eu
cd /srv/apps/flacso-asistente-ia
old=$(readlink current)
[ "$(grep -c '^RELEASE_ID=' .env)" -eq 1 ]
cp -p .env .env.bak-pre-20261114-4d591c5
rollback() {
  cp -p .env.bak-pre-20261114-4d591c5 .env
  ln -sfn "$old" current
  docker compose --env-file .env -f deploy/compose.production.yml up -d --no-deps api
}
trap 'rollback' EXIT
sed -i 's/^RELEASE_ID=.*/RELEASE_ID=20261114-4d591c5/' .env
ln -sfn /srv/apps/flacso-asistente-ia/releases/20261114-4d591c5 current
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
echo 'La API no alcanz? estado saludable; se restaura la versi?n anterior' >&2
exit 1
