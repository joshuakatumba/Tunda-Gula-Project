"""
Where and when to sell (Phase 3.1): Premium insights built only from prices we hold.

Who: an Owner is a farmer selling on their own, or an organization (its members see its stock).
Access: a farmer needs the Pro account plan, an organization the "market_insights" plan feature
(Premium and Enterprise). Platform staff always have it. Without it no number is worked out.

1 Where to sell: every region's money left (regional.profit: fee, transport, spoilage), from home,
  for the farmer's quantity (default: their stock of the crop in the price unit). Only prices at
  most FRESH_DAYS old count. Best TOP_REGIONS by money left, highest first.
2 When to sell: one price per month (median of that month's daily prices), then per calendar month
  the median across years. A month counts only with MIN_YEARS different years. The month it
  usually rises is the counted month with the largest rise over the counted month before it, when
  that rise is at least RISE_MIN_PCT.
3 Price alerts: see send_price_move_alerts().
4 Trends: median of the last TREND_DAYS against the TREND_DAYS before; each side needs
  TREND_MIN_POINTS daily prices; a move under TREND_MIN_PCT is not shown.
5 Forecasts: forecast(T) = price(T-12) x price(L) / price(L-12), L = newest month with data,
  T = next calendar month. The naive guess is price(T-12). Both are backtested on every past
  month with the same gap T-L; the forecast is shown only when there are MIN_BACKTEST months and
  its mean absolute error is below the naive guess's. Range = forecast x (1 +/- the 80th percentile
  of its past percentage errors).
6 Buyers waiting: open buyer requests (deadline not passed) for the owner's crops, by region,
  never with the buyer's name or phone; the owner's own requests are left out.
"""

import math
import statistics
from collections import defaultdict
from datetime import date, timedelta

from django.utils import timezone

from regions.districts import REGION_LABELS, REGIONS, region_of

from .crops import CROP_NAMES, canonical_crop
from .regional import current_prices, daily_prices, profit

FEATURE = "market_insights"
FRESH_DAYS = 45
TOP_REGIONS = 3
MIN_YEARS = 2
RISE_MIN_PCT = 5
TREND_DAYS = 28
TREND_MIN_POINTS = 2
TREND_MIN_PCT = 3
MIN_BACKTEST = 6
MAX_FORECAST_GAP = 2  # months between the newest data and the month forecast
RANGE_QUANTILE = 0.8
DEFAULT_THRESHOLD = 15
ALERT_MAX_AGE_DAYS = 14


class NoAccess(Exception):
    pass


# ── who the insights are for ────────────────────────────────────────────────

class Owner:
    def __init__(self, user, org=None):
        self.user, self.org = user, org

    @property
    def region(self):
        return getattr(self.org or self.user, "region", None) or region_of(getattr(self.org or self.user, "district", ""))

    def listings(self):
        from listings.models import Listing

        qs = Listing.objects.filter(is_active=True)
        return qs.filter(organization=self.org) if self.org else qs.filter(seller=self.user, organization__isnull=True)

    def stock(self):
        """{crop: {unit: quantity}} of what is in stock now."""
        out = defaultdict(lambda: defaultdict(int))
        for name, unit, qty in self.listings().filter(quantity__gt=0).values_list("name", "unit", "quantity"):
            crop = canonical_crop(name)
            if crop:
                out[crop][unit] += qty
        return {c: dict(u) for c, u in out.items()}

    def stock_of(self, crop, unit):
        return self.stock().get(crop, {}).get(unit, 0)

    def crops(self):
        """The owner's crops, the most stock first."""
        return [c for c, _ in sorted(self.stock().items(), key=lambda kv: -sum(kv[1].values()))]


def has_access(user, org=None):
    if getattr(user, "is_staff_member", False):
        return True
    if org is not None:
        return org.has_feature(FEATURE)
    from billing.limits import account_plan

    return account_plan(user) == "pro"


def refuse():
    from rest_framework.exceptions import PermissionDenied

    return PermissionDenied({"detail": "Where and when to sell is part of the Premium plan. Upgrade to see it.",
                             "code": "plan_feature_required", "feature": FEATURE})


# ── shared helpers ──────────────────────────────────────────────────────────

def crop_name(crop):
    return canonical_crop(crop) or (crop or "").strip()


