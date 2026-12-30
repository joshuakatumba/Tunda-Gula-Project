"""
python manage.py run_schedule            # keep running; start each nightly job when its time comes
python manage.py run_schedule --once     # run whatever is due now, then stop (for cron)
python manage.py run_schedule --job import_prices   # run one job now, whatever the time
python manage.py run_schedule --list     # the jobs, their times and their last run

The `scheduler` service in docker-compose.yml runs the first form. Times are Kampala time.
"""

import signal
import time as clock

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from django.utils import timezone

from scheduler.jobs import BY_NAME, JOBS
from scheduler.models import JobRun
from scheduler.runner import due, now_local, run

TICK = 60  # seconds between checks


class Command(BaseCommand):
    help = "Run the nightly jobs (prices, price alerts, For you training) on time."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run what is due now, then stop")
        parser.add_argument("--job", choices=sorted(BY_NAME), help="Run this job now")
        parser.add_argument("--list", action="store_true", help="Show the jobs and their last run")

    def handle(self, *args, once=False, job=None, list=False, **kw):
        if list:
            return self.show()
        if job:
            r = run(job, manual=True)
            self.report(r)
            if not r.ok:
                raise CommandError(f"{job} failed")
            return
        stop = {"now": False}
        signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
        self.stdout.write(f"Scheduler started at {now_local():%Y-%m-%d %H:%M} (Kampala). Jobs: "
                          + ", ".join(f"{n} {w:%H:%M}" for n, _, w, _ in JOBS))
        while not stop["now"]:
            close_old_connections()
            try:
                for name in due():
                    self.stdout.write(f"{now_local():%H:%M} starting {name}")
                    self.report(run(name))
            except Exception as e:  # the database may be restarting; try again next tick
                self.stderr.write(f"{now_local():%H:%M} could not check the jobs: {type(e).__name__}: {e}")
            if once:
                return
            for _ in range(TICK):
                if stop["now"]:
                    break
                clock.sleep(1)
        self.stdout.write("Scheduler stopped.")

    def report(self, r):
        took = (r.finished_at - r.started_at).total_seconds() if r.finished_at else 0
        line = f"{r.name}: {'done' if r.ok else 'FAILED'} in {took:.0f}s"
        self.stdout.write(self.style.SUCCESS(line) if r.ok else self.style.ERROR(line))
        if not r.ok:
            self.stdout.write(r.output[-1500:])

    def show(self):
        for name, args, when, _ in JOBS:
            last = JobRun.objects.filter(name=name).first()
            state = "never ran" if not last else (
                f"last {timezone.localtime(last.started_at):%Y-%m-%d %H:%M} "
                + ("running" if last.ok is None else ("ok" if last.ok else "FAILED")))
            self.stdout.write(f"{when:%H:%M}  {name:<26} {state}")
