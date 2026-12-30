"""
python manage.py import_prices                      # every source, last 120 days
python manage.py import_prices --source wfp --days 365
python manage.py import_prices --source wfp --file wfp_food_prices_uga.csv   # offline, from a saved file

Run it on a schedule (once a day is plenty; the sources change monthly), for example cron:
    0 5 * * *  cd /app && python manage.py import_prices
A source that cannot be reached is skipped with a one-line note; the others still import.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from market_data.importers import ADAPTERS, SourceUnavailable, save_rows


class Command(BaseCommand):
    help = "Import free public Uganda food prices (WFP/HDX, World Bank, FEWS NET, FAO) into regional prices."

    def add_arguments(self, parser):
        parser.add_argument("--source", default="all", help=f"all, or a comma list of: {', '.join(ADAPTERS)}")
        parser.add_argument("--days", type=int, default=120, help="Only prices newer than this many days")
        parser.add_argument("--file", help="Read a saved CSV instead of downloading (wfp or worldbank only)")
        parser.add_argument("--dry-run", action="store_true", help="Count rows but save nothing")

    def handle(self, *args, source, days, file, dry_run, **kw):
        names = list(ADAPTERS) if source == "all" else [s.strip() for s in source.split(",") if s.strip()]
        unknown = [n for n in names if n not in ADAPTERS]
        if unknown:
            raise CommandError(f"Unknown source: {', '.join(unknown)}")
        if file and (len(names) != 1 or names[0] not in ("wfp", "worldbank")):
            raise CommandError("--file works with exactly one of: wfp, worldbank")
        since = timezone.localdate() - timedelta(days=max(1, days))
        total = 0
        for name in names:
            try:
                rows = list(ADAPTERS[name](since, path=file) if file else ADAPTERS[name](since))
            except SourceUnavailable as e:
                self.stderr.write(f"{name}: skipped ({e}).")
                continue
            except (OSError, ValueError, KeyError) as e:
                self.stderr.write(f"{name}: skipped, could not read the data ({type(e).__name__}).")
                continue
            if dry_run:
                self.stdout.write(f"{name}: {len(rows)} prices found (dry run, nothing saved).")
                continue
            made, changed = save_rows(rows)
            total += made + changed
            self.stdout.write(self.style.SUCCESS(f"{name}: {made} new, {changed} updated."))
        if total:
            try:
                from public_site.caching import clear_cached_pages
                clear_cached_pages()
            except Exception:  # the cache is a nicety; an import never fails because of it
                pass
        self.stdout.write(f"Done: {total} prices saved.")
