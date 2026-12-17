import json
from pathlib import Path

from django.core.management.base import BaseCommand

from vici.local_model import messages_for
from vici.models import TranslationCorrection


class Command(BaseCommand):
    help = (
        "Write approved translation corrections as chat-format JSONL for fine-tuning an open model. "
        "The one-in-five held back for vici_evaluate is never exported. Corrections of Claude's translations are "
        "left out unless --include-claude is given; check Anthropic's terms before using it."
    )

    def add_arguments(self, parser):
        parser.add_argument("output", type=Path, help="File to write, e.g. train.jsonl")
        parser.add_argument("--include-claude", action="store_true")

    def handle(self, *args, output, include_claude, **options):
        qs = TranslationCorrection.objects.filter(status=TranslationCorrection.Status.APPROVED).order_by("id")
        if not include_claude:
            qs = qs.exclude(engine="claude")
        # The newest approved correction of a text replaces older ones.
        latest = {(c.source_key, c.target): c for c in qs}
        rows = [c for c in latest.values() if not c.is_holdout]
        with output.open("w", encoding="utf-8") as f:
            for c in rows:
                messages = messages_for(c.source_text, c.target) + [{"role": "assistant", "content": c.corrected_text}]
                f.write(json.dumps({"messages": messages}, ensure_ascii=False) + "\n")
        self.stdout.write(f"{len(rows)} training examples written to {output}; {len(latest) - len(rows)} held back for testing.")
