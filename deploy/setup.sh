#!/bin/sh
# Writes a .env with new secrets for one of the Compose setups:  sh deploy/setup.sh solo|standard
set -eu

setup="${1:-}"
case "$setup" in
  solo | standard) ;;
  *) echo "Usage: sh deploy/setup.sh solo|standard" >&2; exit 2 ;;
esac

file="$(dirname "$0")/$setup/.env"
if [ -e "$file" ]; then
  echo "$file already exists; nothing was changed." >&2
  exit 1
fi

random() { openssl rand -hex "$1"; }

umask 077
{
  echo "JWT_SECRET=$(random 32)"
  echo "ADMIN_PASSWORD=$(random 9)"
  if [ "$setup" = standard ]; then
    echo "INTERNAL_SECRET=$(random 32)"
    echo "POSTGRES_PASSWORD=$(random 24)"
    echo "# Your domain name, for HTTPS. Leave it out on a home network."
    echo "# KAIRO_ADDRESS=chat.example.org"
    echo "# A folder for people's files, such as a mounted NAS, instead of a Docker volume."
    echo "# FILES_DIR=/mnt/nas/kairo"
  fi
} >"$file"

echo "Wrote $file. Sign in as 'admin' with the ADMIN_PASSWORD in it."
