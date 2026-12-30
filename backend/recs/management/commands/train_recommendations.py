"""
Nightly: learn new weights for "For you" and let the referee decide whether they go live.

    python manage.py train_recommendations            # store the run; promote only if it wins
    python manage.py train_recommendations --dry-run  # show what would happen, store nothing

Cron (server time, after midnight in Kampala):
    30 0 * * * cd /app && python manage.py train_recommendations >> /var/log/tg-recs.log 2>&1
"""

from django.core.management.base import BaseCommand

from recs.train import HOLDOUT_DAYS, retrain


class Command(BaseCommand):
    help = "Retrain the For you ranking. A new version replaces the live one only if it scores better."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Work it out but store nothing")
        parser.add_argument("--holdout-days", type=int, default=HOLDOUT_DAYS,
                            help="Days of the most recent behaviour held back to judge versions")

    def handle(self, *args, dry_run=False, holdout_days=HOLDOUT_DAYS, **options):
        version = retrain(dry_run=dry_run, holdout_days=max(1, min(holdout_days, 60)))
        for c in version.details.get("candidates", []):
            self.stdout.write(f"  {c['name']:<10} hit rate {c['hit_rate']:.1%}  {c['weights']}")
        self.stdout.write(f"  live       hit rate {version.live_score or 0:.1%}  ({version.holdout_people} people)")
        self.stdout.write(("[dry run] " if dry_run else "") + version.verdict)
