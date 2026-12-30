#!/usr/bin/env bash
# Run one nightly job now, or see the jobs and their last run.
#   scripts/run_job.sh                      # list the jobs and their last run
#   scripts/run_job.sh import_prices        # run one now
# Jobs: train_recommendations, import_prices, fetch_market_prices, send_daily_price_alerts
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE=(docker compose)
[ -f docker-compose.prod.yml ] && [ "${TG_ENV:-}" = "prod" ] && COMPOSE+=(-f docker-compose.yml -f docker-compose.prod.yml)
if [ $# -eq 0 ]; then
  "${COMPOSE[@]}" exec -T scheduler python manage.py run_schedule --list
else
  "${COMPOSE[@]}" exec -T scheduler python manage.py run_schedule --job "$1"
fi
