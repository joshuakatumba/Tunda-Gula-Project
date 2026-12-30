import subprocess
import sys
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from .jobs import BY_NAME, JOBS
from .models import JobRun

TAIL = 4000  # characters of output kept per run


def now_local():
    return timezone.localtime()


def due(today=None, at=None):
    """Names of jobs whose time has come today and that have not run (or started) today."""
    at = at or now_local()
    today = today or at.date()
    ran = set(JobRun.objects.filter(day=today, manual=False).values_list("name", flat=True))
    return [name for name, _, when, _ in JOBS if at.time() >= when and name not in ran]


def run(name, manual=False, day=None):
    """Run one job in its own process, so a crash or a hang cannot stop the scheduler."""
    _, args, _, limit = BY_NAME[name]
    record = JobRun.objects.create(name=name, day=day or now_local().date(), manual=manual)
    cmd = [sys.executable, str(settings.BASE_DIR / "manage.py"), *args]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=limit, cwd=settings.BASE_DIR)
        record.ok = done.returncode == 0
        text = (done.stdout or "") + (done.stderr or "")
    except subprocess.TimeoutExpired as e:
        record.ok = False
        text = f"Stopped after {limit} seconds.\n" + (e.stdout or b"").decode(errors="replace")[-TAIL:]
    record.output = text[-TAIL:]
    record.finished_at = timezone.now()
    record.save(update_fields=["ok", "output", "finished_at"])
    return record
