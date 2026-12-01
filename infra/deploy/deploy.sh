#!/usr/bin/env bash
# Runs on the EC2 host (via SSM Run Command from cd.yml). Updates the checkout to origin/main,
# reads secrets from SSM Parameter Store, and rebuilds and restarts the stack.
set -euo pipefail

APP_DIR=/opt/dish-finder
cd "$APP_DIR"

git fetch --quiet origin main
git checkout --quiet main
git reset --hard --quiet origin/main

export POSTGRES_PASSWORD
POSTGRES_PASSWORD=$(aws ssm get-parameter \
  --name /dish-finder/postgres-password --with-decryption \
  --query Parameter.Value --output text)

docker compose -f infra/docker-compose.yml up -d --build --remove-orphans
docker compose -f infra/docker-compose.yml ps
