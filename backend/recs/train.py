"""
Nightly retraining and the referee.

1. The learning loop. Every list shown was recorded (activity "rec_shown", with the signal
   that put each item there). An item earns a reward when the same person taps it (1),
   adds it to the cart (2), asks for a quote (3) or buys it (5) within REWARD_DAYS. An item
   nobody acted on is ignored and costs IGNORED. Each signal's weight is multiplied by
   exp(RATE x (its average reward - the average of all)): signals whose picks get used grow,
   signals whose picks get ignored shrink. No weight falls below FLOOR, so every signal keeps
   a chance to prove itself.

2. The referee. The learned weights, and a few fixed blends, are scored on a held-back slice:
   the last HOLDOUT_DAYS of real behaviour. For each person who added to the cart, asked for
   a quote or bought in that slice, we rank as if it were the start of the slice (seeing only
   older events) and count a hit when one of the products they went on to want is in the top
   K. Hit rate = hits / people. The best candidate replaces the live version only if its hit
   rate is strictly higher than the live version's on the same slice, and only when at least
   MIN_PEOPLE people are in the slice. Otherwise the live version stays. Every run is stored.
"""

import math
from collections import Counter, defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import transaction

from accounts.models import User
from activity.models import Event

from . import engine
from .models import ModelVersion

KAMPALA = ZoneInfo("Africa/Kampala")

LEARN_DAYS = 14
REWARD_DAYS = 3
REWARD = {Event.Kind.REC_TAP: 1.0, Event.Kind.CART_ADD: 2.0, Event.Kind.QUOTE_REQUEST: 3.0, Event.Kind.PURCHASE: 5.0}
IGNORED = -0.1
RATE = 0.5
FLOOR = 0.05

HOLDOUT_DAYS = 7
TOP_K = 12
MIN_PEOPLE = 10
MAX_PEOPLE = 500

FIXED_BLENDS = [
    {"habit": 0.25, "similar": 0.25, "region": 0.25, "trending": 0.25},
    {"habit": 0.3, "similar": 0.4, "region": 0.15, "trending": 0.15},
    {"habit": 0.1, "similar": 0.2, "region": 0.35, "trending": 0.35},
]


# ── 1. the learning loop ───────────────────────────────────────────────────

def rewards_by_signal(until, days=LEARN_DAYS):
    """{signal: {"shown", "rewarded", "ignored", "average"}} for lists shown in the window.

    Lists shown in the last REWARD_DAYS are left out: they have not had time to be used.
    """
    end = until - timedelta(days=REWARD_DAYS)
    shown = list(Event.objects.filter(kind=Event.Kind.REC_SHOWN, listing_id__isnull=False,
                                      created_at__gte=until - timedelta(days=days), created_at__lt=end)
                 .order_by().values_list("user_id", "visitor_id", "listing_id", "rec_id", "name", "created_at"))
    if not shown:
        return {}
    listings = {row[2] for row in shown}
    taps = set(Event.objects.filter(kind=Event.Kind.REC_TAP, created_at__gte=until - timedelta(days=days),
                                    created_at__lt=until)
               .values_list("rec_id", "listing_id"))
    acts = defaultdict(list)  # (person, listing) -> [(time, reward)]
    for user_id, visitor_id, listing_id, kind, at in (
            Event.objects.filter(kind__in=[Event.Kind.CART_ADD, Event.Kind.QUOTE_REQUEST, Event.Kind.PURCHASE],
                                 listing_id__in=listings, created_at__gte=until - timedelta(days=days),
                                 created_at__lt=until)
            .order_by().values_list("user_id", "visitor_id", "listing_id", "kind", "created_at")):
        acts[(engine.person_key(user_id, visitor_id), listing_id)].append((at, REWARD[kind]))
    stats = defaultdict(lambda: {"shown": 0, "rewarded": 0, "ignored": 0, "total": 0.0})
    for user_id, visitor_id, listing_id, rec_id, signal, at in shown:
        if signal not in engine.SIGNALS:
            continue
        best = REWARD[Event.Kind.REC_TAP] if (rec_id, listing_id) in taps else 0.0
        for when, value in acts.get((engine.person_key(user_id, visitor_id), listing_id), ()):
            if at <= when <= at + timedelta(days=REWARD_DAYS):
                best = max(best, value)
        s = stats[signal]
        s["shown"] += 1
        if best > 0:
            s["rewarded"] += 1
            s["total"] += best
        else:
            s["ignored"] += 1
            s["total"] += IGNORED
    for s in stats.values():
        s["average"] = round(s["total"] / s["shown"], 4) if s["shown"] else 0.0
        s["total"] = round(s["total"], 4)
    return dict(stats)


def learn(weights, stats):
    """New weights from old ones and the rewards each signal earned (multiplicative update)."""
    weights = engine.normalise(weights)
    seen = [s for s in engine.SIGNALS if stats.get(s, {}).get("shown")]
    if not seen:
        out = dict(weights)
    else:
        shown = sum(stats[s]["shown"] for s in seen)
        overall = sum(stats[s]["total"] for s in seen) / shown
        out = {}
        for s in engine.SIGNALS:
            change = math.exp(RATE * (stats[s]["average"] - overall)) if s in seen else 1.0
            out[s] = weights[s] * change
    out = engine.normalise(out)
    out = {s: max(FLOOR, v) for s, v in out.items()}
    return engine.normalise(out)


