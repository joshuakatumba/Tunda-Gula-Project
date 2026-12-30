import json
import re
from collections import Counter
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from vici import understand
from vici.models import ViciMiss, ViciSynonym

STOP = set("""
a an the to of in on at for and or is are was were be do does did i we you my our your me us it this that what which
who how when where can could should would will please vici yes no ok okay
nze ffe gwe mu ku ne na nga era naye kiki ki ze be ba bwe wa ya
nyowe itwe ni omu aha kandi
mimi sisi wewe kwa ya za la na ni je hii hiyo gani nini
""".split())


def candidates(text):
    """Words and two-word phrases from a missed message that are not already known, names and numbers left out."""
    original = re.findall(r"[\w']+", text)
    names = {w.lower() for w in original[1:] if w[:1].isupper()}  # Nakato, Okello: names, not requests
    words = [w for w in understand.normalise(text).split()
             if w not in STOP and w not in names and not w.isdigit() and len(w) > 2]
    known = {p for _, _, phrases in understand.INTENTS for p in phrases}
    out = [w for w in words if w not in known and not understand.find_crop(w)]
    out += [f"{a} {b}" for a, b in zip(words, words[1:]) if f"{a} {b}" not in known]
    return out


class Command(BaseCommand):
    help = (
        "Turn recent misses (not understood, asked again, thumbs down) into proposals: words to add to Vici's "
        "word reader and new eval cases. Writes a review file and queues the words as pending in the admin "
        "(Vici > Vici synonyms). Nothing is used until a person approves it. Also forgets misses older than 90 days."
    )

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30, help="Look at misses from the last N days")
        parser.add_argument("--min-seen", type=int, default=2, help="Propose a phrase seen at least this often")
        parser.add_argument("--out", default="", help="Review file (default vici_review_<date>.json)")
        parser.add_argument("--no-queue", action="store_true", help="Only write the file; add nothing to the admin")

    def handle(self, *args, days, min_seen, out, no_queue, **options):
        forgotten, _ = ViciMiss.objects.filter(
            created_at__lt=timezone.now() - timedelta(days=ViciMiss.KEEP_DAYS)).delete()
        misses = list(ViciMiss.objects.filter(created_at__gte=timezone.now() - timedelta(days=days)))
        kinds = Counter(m.kind for m in misses)

        # Asked again and understood the second time: the first wording should have meant that request too.
        phrases, examples = Counter(), {}
        for m in misses:
            if m.kind == ViciMiss.Kind.REPHRASED and m.intent and m.earlier_intent != m.intent and m.earlier:
                for p in set(candidates(m.earlier)):
                    phrases[(p, m.intent)] += 1
                    examples.setdefault((p, m.intent), m.earlier)
        proposals = [{"phrase": p, "intent": i, "seen": n, "example": examples[(p, i)]}
                     for (p, i), n in phrases.most_common() if n >= min_seen]

        # New eval cases: what was asked again (labelled by the second wording) and what was never understood.
        cases, seen = [], set()
        for m in misses:
            source = m.earlier if m.kind == ViciMiss.Kind.REPHRASED else m.text
            key = understand.normalise(source)
            if not source or key in seen:
                continue
            seen.add(key)
            label = m.intent if m.kind == ViciMiss.Kind.REPHRASED and m.intent else None
            cases.append({"lang": m.lang or "en", "text": source, "intent": label, "tool": label,
                          "args": {}, "facts": [], "split": "train", "source": m.kind,
                          "note": "" if label else "label me: which request is this?"})

        common = Counter(w for m in misses if m.kind == ViciMiss.Kind.NO_INTENT for w in set(candidates(m.text)))
        report = {
            "made": timezone.now().isoformat(timespec="seconds"),
            "days": days,
            "misses": dict(kinds),
            "forgotten_older_than_90_days": forgotten,
            "proposed_synonyms": proposals,
            "common_words_not_understood": common.most_common(30),
            "proposed_eval_cases": cases[:200],
            "thumbs_down": [{"text": m.text, "reply": m.reply, "lang": m.lang}
                            for m in misses if m.kind == ViciMiss.Kind.THUMBS_DOWN][:100],
            "how_to_use": "Check each proposal. Approve good words in the admin (Vici synonyms); they go live within a "
                          "minute. Add good eval cases to vici/evals/cases.jsonl with the right intent, then run "
                          "manage.py vici_evaluate and keep the change only if the score does not drop.",
        }
        path = Path(out or f"vici_review_{timezone.localdate():%Y%m%d}.json")
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2))

        queued = 0
        if not no_queue:
            for p in proposals:
                row, made = ViciSynonym.objects.get_or_create(
                    phrase=" ".join(p["phrase"].lower().split()), intent=p["intent"],
                    defaults={"seen": p["seen"], "example": p["example"]})
                if made:
                    queued += 1
                elif row.status == ViciSynonym.Status.PENDING and row.seen != p["seen"]:
                    row.seen = p["seen"]
                    row.save(update_fields=["seen"])
        self.stdout.write(
            f"{len(misses)} misses ({', '.join(f'{k} {n}' for k, n in kinds.items()) or 'none'}), "
            f"{len(proposals)} words proposed, {queued} new waiting for review, {len(cases)} eval cases proposed. "
            f"Forgot {forgotten} old misses. Review file: {path}")
