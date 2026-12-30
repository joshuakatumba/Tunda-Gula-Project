"""
The "For you" ranking, in plain Python on our own server. No paid service, no numpy.

Each product on sale gets four scores between 0 and 1:

  habit     what this person looks at and asks for at this time of day (by category)
  similar   people who bought or asked for what this person did also asked for this
            (item-to-item co-occurrence, cosine similarity)
  region    how much people in this person's region used this product this week,
            plus a little for being sold in their region
  trending  how much the whole platform used this product this week

The ranking is the weighted sum. The weights are the model version (recs.models).
On day one the weights are region and trending only.

Every function takes `until`: only events before it are read. Serving uses now; the
referee uses the start of the held-back slice, so it never sees what it is scored on.
"""

import math
from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from activity.models import Event
from listings.models import Listing

SIGNALS = ("habit", "similar", "region", "trending")
DAY_ONE = {"habit": 0.0, "similar": 0.0, "region": 0.5, "trending": 0.5}

# How strongly an event says "I want this".
STRENGTH = {
    Event.Kind.VIEW: 1,
    Event.Kind.REC_TAP: 1,
    Event.Kind.CART_ADD: 2,
    Event.Kind.QUOTE_REQUEST: 3,
    Event.Kind.PURCHASE: 4,
}
STRONG = (Event.Kind.CART_ADD, Event.Kind.QUOTE_REQUEST, Event.Kind.PURCHASE)

HISTORY_DAYS = 90
POPULAR_DAYS = 7
NEIGHBOUR_DAYS = 90
NEIGHBOURS_PER_ITEM = 20
MAX_BASKET = 60       # a person with more items than this says little about each pair
HISTORY_ROWS = 500
POOL_SIZE = 2000
PER_CATEGORY = 4      # at most this many of one category in a list, so the list is varied
SAME_REGION = 0.3     # share of the region score for being sold in the person's region


def time_part(hour):
    """Morning, midday, evening or night, so habits are read in wide enough slices."""
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 16:
        return "midday"
    if 16 <= hour < 21:
        return "evening"
    return "night"


def normalise(weights):
    """Weights for every signal, none negative, adding up to 1. Falls back to day one."""
    clean = {s: max(0.0, float((weights or {}).get(s, 0) or 0)) for s in SIGNALS}
    total = sum(clean.values())
    if total <= 0:
        return dict(DAY_ONE)
    return {s: round(v / total, 4) for s, v in clean.items()}


def scaled(scores):
    """Divide by the largest, so the top item is 1 and all are between 0 and 1."""
    top = max(scores.values(), default=0)
    return {k: v / top for k, v in scores.items()} if top > 0 else {}


# ── data, read once per request (or once per referee run) ──────────────────

def pool(until=None, limit=POOL_SIZE):
    """Products that can be shown: (id, category, region, seller id), newest first."""
    qs = Listing.objects.filter(is_active=True)
    if until is None:
        qs = qs.filter(quantity__gt=0)
    else:
        qs = qs.filter(created_at__lt=until)
    return list(qs.order_by("-created_at").values_list("id", "category", "region", "seller_id")[:limit])


def popularity(until, region=None, days=POPULAR_DAYS):
    """{listing id: 0..1} from how much people used each product in the last `days`."""
    qs = Event.objects.filter(kind__in=list(STRENGTH), listing_id__isnull=False,
                              created_at__lt=until, created_at__gte=until - timedelta(days=days))
    if region:
        qs = qs.filter(region=region)
    scores = Counter()
    for listing_id, kind, n in qs.order_by().values_list("listing_id", "kind").annotate(n=Count("id")):
        scores[listing_id] += STRENGTH.get(kind, 0) * n
    return scaled(scores)


def person_key(user_id, visitor_id):
    return f"u{user_id}" if user_id else (f"v{visitor_id}" if visitor_id else "")


def build_neighbours(until, days=NEIGHBOUR_DAYS, per_item=NEIGHBOURS_PER_ITEM):
    """People who asked for one product also asked for these: {"id": [[other, similarity], …]}."""
    rows = (Event.objects.filter(kind__in=STRONG, listing_id__isnull=False, created_at__lt=until,
                                 created_at__gte=until - timedelta(days=days))
            .order_by().values_list("user_id", "visitor_id", "listing_id").distinct())
    baskets = defaultdict(set)
    for user_id, visitor_id, listing_id in rows:
        key = person_key(user_id, visitor_id)
        if key:
            baskets[key].add(listing_id)
    item_count = Counter()
    pair_count = Counter()
    for items in baskets.values():
        if len(items) > MAX_BASKET:
            continue
        items = sorted(items)
        item_count.update(items)
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                pair_count[(a, b)] += 1
    near = defaultdict(list)
    for (a, b), n in pair_count.items():
        sim = n / math.sqrt(item_count[a] * item_count[b])
        near[a].append((b, sim))
        near[b].append((a, sim))
    return {str(a): [[b, round(s, 4)] for b, s in sorted(lst, key=lambda x: (-x[1], x[0]))[:per_item]]
            for a, lst in near.items()}


