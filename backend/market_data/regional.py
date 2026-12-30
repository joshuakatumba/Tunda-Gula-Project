"""
The price of each crop in each region, and the money a farmer keeps after selling there.

current_prices(): for every crop and region, the newest price we have. When several rows
share that newest date, the most trusted source wins (our own sales, then our price sheets,
then WFP, FEWS NET, FAO, World Bank) and the price is the median of its markets that day.
Prices older than MAX_AGE_DAYS are not shown at all, rather than shown as if current.

profit(): money left = what the buyer pays for what arrives - our fee - transport.
  sold     = quantity x (1 - spoilage%)         (only on a trip to another region)
  gross    = floor(sold x price in that region)
  fee      = split_fee(gross, commission rate)  (the same 5% rule as every sale)
  transport= ceil(quantity x kg per unit x cost per kg)   (0 when selling at home)
  net      = gross - fee - transport
"""

import math
import statistics
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from regions.districts import REGION_LABELS, REGIONS

from .crops import canonical_crop

MAX_AGE_DAYS = 400
SOURCE_RANK = ["platform", "sheet", "wfp", "fewsnet", "fao", "worldbank"]
DEFAULT_SPOILAGE = Decimal("5")
DEFAULT_KG_PER_UNIT = {"kg": Decimal("1"), "bunch": Decimal("18"), "piece": Decimal("1.5"),
                       "head": Decimal("2"), "litre": Decimal("1"), "bag": Decimal("100")}


def cache_key(crop=""):
    """Cache key for a price table; prices_changed() makes every old key stale at once."""
    from django.core.cache import cache

    return f"regional-prices:{cache.get('regional-prices-version', 0)}:{str(crop or '').lower()}"


def prices_changed():
    from django.core.cache import cache

    try:
        cache.incr("regional-prices-version")
    except ValueError:
        cache.set("regional-prices-version", 1, None)


def current_prices(crop=None):
    """[{crop, unit, prices: {region: {price, date, source, source_label, is_estimate, markets}}}]"""
    from .models import RegionalPrice

    since = timezone.localdate() - timedelta(days=MAX_AGE_DAYS)
    qs = RegionalPrice.objects.filter(date__gte=since)
    if crop:
        qs = qs.filter(crop=canonical_crop(crop) or crop)
    labels = dict(RegionalPrice.Source.choices)
    groups = defaultdict(list)
    for r in qs.values("crop", "unit", "region", "market", "price", "date", "source", "is_estimate"):
        groups[(r["crop"], r["unit"], r["region"])].append(r)

    out = {}
    for (name, unit, region), rows in groups.items():
        newest = max(r["date"] for r in rows)
        price, best, pick = pick_day([r for r in rows if r["date"] == newest])
        entry = out.setdefault((name, unit), {"crop": name, "unit": unit, "prices": {}})
        entry["prices"][region] = {
            "price": price,
            "date": newest.isoformat(),
            "source": best,
            "source_label": labels.get(best, best),
            "is_estimate": all(r["is_estimate"] for r in pick),
            "markets": sorted({r["market"] for r in pick if r["market"]})[:5],
        }
    return sorted(out.values(), key=lambda e: (e["crop"], e["unit"]))


def pick_day(rows):
    """(price, source, rows used) for the rows of one crop, unit and region on one day: the most
    trusted source of that day wins and the price is the median of its markets."""
    best = min(rows, key=lambda r: SOURCE_RANK.index(r["source"]) if r["source"] in SOURCE_RANK else 99)["source"]
    pick = [r for r in rows if r["source"] == best]
    return int(statistics.median(r["price"] for r in pick)), best, pick


def daily_prices(crop, since=None, region=None, unit=None):
    """{(crop, unit, region): [(date, price), ...] oldest first}, one price per day picked the same
    way as current_prices(). No age limit unless `since` is given (history is needed for seasons)."""
    from .models import RegionalPrice

    qs = RegionalPrice.objects.all()
    if crop:
        qs = qs.filter(crop=canonical_crop(crop) or crop)
    if since:
        qs = qs.filter(date__gte=since)
    if region:
        qs = qs.filter(region=region)
    if unit:
        qs = qs.filter(unit=unit)
    days = defaultdict(list)
    for r in qs.values("crop", "unit", "region", "date", "price", "source"):
        days[(r["crop"], r["unit"], r["region"], r["date"])].append(r)
    out = defaultdict(list)
    for (name, u, g, d), rows in sorted(days.items(), key=lambda kv: kv[0][3]):
        out[(name, u, g)].append((d, pick_day(rows)[0]))
    return dict(out)


