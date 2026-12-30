#!/usr/bin/env bash
# Update the running server to the newest code, safely.
#   scripts/update_server.sh            # on the server, branch main (production)
#   TG_BRANCH=b2b scripts/update_server.sh   # another branch (e.g. a test server)
# Steps: back up the database, pull, rebuild and restart, wait for the API, show the jobs.
# Stops at the first step that fails, so a failed backup means nothing is changed.
set -euo pipefail
cd "$(dirname "$0")/.."
BRANCH="${TG_BRANCH:-main}"
COMPOSE=(docker compose)
[ -f docker-compose.prod.yml ] && [ "$BRANCH" = "main" ] && COMPOSE+=(-f docker-compose.yml -f docker-compose.prod.yml)

echo "1/5 Backing up the database"
bash scripts/backup_db.sh

echo "2/5 Getting the newest code ($BRANCH)"
git fetch origin "$BRANCH"
git checkout "$BRANCH"
git pull --ff-only origin "$BRANCH"

echo "3/5 Rebuilding and restarting (migrations run on start)"
"${COMPOSE[@]}" up --build -d --remove-orphans

echo "4/5 Waiting for the API"
for i in $(seq 1 60); do
  if "${COMPOSE[@]}" exec -T backend python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/public/features/', timeout=3)" >/dev/null 2>&1; then
    echo "API is up"; break
  fi
  [ "$i" -eq 60 ] && { echo "API did not come up in 5 minutes. Check: ${COMPOSE[*]} logs backend" >&2; exit 1; }
  sleep 5
done

echo "5/5 Nightly jobs"
"${COMPOSE[@]}" exec -T scheduler python manage.py run_schedule --list || echo "Scheduler not answering yet; check: ${COMPOSE[*]} logs scheduler"
docker image prune -f >/dev/null
echo "Update finished."