def history(user_id, visitor_id, until, days=HISTORY_DAYS):
    """This person's recent events: [(listing id, category, hour, kind)], newest first."""
    if not user_id and not visitor_id:
        return []
    qs = Event.objects.filter(kind__in=list(STRENGTH), created_at__lt=until,
                              created_at__gte=until - timedelta(days=days))
    qs = qs.filter(user_id=user_id) if user_id else qs.filter(user__isnull=True, visitor_id=visitor_id)
    return list(qs.order_by("-created_at").values_list("listing_id", "category", "hour", "kind")[:HISTORY_ROWS])


# ── the four signals for one person ────────────────────────────────────────

def habit_scores(events, hour):
    """{category: 0..1}: what they use at this time of day. Other hours count for half."""
    part = time_part(hour)
    now, other = Counter(), Counter()
    for _listing, category, ev_hour, kind in events:
        if not category:
            continue
        (now if time_part(ev_hour) == part else other)[category] += STRENGTH.get(kind, 0)
    blended = Counter()
    for c, v in now.items():
        blended[c] += v
    for c, v in other.items():
        blended[c] += v / 2
    return scaled(blended)


def similar_scores(events, neighbours):
    """{listing id: 0..1}: neighbours of what they used, the stronger the use the more it counts."""
    seeds = Counter()
    for listing_id, _category, _hour, kind in events:
        if listing_id:
            seeds[listing_id] = max(seeds[listing_id], STRENGTH.get(kind, 0))
    scores = Counter()
    for listing_id, strength in seeds.items():
        for other, sim in neighbours.get(str(listing_id), ()):
            scores[other] += strength * sim
    return scaled(scores)


class Person:
    """Everything the ranking needs about one person at one moment."""

    def __init__(self, user_id=None, visitor_id="", region=None, hour=0, events=(), exclude_seller=None):
        self.user_id = user_id
        self.visitor_id = visitor_id
        self.region = region
        self.hour = hour
        self.events = list(events)
        self.exclude_seller = exclude_seller


def signal_table(person, items, neighbours, trending, regional):
    """[(listing id, category, seller id, {signal: 0..1})] for every product in the pool."""
    habit = habit_scores(person.events, person.hour)
    similar = similar_scores(person.events, neighbours)
    table = []
    for listing_id, category, region, seller_id in items:
        if person.exclude_seller and seller_id == person.exclude_seller:
            continue  # never recommend someone their own products
        in_region = 1.0 if person.region and region == person.region else 0.0
        table.append((listing_id, category, seller_id, {
            "habit": habit.get(category, 0.0),
            "similar": similar.get(listing_id, 0.0),
            "region": (1 - SAME_REGION) * regional.get(listing_id, 0.0) + SAME_REGION * in_region,
            "trending": trending.get(listing_id, 0.0),
        }))
    return table


def rank(table, weights, limit):
    """The top `limit` as [(listing id, total, lead signal)], varied by category.

    Ties go to the more trending product, then to the newer one (higher id).
    """
    weights = normalise(weights)
    scored = []
    for listing_id, category, _seller, parts in table:
        contributions = {s: weights[s] * parts[s] for s in SIGNALS}
        total = sum(contributions.values())
        lead = max(SIGNALS, key=lambda s: (contributions[s], -SIGNALS.index(s))) if total > 0 else "new"
        scored.append((total, parts["trending"], listing_id, category, lead))
    scored.sort(key=lambda r: (-r[0], -r[1], -r[2]))
    out, per_cat, spill = [], Counter(), []
    for total, _trend, listing_id, category, lead in scored:
        if len(out) >= limit:
            break
        if per_cat[category] >= PER_CATEGORY:
            spill.append((listing_id, total, lead))
            continue
        per_cat[category] += 1
        out.append((listing_id, round(total, 4), lead))
    for row in spill:  # few categories on sale: fill up rather than show a short list
        if len(out) >= limit:
            break
        out.append(row)
    return out


def now():
    return timezone.now()