def price_in(crop, region, unit=None):
    """The current price entry of a crop in a region, or None."""
    for e in current_prices(crop):
        if (unit is None or e["unit"] == unit) and region in e["prices"]:
            return {**e["prices"][region], "unit": e["unit"]}
    return None


def transport_cost(a, b):
    """UGX per kg from region a to region b, and whether it is an estimate. (0, False) at home."""
    from .models import TransportCost

    if a == b:
        return 0, False
    row = TransportCost.objects.filter(from_region=a, to_region=b).first() or \
        TransportCost.objects.filter(from_region=b, to_region=a).first()
    return (row.cost_per_kg, row.is_estimate) if row else (None, True)


def crop_losses(crop, unit):
    """(spoilage %, kg per unit, is_estimate) for a crop."""
    from .models import CropSpoilage

    row = CropSpoilage.objects.filter(crop=crop).first()
    if unit == "kg":
        kg = Decimal("1")
    elif row and row.kg_per_unit != 1:
        kg = Decimal(row.kg_per_unit)  # the admin's own weight for this crop's unit
    else:
        kg = DEFAULT_KG_PER_UNIT.get(unit, Decimal("1"))
    if not row:
        return DEFAULT_SPOILAGE, kg, True
    return Decimal(row.spoilage_pct), kg, row.is_estimate


def sale_in(entry, crop, unit, quantity, home, region, rate):
    """The money from selling `quantity` grown in `home` at the price of `region`."""
    from payments.fees import split_fee

    p = entry["prices"].get(region)
    if not p:
        return {"region": region, "region_name": REGION_LABELS[region], "available": False}
    away = region != home
    spoil_pct, kg_per_unit, spoil_est = crop_losses(crop, unit)
    per_kg, cost_est = transport_cost(home, region)
    if per_kg is None:
        return {"region": region, "region_name": REGION_LABELS[region], "available": False}
    q = Decimal(quantity)
    sold = q * (1 - spoil_pct / 100) if away else q
    gross = int(math.floor(sold * p["price"]))
    fee, _ = split_fee(gross, rate)
    transport = int(math.ceil(q * kg_per_unit * per_kg)) if away else 0
    return {
        "region": region, "region_name": REGION_LABELS[region], "available": True,
        "price": p["price"], "price_date": p["date"], "price_source": p["source_label"],
        "price_is_estimate": p["is_estimate"],
        "spoilage_pct": float(spoil_pct) if away else 0.0, "lost_quantity": float(q - sold),
        "gross": gross, "fee": fee, "transport": transport, "net": gross - fee - transport,
        "costs_are_estimates": away and (spoil_est or cost_est),
    }


def profit(crop, quantity, from_region, to_region, unit=None):
    """The money left from selling at home and in `to_region`, and the difference. Raises
    ValueError with a plain message when the numbers cannot be worked out."""
    from payments.models import PlatformSettings

    if from_region not in REGIONS or to_region not in REGIONS:
        raise ValueError("Choose a region to sell from and a region to sell in.")
    if quantity <= 0:
        raise ValueError("The amount must be more than 0.")
    name = canonical_crop(crop) or crop
    entries = [e for e in current_prices(name) if unit is None or e["unit"] == unit]
    if not entries:
        raise ValueError("We have no prices for this crop yet.")
    entry = max(entries, key=lambda e: len(e["prices"]))
    rate = PlatformSettings.load().commission_rate
    options = [sale_in(entry, entry["crop"], entry["unit"], quantity, from_region, r, rate) for r in REGIONS]
    by = {o["region"]: o for o in options}
    home, there = by[from_region], by[to_region]
    diff = there["net"] - home["net"] if home["available"] and there["available"] else None
    return {"crop": entry["crop"], "unit": entry["unit"], "quantity": quantity, "fee_rate": float(rate),
            "from_region": from_region, "to_region": to_region, "home": home, "there": there,
            "difference": diff, "options": options}
