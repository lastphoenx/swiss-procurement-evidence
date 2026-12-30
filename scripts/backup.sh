#!/usr/bin/env bash
# Sichert Datenbank und verschlüsselte Ablage nach backups/ (ignoriert, nie ins Git). Auf der Maschine im Repo-Ordner ausführen.
# Der Hauptschlüssel (.secrets/master.key) gehört getrennt davon in die Sicherung: ohne ihn sind beide Dateien wertlos.
set -euo pipefail
cd "$(dirname "$0")/.."
stamp=$(date +%Y%m%d-%H%M%S)
mkdir -p backups
dump="backups/spe-db-$stamp.sql.gz"
docker compose exec -T db pg_dump -U spe -d spe --no-owner | gzip > "$dump"
[ "$(gzip -dc "$dump" | wc -c)" -gt 1000 ] || { echo "Datenbank-Sicherung ist leer, abgebrochen"; rm -f "$PWD/$dump"; exit 1; }
tar -czf "backups/spe-data-$stamp.tar.gz" data
echo "Gesichert: $dump und backups/spe-data-$stamp.tar.gz"
