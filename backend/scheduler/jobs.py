"""
The jobs that keep the platform's numbers fresh, and when they run (Kampala time).

Rules:
- A job runs at most once per day, at or after its time.
- If the scheduler was down at that time (a deploy, a restart), the job runs as soon as it is back,
  but only on the same day. A missed day is not run twice the next day.
- A job that fails is not retried the same day; the failure is kept in JobRun for the admin to see.
"""

from datetime import time

JOBS = [
    # name, manage.py command and arguments, time of day, longest it may take (seconds)
    ("train_recommendations", ["train_recommendations"], time(0, 30), 30 * 60),
    ("import_prices", ["import_prices"], time(5, 0), 60 * 60),
    ("fetch_market_prices", ["fetch_market_prices"], time(5, 40), 15 * 60),
    ("send_daily_price_alerts", ["send_daily_price_alerts"], time(6, 0), 30 * 60),
]

BY_NAME = {j[0]: j for j in JOBS}
