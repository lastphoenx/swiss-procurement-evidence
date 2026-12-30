#!/bin/sh
# Erst die Datenbank auf den Stand bringen, dann den Dienst starten.
set -eu
if [ -z "${SPE_DATABASE_URL:-}" ]; then
  [ -r /run/secrets/db_password ] || { echo "Datenbank-Passwort nicht lesbar (.secrets/db.password, docs/BETRIEB.md)."; exit 1; }
  export SPE_DATABASE_URL="postgresql+psycopg://spe:$(cat /run/secrets/db_password)@db:5432/spe"
fi
alembic upgrade head
exec uvicorn swiss_procurement_evidence.server:app --host 0.0.0.0 --port 8100
