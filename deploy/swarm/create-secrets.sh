#!/bin/sh
# Creates the secrets that stack.yaml uses. Run once, on a Swarm manager.
set -eu

if docker secret inspect kairo_jwt_secret >/dev/null 2>&1; then
  echo "The secrets already exist; nothing was changed." >&2
  exit 1
fi

random() { openssl rand -hex "$1"; }
create() { printf '%s' "$2" | docker secret create "kairo_$1" - >/dev/null; }

admin_password="$(random 9)"
postgres_password="$(random 24)"

create admin_password "$admin_password"
create internal_secret "$(random 32)"
create postgres_password "$postgres_password"
create database_url "postgresql://kairo:$postgres_password@postgres:5432/kairo"
create s3_access_key "$(random 10)"
create s3_secret_key "$(random 24)"
create jwt_secret "$(random 32)"

echo "Sign in as 'admin' with this password. Docker will not show it again:"
echo "$admin_password"
