"""
Serving "For you": rank for the person asking, record what was shown, return product cards.

Shared numbers (the live version, trending, each region's popularity) are kept in the cache
for a few minutes, so a list costs a handful of small queries.
"""

import uuid
from zoneinfo import ZoneInfo

from django.core.cache import cache

from accounts.permissions import is_platform_admin
from activity.record import record_shown, visitor_of
from listings.models import Listing
from regions.districts import REGIONS

from . import engine
from .models import ModelVersion

KAMPALA = ZoneInfo("Africa/Kampala")
CACHE_SECONDS = 600
LIVE_KEY = "recs:live"


def live_model():
    """(version id, weights, neighbours). Day one: no version yet, region and trending only."""
    found = cache.get(LIVE_KEY)
    if found is not None:
        return found
    live = ModelVersion.objects.filter(is_live=True).order_by("-created_at").first()
    newest = ModelVersion.objects.order_by("-created_at").only("neighbours").first()
    # The weights are the live version's; the neighbours are the newest night's data,
    # whether or not that night's weights won (the referee judges weights on the same data).
    if live:
        found = (live.pk, engine.normalise(live.weights), (newest or live).neighbours or {})
    else:
        found = (0, dict(engine.DAY_ONE), {})
    cache.set(LIVE_KEY, found, CACHE_SECONDS)
    return found


def forget_live():
    cache.delete(LIVE_KEY)


def _cached_popularity(region):
    key = f"recs:popular:{region or 'all'}"
    found = cache.get(key)
    if found is None:
        found = engine.popularity(engine.now(), region=region)
        cache.set(key, found, CACHE_SECONDS)
    return found


def _cached_pool():
    found = cache.get("recs:pool")
    if found is None:
        found = engine.pool()
        cache.set("recs:pool", found, 120)
    return found


def recommend(request, limit=12, region=None):
    """{"rec_id", "version", "items": [Listing, …], "signals": [lead signal, …]}."""
    user = request.user if request.user and request.user.is_authenticated else None
    visitor = "" if user else visitor_of(request)
    if user and getattr(user, "region", None):
        region = user.region
    if region not in REGIONS:
        region = None
    version, weights, neighbours = live_model()
    local = engine.now().astimezone(KAMPALA)
    person = engine.Person(
        user_id=user.pk if user else None, visitor_id=visitor, region=region, hour=local.hour,
        events=engine.history(user.pk if user else None, visitor, engine.now()),
        exclude_seller=user.pk if user else None,
    )
    table = engine.signal_table(person, _cached_pool(), neighbours,
                                _cached_popularity(None), _cached_popularity(region) if region else {})
    top = engine.rank(table, weights, limit)
    by_id = Listing.objects.select_related("seller", "organization").prefetch_related("photos").in_bulk(
        [listing_id for listing_id, _t, _l in top])
    chosen = [(by_id[listing_id], lead) for listing_id, _t, lead in top if listing_id in by_id]
    rec_id = uuid.uuid4().hex
    if not is_platform_admin(user):
        record_shown(request, rec_id, chosen)
    return {"rec_id": rec_id, "version": version, "items": [l for l, _ in chosen], "signals": [s for _, s in chosen]}
