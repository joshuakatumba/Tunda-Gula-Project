from django.core.management.base import BaseCommand, CommandError

from vici import agent, evaluation, local_model, sunbird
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


# Rough price of one live case on Claude Opus 5.5: about 4,000 input tokens (mostly cached) and 400 output.
LIVE_USD_PER_CASE = 0.02


class Command(BaseCommand):
    help = (
        "Score Vici. With no engines: how well it understands the questions in vici/evals/cases.jsonl "
        "(offline and free; --live sends them to Claude and costs money). "
        "With two engines: compare a newly trained translation model with the one in use, on approved "
        "corrections neither was trained on, e.g. vici_evaluate local:tundagula-v2 sunbird"
    )

    def add_arguments(self, parser):
        parser.add_argument("candidate", nargs="?")
        parser.add_argument("current", nargs="?")
        parser.add_argument("--margin", type=float, default=1.0, help="chrF points the candidate must gain")
        parser.add_argument("--min-examples", type=int, default=100, help="Refuse to judge on fewer examples")
        parser.add_argument("--cases", help="Eval file (default vici/evals/cases.jsonl)")
        parser.add_argument("--split", default="all", choices=["all", "train", "test"])
        parser.add_argument("--role", default="owner", help="Score with the tools this role may use")
        parser.add_argument("--baseline", action="store_true", help="Also score the routing used before the word reader")
        parser.add_argument("--worst", type=int, default=10, help="How many failing cases to print")
        parser.add_argument("--min-intent", type=float, default=0.0, help="Fail when intent accuracy is lower")
        parser.add_argument("--live", action="store_true", help="Send the cases to Claude. Costs money.")
        parser.add_argument("--org", help="Organization slug for --live")
        parser.add_argument("--max", type=int, default=20, help="Most cases to send with --live")
        parser.add_argument("--yes", action="store_true", help="Confirm the cost of --live")

    def handle(self, *args, candidate, current, margin, min_examples, **options):
        if not candidate and not current:
            return self.understanding(**options)
        if not (candidate and current):
            raise CommandError("Give two engines to compare translation, or none to score understanding.")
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

    # ── understanding ────────────────────────────────────────────────────────

    def understanding(self, cases=None, split="all", role="owner", baseline=False, worst=10, min_intent=0.0,
                      live=False, org=None, max=20, yes=False, **_):
        rows = evaluation.load(cases, split)
        if not rows:
            raise CommandError("No cases to score.")
        if live:
            return self._live(rows[:max], org, yes, worst)
        allowed = {d["name"] for d in agent.definitions_for(role)}
        now = [evaluation.offline(c, allowed) for c in rows]
        if baseline:
            self._report("before (insight keywords only)", [evaluation.baseline(c, allowed) for c in rows])
        if baseline:
            self._records("records before (parser alone, no card in the chat)", [evaluation.baseline(c, allowed) for c in rows])
        score = self._report("now (word reader)", now)
        for lang, value in evaluation.by_language(now).items():
            self.stdout.write(f"  intent {lang}: {value:.0%}")
        self._records("records now (card in the chat)", now)
        self._worst(evaluation.worst(now, worst))
        if score["intent"] < min_intent:
            raise CommandError(f"Intent accuracy {score['intent']:.0%} is below {min_intent:.0%}.")

    def _report(self, label, results, live_run=False):
        s = evaluation.summary(results, live_run)
        line = f"{label}: {s['cases']} cases, intent {s['intent']:.0%}, tool {s['tool']:.0%}, args {s['args']:.0%}"
        if live_run:
            line += f", short {s['short']:.0%}, facts {s['facts']:.0%}, mean {s['mean_words']:.0f} words"
        self.stdout.write(line)
        for part in ("train", "test"):
            sub = [r for r in results if r.case.get("split", "train") == part]
            if sub and len(sub) < len(results):
                p = evaluation.summary(sub, live_run)
                self.stdout.write(f"  {part}: intent {p['intent']:.0%}, tool {p['tool']:.0%}, args {p['args']:.0%}")
        return s

    def _records(self, label, results):
        s = evaluation.record_summary(results)
        if not s["cases"]:
            return
        fields = ", ".join(f"{k} {s[k]:.0%}" for k in evaluation.RECORD_FIELDS)
        self.stdout.write(f"{label}: {s['cases']} cases, card {s['card']:.0%}, all fields {s['all_fields']:.0%} "
                          f"({fields}); other messages turned into a card: {s['false_cards']}")
        for lang in sorted({r.case.get("lang", "en") for r in results if r.case.get("record")}):
            sub = [r for r in results if r.case.get("record") and r.case.get("lang") == lang]
            self.stdout.write(f"  {lang}: all fields {sum(r.record_ok for r in sub) / len(sub):.0%}")

    def _worst(self, results, live_run=False):
        if results:
            self.stdout.write("Worst cases:")
        for r in results:
            c = r.case
            self.stdout.write(f"  {c['id']} [{c.get('lang')}] {c['text']!r}: wanted {c['intent']} {c.get('args') or ''}, "
                              f"got {r.intent} {r.args or ''} ({', '.join(r.failures(live_run))})")

    def _live(self, rows, slug, yes, worst):
        from organizations.models import OrgMembership

        if not slug:
            raise CommandError("--live needs --org <slug>: the organization whose records Vici looks up.")
        if not agent.is_configured():
            raise CommandError("No Anthropic key on this server.")
        cost = len(rows) * LIVE_USD_PER_CASE
        self.stdout.write(self.style.WARNING(
            f"--live sends {len(rows)} questions to Claude ({agent.settings.VICI_MODEL}): about US${cost:.2f}."))
        if not yes:
            raise CommandError("Add --yes to accept the cost.")
        membership = (OrgMembership.objects.select_related("organization", "user")
                      .filter(organization__slug=slug, role="owner").first())
        if not membership:
            raise CommandError(f"No owner found for {slug}.")
        results = []
        for c in rows:
            try:
                results.append(evaluation.live(c, membership.organization, membership, membership.user))
            except agent.ViciUnavailable as exc:
                raise CommandError(f"Claude stopped answering after {len(results)} cases: {exc}") from exc
        self._report("live", results, live_run=True)
        self._worst(evaluation.worst(results, worst, live_run=True), live_run=True)
