import json
from pathlib import Path

from django.core.management.base import BaseCommand

from vici.local_model import messages_for
from vici.models import Phrase, TranslationCorrection, in_holdout


class Command(BaseCommand):
    help = (
        "Write approved translation corrections as chat-format JSONL for fine-tuning an open model. "
        "The one-in-five held back for vici_evaluate is never exported. Corrections of Claude's translations are "
        "left out unless --include-claude is given; check Anthropic's terms before using it. --include-sunbird adds Sunbird's translations of the app's own "
        "wording, which nobody has reviewed; confirm with Sunbird AI that its output may be used for training."
    )

    def add_arguments(self, parser):
        parser.add_argument("output", type=Path, help="File to write, e.g. train.jsonl")
        parser.add_argument("--include-claude", action="store_true")
        parser.add_argument("--include-sunbird", action="store_true")

    def handle(self, *args, output, include_claude, include_sunbird, **options):
        qs = TranslationCorrection.objects.filter(status=TranslationCorrection.Status.APPROVED).order_by("id")
        if not include_claude:
            qs = qs.exclude(engine="claude")
        # The newest approved correction of a text replaces older ones.
        latest = {(c.source_key, c.target): c for c in qs}
        rows = [c for c in latest.values() if not c.is_holdout]
        pairs = [(c.source_text, c.target, c.corrected_text) for c in rows]
        if include_sunbird:
            # Reviewed wording wins, and nothing held back for testing may leak in here.
            reviewed = set(TranslationCorrection.objects.values_list("source_key", "target"))
            phrases = Phrase.objects.filter(engine="sunbird", is_interface=True).order_by("id")
            pairs += [(p.source_text, p.target, p.text) for p in phrases
                      if (p.source_key, p.target) not in reviewed and not in_holdout(p.source_key)]
        with output.open("w", encoding="utf-8") as f:
            for source, target, text in pairs:
                messages = messages_for(source, target) + [{"role": "assistant", "content": text}]
                f.write(json.dumps({"messages": messages}, ensure_ascii=False) + "\n")
        self.stdout.write(f"{len(pairs)} training examples written to {output}; {len(latest) - len(rows)} held back for testing.")