def main_unit(crop):
    """The unit a crop is priced in most widely, or None when it has no current price."""
    entries = current_prices(crop)
    return max(entries, key=lambda e: len(e["prices"]))["unit"] if entries else None


def _midx(d):
    return d.year * 12 + d.month - 1


def _month_of(i):
    return i // 12, i % 12 + 1


def monthly(series):
    """{month index: median price that month} from [(date, price)]."""
    by = defaultdict(list)
    for d, p in series:
        by[_midx(d)].append(p)
    return {m: int(statistics.median(v)) for m, v in by.items()}


def _pct(new, old):
    return (new - old) / old * 100 if old else 0.0


# ── 1. where to sell ────────────────────────────────────────────────────────

def where_to_sell(owner, crop, quantity=None, home=None):
    name = crop_name(crop)
    if not name:
        raise ValueError("Choose a crop.")
    home = home or owner.region
    if home not in REGIONS:
        raise ValueError("Add your district to your profile so we know where you sell from.")
    unit = main_unit(name)
    if not unit:
        raise ValueError("We have no prices for this crop yet.")
    stock = owner.stock_of(name, unit)
    qty = quantity or stock
    if not qty or qty <= 0:
        raise ValueError("Tell us how much you have to sell.")
    result = profit(name, qty, home, home, unit)
    oldest = timezone.localdate() - timedelta(days=FRESH_DAYS)
    fresh, left_out = [], []
    for o in result["options"]:
        if not o["available"]:
            left_out.append({"region": o["region"], "reason": "no_price"})
        elif date.fromisoformat(o["price_date"]) < oldest:
            left_out.append({"region": o["region"], "reason": "old_price", "price_date": o["price_date"]})
        else:
            fresh.append(o)
    fresh.sort(key=lambda o: -o["net"])
    home_net = next((o["net"] for o in fresh if o["region"] == home), None)
    best = [{**o, "rank": i + 1, "more_than_home": (o["net"] - home_net) if home_net is not None else None}
            for i, o in enumerate(fresh[:TOP_REGIONS])]
    return {
        "crop": result["crop"], "unit": result["unit"], "quantity": qty, "quantity_from_stock": not quantity,
        "stock": stock, "home_region": home, "fee_rate": result["fee_rate"], "fresh_days": FRESH_DAYS,
        "best": best, "left_out": left_out,
    }


# ── 2. when to sell ─────────────────────────────────────────────────────────

def season(crop, region, unit=None):
    name = crop_name(crop)
    unit = unit or main_unit(name)
    if region not in REGIONS:
        raise ValueError("Choose a region.")
    series = daily_prices(name, region=region, unit=unit).get((name, unit, region), []) if unit else []
    by_cal = defaultdict(dict)
    for i, price in monthly(series).items():
        y, m = _month_of(i)
        by_cal[m][y] = price
    months = []
    for m in range(1, 13):
        years = by_cal.get(m, {})
        months.append({"month": m, "years": len(years),
                       "median": int(statistics.median(years.values())) if len(years) >= MIN_YEARS else None})
    counted = {r["month"]: r["median"] for r in months if r["median"] is not None}
    out = {"crop": name, "unit": unit, "region": region, "min_years": MIN_YEARS, "months": months,
           "enough_history": bool(counted), "high_month": None, "low_month": None, "rise_month": None,
           "rise_pct": None}
    if not counted:
        return out
    out["high_month"] = max(counted, key=counted.get)
    out["low_month"] = min(counted, key=counted.get)
    rises = [(round(_pct(counted[m], counted[(m - 2) % 12 + 1])), m) for m in counted if (m - 2) % 12 + 1 in counted]
    if rises:
        pct, m = max(rises)
        if pct >= RISE_MIN_PCT:
            out["rise_month"], out["rise_pct"] = m, pct
    return out


# ── 4. trends ───────────────────────────────────────────────────────────────

