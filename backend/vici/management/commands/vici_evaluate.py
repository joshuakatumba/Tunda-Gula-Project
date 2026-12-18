from django.core.management.base import BaseCommand, CommandError

from vici import agent, local_model, sunbird
from vici.learning import chrf
from vici.models import TranslationCorrection


def translator(name):
    if name == "sunbird":
        return sunbird.translate
    if name == "claude":
        return lambda text, target: agent.translate([text], target)[0]
    if name == "local" or name.startswith("local:"):
        model = name.partition(":")[2] or None
        return lambda text, target: local_model.translate(text, target, model=model)
    raise CommandError(f"Unknown engine {name}. Use sunbird, claude, local or local:<model>.")


class Command(BaseCommand):
    help = (
        "Compare a newly trained model with the one in use, on approved corrections neither was trained on. "
        "Fails unless the candidate is better overall and no worse in any language. "
        "Example: vici_evaluate local:tundagula-v2 sunbird"
    )

    def add_arguments(self, parser):
        parser.add_argument("candidate")
        parser.add_argument("current")
        parser.add_argument("--margin", type=float, default=1.0, help="chrF points the candidate must gain")
        parser.add_argument("--min-examples", type=int, default=100, help="Refuse to judge on fewer examples")

    def handle(self, *args, candidate, current, margin, min_examples, **options):
        engines = {name: translator(name) for name in (candidate, current)}
        approved = TranslationCorrection.objects.filter(status=TranslationCorrection.Status.APPROVED).order_by("id")
        rows = [c for c in {(c.source_key, c.target): c for c in approved}.values() if c.is_holdout]
        if len(rows) < min_examples:
            raise CommandError(f"Only {len(rows)} held-back examples; {min_examples} are needed for a fair comparison.")

        outputs = {}
        for name, run in engines.items():
            try:
                outputs[name] = [run(c.source_text, c.target) for c in rows]
            except (sunbird.SunbirdUnavailable, local_model.LocalModelUnavailable, agent.ViciUnavailable) as exc:
                raise CommandError(f"{name} stopped answering, so nothing was decided: {exc}") from exc

        def score(name, target=None):
            pairs = [(o, c.corrected_text) for o, c in zip(outputs[name], rows) if target in (None, c.target)]
            return chrf(*zip(*pairs))

        worse = []
        for target in sorted({c.target for c in rows}):
            new, old = score(candidate, target), score(current, target)
            self.stdout.write(f"{target}: {candidate} {new:.1f}, {current} {old:.1f}")
            if new < old:
                worse.append(target)
        new, old = score(candidate), score(current)
        self.stdout.write(f"all ({len(rows)} examples): {candidate} {new:.1f}, {current} {old:.1f}")
        if worse or new < old + margin:
            raise CommandError(f"Keep {current}. The candidate did not improve enough" + (f" and is worse in {', '.join(worse)}." if worse else "."))
        self.stdout.write(self.style.SUCCESS(f"{candidate} is better. Set VICI_LOCAL_MODEL to switch to it."))
