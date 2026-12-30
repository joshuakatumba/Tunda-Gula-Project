"""
python manage.py import_price_sheet prices.csv

Our own price sheet. The first line names the columns:
    crop, price, unit, district, region, market, date, estimate
crop and price are needed, and a district or a region. date defaults to today.
"""

from django.core.management.base import BaseCommand, CommandError

from market_data.importers import parse_sheet, save_rows


class Command(BaseCommand):
    help = "Import a TundaGula price spreadsheet (CSV) into regional prices."

    def add_arguments(self, parser):
        parser.add_argument("path")

    def handle(self, *args, path, **kw):
        try:
            with open(path, encoding="utf-8-sig") as f:
                text = f.read()
        except OSError as e:
            raise CommandError(f"Could not open {path}: {e.strerror}")
        rows, errors = parse_sheet(text)
        for e in errors:
            self.stderr.write(e)
        made, changed = save_rows(rows)
        self.stdout.write(self.style.SUCCESS(f"{made} new, {changed} updated, {len(errors)} lines skipped."))