# ── 2. the referee ─────────────────────────────────────────────────────────

class Slice:
    """The held-back slice: who wanted what in the last HOLDOUT_DAYS, and the world just before."""

    def __init__(self, until, days=HOLDOUT_DAYS):
        self.until = until
        self.cutoff = until - timedelta(days=days)
        wanted = defaultdict(set)
        first = {}
        regions = defaultdict(Counter)
        for user_id, visitor_id, listing_id, region, hour, at in (
                Event.objects.filter(kind__in=list(engine.STRONG), listing_id__isnull=False,
                                     created_at__gte=self.cutoff, created_at__lt=until)
                .order_by("created_at").values_list("user_id", "visitor_id", "listing_id", "region", "hour",
                                                    "created_at")):
            key = engine.person_key(user_id, visitor_id)
            if not key:
                continue
            if key not in first:
                if len(first) >= MAX_PEOPLE:
                    continue
                first[key] = (user_id, visitor_id, hour)
            wanted[key].add(listing_id)
            if region:
                regions[key][region] += 1
        user_regions = dict(User.objects.filter(pk__in=[v[0] for v in first.values() if v[0]])
                            .values_list("pk", "region"))
        self.neighbours = engine.build_neighbours(self.cutoff)
        trending = engine.popularity(self.cutoff)
        regional = {}
        items = engine.pool(until=self.cutoff)
        self.tables = []
        for key, (user_id, visitor_id, hour) in first.items():
            region = user_regions.get(user_id) or (regions[key].most_common(1)[0][0] if regions[key] else None)
            if region and region not in regional:
                regional[region] = engine.popularity(self.cutoff, region=region)
            person = engine.Person(user_id=user_id, visitor_id=visitor_id or "", region=region, hour=hour,
                                   events=engine.history(user_id, visitor_id, self.cutoff),
                                   exclude_seller=user_id)
            table = engine.signal_table(person, items, self.neighbours, trending,
                                        regional.get(region, {}) if region else {})
            self.tables.append((table, wanted[key]))
        self.people = len(self.tables)

    def hit_rate(self, weights, k=TOP_K):
        if not self.people:
            return 0.0
        hits = 0
        for table, wanted in self.tables:
            top = {listing_id for listing_id, _t, _l in engine.rank(table, weights, k)}
            hits += bool(top & wanted)
        return round(hits / self.people, 4)


def retrain(until=None, dry_run=False, holdout_days=HOLDOUT_DAYS):
    """One nightly run. Returns the stored version (unsaved on a dry run)."""
    until = until or engine.now()
    live = ModelVersion.objects.filter(is_live=True).order_by("-created_at").first()
    live_weights = engine.normalise(live.weights) if live else dict(engine.DAY_ONE)

    stats = rewards_by_signal(until)
    learned = learn(live_weights, stats)
    candidates = [("learned", learned)] + [(f"blend {i + 1}", engine.normalise(b)) for i, b in enumerate(FIXED_BLENDS)]

    held = Slice(until, days=holdout_days)
    live_score = held.hit_rate(live_weights)
    scored = [(name, w, held.hit_rate(w)) for name, w in candidates]
    best_name, best_weights, best_score = max(scored, key=lambda r: (r[2], r[0] == "learned"))

    if held.people < MIN_PEOPLE:
        promote, verdict = False, f"Kept the live version: only {held.people} people in the last {holdout_days} days"
    elif best_score > live_score:
        promote, verdict = True, f"New version: hit rate {best_score:.1%} beats {live_score:.1%} ({best_name})"
    else:
        promote, verdict = False, f"Kept the live version: best try {best_score:.1%} did not beat {live_score:.1%}"

    version = ModelVersion(
        weights=best_weights if promote else learned,
        neighbours=engine.build_neighbours(until),
        score=best_score if promote else next(s for n, _w, s in scored if n == "learned"),
        live_score=live_score,
        holdout_people=held.people,
        holdout_days=holdout_days,
        is_live=False,
        promoted=promote,
        verdict=verdict[:200],
        details={
            "live_version": live.pk if live else 0,
            "live_weights": live_weights,
            "candidates": [{"name": n, "weights": w, "hit_rate": s} for n, w, s in scored],
            "rewards": stats,
            "top_k": TOP_K,
        },
    )
    if dry_run:
        return version
    with transaction.atomic():
        if not live:
            # The first run: day one becomes the first stored live version, so there is always one.
            live = ModelVersion.objects.create(weights=live_weights, score=live_score, live_score=live_score,
                                               holdout_people=held.people, holdout_days=holdout_days, is_live=True,
                                               verdict="Day one: region and trending only",
                                               details={"candidates": []})
            version.details["live_version"] = live.pk
        version.save()
        if promote:
            ModelVersion.objects.filter(is_live=True).exclude(pk=version.pk).update(is_live=False)
            version.is_live = True
            version.save(update_fields=["is_live"])
    from .serve import forget_live
    forget_live()
    return version
