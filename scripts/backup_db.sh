#!/usr/bin/env bash
# Save a compressed copy of the database before an update.
#   scripts/backup_db.sh                # writes ~/tundagula-backups/tundagula-YYYYmmdd-HHMMSS.sql.gz
# Keeps the newest 14 copies (TG_BACKUP_KEEP to change). Needs the db container running.
# Restore one with:
#   gunzip -c FILE.sql.gz | docker exec -i tundagula_db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
set -euo pipefail
cd "$(dirname "$0")/.."
DIR="${TG_BACKUP_DIR:-$HOME/tundagula-backups}"
KEEP="${TG_BACKUP_KEEP:-14}"
mkdir -p "$DIR"
chmod 700 "$DIR"

if ! docker ps --format '{{.Names}}' | grep -qx tundagula_db; then
  echo "Database container is not running; nothing to back up (first install?)."
  exit 0
fi

FILE="$DIR/tundagula-$(date +%Y%m%d-%H%M%S).sql.gz"
# The user and database names come from inside the container, so no secret is typed here.
docker exec tundagula_db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner' | gzip > "$FILE.part"
if [ "$(gzip -dc "$FILE.part" | head -c 100 | wc -c)" -lt 100 ]; then
  rm -f "$FILE.part"
  echo "Backup came out empty; stopping." >&2
  exit 1
fi
mv "$FILE.part" "$FILE"
chmod 600 "$FILE"
echo "Saved $FILE ($(du -h "$FILE" | cut -f1))"

ls -1t "$DIR"/tundagula-*.sql.gz 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f