def trends(region=None, crops=None):
    today = timezone.localdate()
    split = today - timedelta(days=TREND_DAYS)
    start = split - timedelta(days=TREND_DAYS)
    rows = []
    for (name, unit, g), series in daily_prices(None, since=start + timedelta(days=1), region=region).items():
        if crops and name not in crops:
            continue
        recent = [p for d, p in series if split < d <= today]
        before = [p for d, p in series if start < d <= split]
        if len(recent) < TREND_MIN_POINTS or len(before) < TREND_MIN_POINTS:
            continue
        now, then = statistics.median(recent), statistics.median(before)
        pct = round(_pct(now, then))
        if abs(pct) < TREND_MIN_PCT:
            continue
        rows.append({"crop": name, "unit": unit, "region": g, "direction": "rising" if pct > 0 else "falling",
                     "change_pct": pct, "price_now": int(now), "price_before": int(then),
                     "points_now": len(recent), "points_before": len(before)})
    rows.sort(key=lambda r: -abs(r["change_pct"]))
    return {"region": region, "days": TREND_DAYS, "min_points": TREND_MIN_POINTS, "min_pct": TREND_MIN_PCT,
            "trends": rows}


# ── 5. forecasts ────────────────────────────────────────────────────────────

def _seasonal_trend(v, target, gap):
    last = target - gap
    if None in (v.get(target - 12), v.get(last), v.get(last - 12)) or not v[last - 12]:
        return None
    return v[target - 12] * v[last] / v[last - 12]


def backtest(v, gap):
    """Past months where both guesses can be made from what was known `gap` months before."""
    model_err, naive_err, pct_err = [], [], []
    for t in sorted(v):
        f = _seasonal_trend(v, t, gap)
        if f is None:
            continue
        model_err.append(abs(f - v[t]))
        naive_err.append(abs(v[t - 12] - v[t]))
        pct_err.append(abs(f - v[t]) / v[t] if v[t] else 0)
    n = len(model_err)
    return {
        "points": n,
        "mae_model": round(statistics.mean(model_err)) if n else None,
        "mae_naive": round(statistics.mean(naive_err)) if n else None,
        "range_pct": round(_quantile(pct_err, RANGE_QUANTILE) * 100, 1) if n else None,
        "beats_naive": n >= MIN_BACKTEST and statistics.mean(model_err) < statistics.mean(naive_err),
    }


def _quantile(values, q):
    s = sorted(values)
    if not s:
        return 0.0
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def forecast_one(name, unit, region, series, today=None):
    today = today or timezone.localdate()
    v = monthly(series)
    target = _midx(today) + 1
    y, m = _month_of(target)
    out = {"crop": name, "unit": unit, "region": region, "month": m, "year": y, "shown": False,
           "forecast": None, "low": None, "high": None, "reason": None, "backtest": None}
    past = [i for i in v if i <= _midx(today)]
    if not past:
        out["reason"] = "no_data"
        return out
    gap = target - max(past)
    if gap > MAX_FORECAST_GAP:
        out["reason"] = "old_data"
        return out
    known = {i: p for i, p in v.items() if i <= _midx(today)}
    bt = backtest(known, gap)
    out["backtest"] = {**bt, "gap_months": gap, "min_points": MIN_BACKTEST}
    f = _seasonal_trend(known, target, gap)
    if f is None:
        out["reason"] = "no_last_year"
        return out
    if not bt["beats_naive"]:
        out["reason"] = "not_better_than_last_year" if bt["points"] >= MIN_BACKTEST else "short_history"
        return out
    spread = bt["range_pct"] / 100
    out.update(shown=True, forecast=round(f), low=max(0, round(f * (1 - spread))), high=round(f * (1 + spread)),
               last_year=known[target - 12])
    return out


def forecasts(crop=None, region=None):
    """Every crop and region (or the ones asked for). Only pairs whose backtest beats the naive
    guess carry numbers; the rest say why not."""
    rule = "shown only when its past error is smaller than using last year's price for the same month"
    name = crop_name(crop) if crop else None
    unit = main_unit(name) if name else None
    if name and not unit:
        return {"rule": rule, "forecasts": []}
    rows = [forecast_one(c, u, g, series) for (c, u, g), series in daily_prices(name, region=region, unit=unit).items()]
    rows.sort(key=lambda r: (not r["shown"], r["crop"], r["region"]))
    return {"rule": rule, "forecasts": rows}


# ── 6. buyers waiting ───────────────────────────────────────────────────────

