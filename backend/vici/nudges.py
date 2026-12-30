"""
Vici's one next step: the single most useful thing for this person to look at now.

    next_step(org, membership) -> {"key": "vici.next_quotes", "params": {"count": 3},
                                   "ask": "vici.ask_quotes", "ask_params": {}, "topic": "quote_requests"}

The app words it from `key` in the person's language and, when tapped, asks Vici `ask`.
Every number comes from a count in the database at that moment; none is estimated.
Checked in order of what costs the organization most when left waiting:
buyers waiting for a price, farmers waiting for money, a price moving on a crop they hold,
products sold out, shipments stuck on the road.
"""

from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

from organizations.models import CollectionRecord, Shipment
from regions.districts import REGION_LABELS

from .tools import MONEY_ROLES

CACHE_SECONDS = 120


def _quotes(org, role):
    from trade.models import QuotationRequest

    n = QuotationRequest.objects.filter(seller_org=org, status=QuotationRequest.Status.OPEN).count()
    if n:
        return {"key": "vici.next_quotes", "params": {"count": n}, "ask": "vici.ask_quotes"}


def _unpaid(org, role):
    if role not in MONEY_ROLES:
        return None
    n = org.collections.filter(payout_status=CollectionRecord.PayoutStatus.PENDING).count()
    if n:
        return {"key": "vici.next_unpaid", "params": {"count": n}, "ask": "vici.ask_unpaid"}


def _price(org, role):
    from market_data import insights

    if not insights.has_access(None, org):
        return None
    owner = insights.Owner(None, org)
    crops = owner.crops()[:3]
    if not crops:
        return None
    rows = insights.trends(owner.region, crops)["trends"]
    if not rows:
        return None
    t = rows[0]
    up = t["direction"] == "rising"
    params = {"crop": t["crop"], "pct": abs(t["change_pct"]), "region": REGION_LABELS.get(t["region"], "")}
    return {"key": "vici.next_price_up" if up else "vici.next_price_down", "params": params,
            "ask": "vici.ask_where_sell" if up else "vici.ask_when_sell", "ask_params": {"crop": t["crop"]}}


def _sold_out(org, role):
    from listings.models import Listing

    n = Listing.objects.filter(organization=org, is_active=True, quantity=0).count()
    if n:
        return {"key": "vici.next_sold_out", "params": {"count": n}, "ask": "vici.ask_stock"}


def _late(org, role):
    n = org.shipments.filter(status=Shipment.Status.IN_TRANSIT,
                             dispatched_at__lt=timezone.now() - timedelta(days=3)).count()
    if n:
        return {"key": "vici.next_late", "params": {"count": n}, "ask": "vici.ask_shipments"}


CHECKS = [("quote_requests", _quotes), ("payout_summary", _unpaid), ("price_trends", _price),
          ("my_stock", _sold_out), ("list_shipments", _late)]
# A tool that already answered the same topic: no need to point at it again.
SAME = {"quote_requests": {"quote_requests"}, "payout_summary": {"payout_summary", "workspace_overview"},
        "price_trends": {"price_trends", "where_to_sell", "price_pattern", "price_forecast"},
        "my_stock": {"my_stock"}, "list_shipments": {"list_shipments"}}


def _all(org, role):
    key = f"vici:next:{org.pk}:{role}"
    found = cache.get(key)
    if found is None:
        found = []
        for topic, check in CHECKS:
            try:
                step = check(org, role)
            except Exception:  # a broken check must not stop Vici answering
                step = None
            if step:
                found.append({"ask_params": {}, **step, "topic": topic})
        cache.set(key, found, CACHE_SECONDS)
    return found


def next_step(org, membership, used=()):
    """The first step whose topic was not just answered, or None."""
    done = set(used)
    for step in _all(org, membership.role):
        if not (SAME[step["topic"]] & done):
            return step
    return None
