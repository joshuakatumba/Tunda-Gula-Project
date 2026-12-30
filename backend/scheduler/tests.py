from datetime import datetime, time
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase

from scheduler.jobs import JOBS
from scheduler.models import JobRun
from scheduler.runner import due, run

KLA = ZoneInfo("Africa/Kampala")


def at(h, m, day=30):
    return datetime(2026, 12, day, h, m, tzinfo=KLA)


class ScheduleRules(TestCase):
    """S1: a job is due ⇔ its time today has passed ∧ it has no scheduled run today.
    S2: a manual run does not use up the day's scheduled run.
    S3: a failed run is not retried the same day, and a missed day is not run twice."""

    def test_s1_due_only_after_its_time(self):
        self.assertEqual(due(at=at(0, 10)), [])
        self.assertEqual(due(at=at(5, 10)), ["train_recommendations", "import_prices"])
        self.assertEqual(due(at=at(23, 0)), [j[0] for j in JOBS])

    def test_s1_s3_runs_once_a_day_even_if_it_failed(self):
        JobRun.objects.create(name="import_prices", day=at(5, 0).date(), ok=False)
        self.assertNotIn("import_prices", due(at=at(9, 0)))
        self.assertIn("import_prices", due(at=at(9, 0, day=31)))

    def test_s2_manual_run_keeps_the_nightly_one(self):
        JobRun.objects.create(name="import_prices", day=at(5, 0).date(), ok=True, manual=True)
        self.assertIn("import_prices", due(at=at(9, 0)))

    def test_run_records_success_and_failure(self):
        ok = mock.Mock(returncode=0, stdout="done", stderr="")
        with mock.patch("scheduler.runner.subprocess.run", return_value=ok):
            r = run("import_prices")
        self.assertTrue(r.ok)
        self.assertEqual(r.output, "done")
        bad = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch("scheduler.runner.subprocess.run", return_value=bad):
            r = run("import_prices", manual=True)
        self.assertFalse(r.ok)
        self.assertIsNotNone(r.finished_at)

    def test_times_are_in_order_and_alerts_come_after_prices(self):
        when = {n: w for n, _, w, _ in JOBS}
        self.assertLess(when["import_prices"], when["send_daily_price_alerts"])
        self.assertLess(when["fetch_market_prices"], when["send_daily_price_alerts"])
        self.assertTrue(all(isinstance(w, time) for w in when.values()))