def buyers_waiting(owner, crop=None):
    from trade.models import BuyerRequest, Quotation

    crops = [crop_name(crop)] if crop else owner.crops()
    qs = BuyerRequest.objects.filter(status=BuyerRequest.Status.OPEN, deadline__gte=timezone.localdate()) \
        .exclude(buyer=owner.user)
    if owner.org:
        qs = qs.exclude(buyer_org=owner.org)
    quoted = set(Quotation.objects.filter(seller=owner.user, status=Quotation.Status.PENDING,
                                          buyer_request__isnull=False).values_list("buyer_request_id", flat=True))
    groups = {}
    for br in qs.order_by("deadline")[:500]:
        c = canonical_crop(br.product_name)
        if not c or c not in crops:
            continue
        g = groups.setdefault((c, br.region or ""), {
            "crop": c, "region": br.region, "buyers": set(), "requests": [], "quantity": defaultdict(int),
            "districts": []})
        g["buyers"].add(br.buyer_id)
        g["quantity"][br.unit] += br.quantity
        if br.district and br.district not in g["districts"]:
            g["districts"].append(br.district)
        g["requests"].append({"id": br.id, "product_name": br.product_name, "quantity": br.quantity, "unit": br.unit,
                              "district": br.district, "deadline": br.deadline.isoformat(),
                              "target_price": br.target_price, "quoted": br.id in quoted})
    out = []
    for g in groups.values():
        out.append({**g, "buyers": len(g["buyers"]), "quantity": dict(g["quantity"]), "districts": g["districts"][:3],
                    "request_count": len(g["requests"]), "requests": g["requests"][:20]})
    out.sort(key=lambda g: (-g["buyers"], g["crop"]))
    return {"crops": crops, "groups": out}


# ── 3. price alerts ─────────────────────────────────────────────────────────

def last_move(crop, unit, region):
    """(newest date, price, previous date, previous price) of a crop in a region, or None."""
    series = daily_prices(crop, region=region, unit=unit).get((crop, unit, region), [])
    if len(series) < 2:
        return None
    (d0, p0), (d1, p1) = series[-2], series[-1]
    return d1, p1, d0, p0


def alert_text(crop, region, pct, price, unit, stock):
    way = "up" if pct > 0 else "down"
    text = f"TundaGula: {crop} in {REGION_LABELS[region]} just went {way} {abs(pct)}% to UGX {price:,}/{unit}."
    if stock:
        text += f" You have {stock:,} {unit} in stock."
    return text


def send_price_move_alerts(today=None, send=None):
    """Tell every Premium watcher about a price move of at least their threshold, in the app and by
    SMS. Safe to run many times a day: one alert per person, crop and region a day, and never two
    for the same newest price. Returns how many alerts were made."""
    from django.db import IntegrityError, transaction

    from notifications.sms import send_sms

    from .models import PriceMoveAlert, PriceWatch

    send = send or send_sms
    today = today or timezone.localdate()
    oldest = today - timedelta(days=ALERT_MAX_AGE_DAYS)
    made = 0
    moves = {}
    for w in PriceWatch.objects.filter(is_active=True, user__is_active=True).select_related("user", "organization"):
        if not has_access(w.user, w.organization):
            continue
        unit = main_unit(w.crop)
        if not unit:
            continue
        owner = Owner(w.user, w.organization)
        for region in ([w.region] if w.region else REGIONS):
            key = (w.crop, unit, region)
            if key not in moves:
                moves[key] = last_move(*key)
            move = moves[key]
            if not move:
                continue
            d1, p1, d0, p0 = move
            pct = round(_pct(p1, p0))
            if d1 < oldest or abs(pct) < w.threshold_pct:
                continue
            already = PriceMoveAlert.objects.filter(user=w.user, crop=w.crop, region=region)
            if already.filter(sent_on=today).exists() or already.filter(unit=unit, price_date=d1).exists():
                continue
            stock = owner.stock_of(w.crop, unit)
            text = alert_text(w.crop, region, pct, p1, unit, stock)
            try:
                with transaction.atomic():
                    alert = PriceMoveAlert.objects.create(
                        watch=w, user=w.user, crop=w.crop, unit=unit, region=region, price=p1, previous_price=p0,
                        change_pct=pct, price_date=d1, previous_date=d0, stock_quantity=stock or None,
                        message=text[:320], sent_on=today)
            except IntegrityError:  # another run made it first
                continue
            made += 1
            if w.user.phone:
                send(w.user.phone, text)
                PriceMoveAlert.objects.filter(pk=alert.pk).update(sms_sent=True)
    return made


def known_crops():
    """Crops we have any price for, then the rest of the crop list."""
    priced = sorted({e["crop"] for e in current_prices()})
    return priced + [c for c in CROP_NAMES if c not in priced]
