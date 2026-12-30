"""
Short market price lines for basic phones (USSD screens and price SMS).

The regional price is the average of price snapshots recorded in that region in
the last 30 days. With none, the national reference price is used, and the text
says so. Plain words, one line, so it fits a USSD screen or one SMS.
"""

from datetime import timedelta

from django.db.models import Avg, Count
from django.utils import timezone

from regions.districts import REGION_LABELS

from .models import PriceHistory, ReferencePrice

RECENT_DAYS = 30
MAX_CROPS = 8


def crops():
    """Crops offered on the menu, in a fixed order so a number means the same crop every time."""
    return list(ReferencePrice.objects.order_by("name").values_list("name", flat=True)[:MAX_CROPS])


def price_line(crop, region=None):
    ref = ReferencePrice.objects.filter(name__iexact=crop).first()
    unit = ref.unit if ref else "kg"
    place = REGION_LABELS.get(region, "Uganda")
    if region:
        since = timezone.localdate() - timedelta(days=RECENT_DAYS)
        agg = PriceHistory.objects.filter(crop_name__iexact=crop, region=region, recorded_at__gte=since) \
            .aggregate(avg=Avg("price"), n=Count("district", distinct=True))
        if agg["avg"]:
            n = agg["n"]
            return f"{crop} in {place}: about UGX {int(agg['avg']):,}/{unit} ({n} district{'s' if n != 1 else ''}, last {RECENT_DAYS} days)."
    if ref:
        trend = "up" if ref.week_change > 0 else "down" if ref.week_change < 0 else "no change"
        prefix = f"No recent {place} price. " if region else ""
        return f"{prefix}{crop} in Uganda: UGX {ref.price:,}/{unit}, {trend} this week."
    return f"No price for {crop} yet."
