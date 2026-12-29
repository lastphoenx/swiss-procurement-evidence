#!/bin/sh
# Erst die Datenbank auf den Stand bringen, dann den Dienst starten.
set -eu
alembic upgrade head
exec uvicorn swiss_procurement_evidence.server:app --host 0.0.0.0 --port 8100
