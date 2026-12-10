#!/usr/bin/env bash
# Runs on the EC2 host (via SSM Run Command from cd.yml, or by hand over Session Manager).
# Updates the checkout to origin/main, loads the settings and secrets from SSM Parameter Store,
# builds the images, migrates every schema, starts the stack and checks that it answers.
# The old containers keep running until the build and the migrations have succeeded.
# Secrets are never echoed: no `set -x`, and parameter values are only exported.
set -euo pipefail

APP_DIR=${APP_DIR:-/opt/dish-finder}
HEALTH_TIMEOUT_SECONDS=${HEALTH_TIMEOUT_SECONDS:-120}
cd "$APP_DIR"

git fetch --quiet origin main
git checkout --quiet main
git reset --hard --quiet origin/main

# Every parameter under /dish-finder/ becomes an environment variable named after the last part
# of its path (/dish-finder/DATABASE_URL -> DATABASE_URL); docker compose reads them from here.
params=$(aws ssm get-parameters-by-path --path /dish-finder/ --with-decryption \
  --query 'Parameters[].[Name,Value]' --output text)
while IFS=$'\t' read -r name value; do
  [ -n "$name" ] || continue
  export "${name##*/}=$value"
done <<<"$params"
unset params

COMPOSE=(docker compose -f infra/docker-compose.yml -f infra/docker-compose.aws.yml)

"${COMPOSE[@]}" build

for service in catalog profile recommender; do
  "${COMPOSE[@]}" run --rm --no-deps "$service" alembic upgrade head
done

"${COMPOSE[@]}" up -d --remove-orphans

deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))
for path in /healthz /api/catalog/health /api/profile/health /api/recommender/health; do
  until curl -fsS -o /dev/null "http://localhost:3000$path"; do
    if ((SECONDS >= deadline)); then
      echo "health check failed: $path" >&2
      exit 1
    fi
    sleep 2
  done
done

"${COMPOSE[@]}" ps
echo "deploy ok"
