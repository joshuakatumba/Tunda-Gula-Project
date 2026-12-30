# Nightly jobs and updates

## What runs by itself

The `scheduler` service (in `docker-compose.yml`) starts with everything else and runs these jobs every day, Kampala time:

| Time | Job | What it does |
|---|---|---|
| 00:30 | `train_recommendations` | Retrains "For you". A new version only goes live if it does better on the last 7 days |
| 05:00 | `import_prices` | Pulls regional prices from WFP, World Bank, FEWS NET and FAO |
| 05:40 | `fetch_market_prices` | Updates the reference prices and price history |
| 06:00 | `send_daily_price_alerts` | Price-move alerts for Premium users, then the daily price SMS |

Rules:
- Each job runs at most once a day, at or after its time.
- If the server was down at that time (a deploy or a restart), the job runs as soon as it is back, on the same day only.
- A failed job is not retried that day. Its output is kept.

Every run is saved in **Django admin → Nightly jobs → Job runs**, with what it printed.

To change a time or add a job, edit `backend/scheduler/jobs.py`.

## Commands

```bash
scripts/run_job.sh                    # the jobs and their last run
scripts/run_job.sh import_prices      # run one now
docker compose logs -f scheduler      # watch the scheduler
```

On the production server, put `TG_ENV=prod` in front of `scripts/run_job.sh` so it uses the production compose file.

## Updating the server

```bash
scripts/update_server.sh                  # main: back up, pull, rebuild, wait for the API, show the jobs
TG_BRANCH=b2b scripts/update_server.sh    # a test server on another branch
```

The GitHub deploy (push to `main`) also backs up the database first.

## Backups

```bash
scripts/backup_db.sh                  # writes ~/tundagula-backups/tundagula-<date>.sql.gz
```

- It keeps the newest 14 copies. Set `TG_BACKUP_KEEP` to change that.
- Backups stay on the server, outside the code folder, and are never committed.

To restore a backup:

```bash
gunzip -c ~/tundagula-backups/FILE.sql.gz | docker exec -i tundagula_db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```
