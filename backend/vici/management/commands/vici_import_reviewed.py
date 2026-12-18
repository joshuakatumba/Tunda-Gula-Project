import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from vici.models import TranslationCorrection, redact, text_key


class Command(BaseCommand):
    help = (
        "Load approved.json from translations/review.py, so Vici reuses the reviewed wording. The drafts were written "
        "by Claude, so the rows are marked that way and vici_export leaves them out unless told otherwise."
    )

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)

    def handle(self, *args, path, **options):
        approved = TranslationCorrection.Status.APPROVED
        added = 0
        for row in json.loads(path.read_text(encoding="utf-8")):
            key = text_key(redact(row["source_text"]))
            latest = TranslationCorrection.objects.filter(source_key=key, target=row["target"], status=approved).first()
            if latest and latest.corrected_text == redact(row["corrected_text"]):
                continue
            TranslationCorrection.objects.create(**row, engine="claude", status=approved, reviewed_at=timezone.now())
            added += 1
        self.stdout.write(f"{added} reviewed translations added.")
