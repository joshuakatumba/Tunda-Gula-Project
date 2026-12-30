"""
/api/v1/market/insights/… — where and when to sell (Phase 3.1). Signed in only.

Add ?org=<slug> to see an organization's insights (its stock and plan); without it the
farmer's own. Every endpoint but the summary refuses with code "plan_feature_required"
when the plan does not include market_insights, before any number is worked out.
"""

from django.core.cache import cache
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from regions.districts import REGIONS

from . import insights
from .regional import cache_key

CACHE_SECONDS = 600


def _owner(request, check=True):
    from organizations.permissions import get_membership

    slug = request.query_params.get("org") or (request.data.get("org") if request.method == "POST" else "")
    slug = str(slug or "").strip()
    org = get_membership(request.user, slug).organization if slug else None
    if check and not insights.has_access(request.user, org):
        raise insights.refuse()
    return insights.Owner(request.user, org)


def _region(value, required=False):
    value = (value or "").strip().lower()
    if not value and not required:
        return None
    if value not in REGIONS:
        raise ValidationError({"region": "Choose Central, Eastern, Northern or Western."})
    return value


def _crop(request, required=True):
    crop = insights.crop_name((request.query_params.get("crop") or "")[:100])
    if required and not crop:
        raise ValidationError({"crop": "Choose a crop."})
    return crop or None


def _cached(kind, params, work):
    key = cache_key(f"insights:{kind}:{params}")
    data = cache.get(key)
    if data is None:
        data = work()
        cache.set(key, data, CACHE_SECONDS)
    return data


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def summary(request):
    """GET /market/insights/ — may I see insights, my home region and my crops in stock."""
    from .models import PriceMoveAlert

    owner = _owner(request, check=False)
    allowed = insights.has_access(request.user, owner.org)
    data = {"allowed": allowed, "scope": "organization" if owner.org else "account", "feature": insights.FEATURE,
            "home_region": owner.region, "crops": owner.crops(), "all_crops": insights.known_crops()}
    if allowed:
        data["stock"] = owner.stock()
        data["unread_alerts"] = PriceMoveAlert.objects.filter(user=request.user, read_at__isnull=True).count()
    return Response(data)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def where(request):
    """GET /market/insights/where/?crop=Beans[&quantity=2000][&from=western]"""
    owner = _owner(request)
    p = request.query_params
    try:
        qty = int(float(p.get("quantity") or 0)) or None
    except ValueError:
        raise ValidationError({"quantity": "Give the amount as a number."})
    if qty is not None and not 0 < qty <= 10_000_000:
        raise ValidationError({"quantity": "Give an amount between 1 and 10,000,000."})
    try:
        return Response(insights.where_to_sell(owner, _crop(request), qty, _region(p.get("from"))))
    except ValueError as e:
        raise ValidationError({"detail": str(e)})


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def when(request):
    """GET /market/insights/when/?crop=Pineapples&region=northern"""
    _owner(request)
    crop, region = _crop(request), _region(request.query_params.get("region"), required=True)
    return Response(_cached("when", f"{crop}:{region}", lambda: insights.season(crop, region)))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def trends(request):
    """GET /market/insights/trends/[?region=central] — crops rising or falling."""
    _owner(request)
    region = _region(request.query_params.get("region"))
    return Response(_cached("trends", f"{region}:{timezone.localdate()}", lambda: insights.trends(region)))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def forecast(request):
    """GET /market/insights/forecast/[?crop=Beans][&region=western] — next month, with its backtest."""
    _owner(request)
    crop, region = _crop(request, required=False), _region(request.query_params.get("region"))
    return Response(_cached("forecast", f"{crop}:{region}:{timezone.localdate():%Y-%m}",
                            lambda: insights.forecasts(crop, region)))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def buyers(request):
    """GET /market/insights/buyers/[?crop=Pineapples] — open buyer requests for my crops, by region."""
    owner = _owner(request)
    return Response(insights.buyers_waiting(owner, _crop(request, required=False)))


def _watch_row(w):
    return {"id": w.id, "crop": w.crop, "region": w.region, "threshold_pct": w.threshold_pct,
            "is_active": w.is_active, "created_at": w.created_at}


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated])
def watches(request):
    """GET/POST /market/insights/alerts/ — {crop, region?, threshold_pct?} turns an alert on."""
    from .models import PriceWatch

    owner = _owner(request)
    mine = PriceWatch.objects.filter(user=request.user, organization=owner.org)
    if request.method == "GET":
        return Response([_watch_row(w) for w in mine])
    d = request.data
    crop = insights.canonical_crop(str(d.get("crop") or "")[:100])
    if not crop:
        raise ValidationError({"crop": "Choose a crop we have prices for."})
    region = _region(d.get("region"))
    try:
        pct = int(d.get("threshold_pct") or insights.DEFAULT_THRESHOLD)
    except (TypeError, ValueError):
        raise ValidationError({"threshold_pct": "Give a whole number."})
    if not 1 <= pct <= 100:
        raise ValidationError({"threshold_pct": "Choose between 1% and 100%."})
    if mine.filter(is_active=True).count() >= 20 and not mine.filter(crop=crop, region=region).exists():
        raise ValidationError({"detail": "You can have up to 20 price alerts. Turn one off first."})
    w, made = mine.update_or_create(crop=crop, region=region, defaults={"threshold_pct": pct, "is_active": True,
                                                                        "organization": owner.org})
    return Response(_watch_row(w), status=status.HTTP_201_CREATED if made else status.HTTP_200_OK)


@api_view(["PATCH", "DELETE"])
@permission_classes([permissions.IsAuthenticated])
def watch(request, pk):
    """PATCH {is_active?, threshold_pct?} or DELETE /market/insights/alerts/<id>/ — my own alerts only."""
    from .models import PriceWatch

    w = get_object_or_404(PriceWatch, pk=pk, user=request.user)
    if request.method == "DELETE":
        w.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    if not insights.has_access(request.user, w.organization):
        raise insights.refuse()
    if "is_active" in request.data:
        w.is_active = bool(request.data["is_active"])
    if "threshold_pct" in request.data:
        try:
            pct = int(request.data["threshold_pct"])
        except (TypeError, ValueError):
            raise ValidationError({"threshold_pct": "Give a whole number."})
        if not 1 <= pct <= 100:
            raise ValidationError({"threshold_pct": "Choose between 1% and 100%."})
        w.threshold_pct = pct
    w.save(update_fields=["is_active", "threshold_pct"])
    return Response(_watch_row(w))


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def sent(request):
    """GET /market/insights/alerts/sent/ — the price alerts I was sent, newest first (in-app)."""
    from .models import PriceMoveAlert

    rows = PriceMoveAlert.objects.filter(user=request.user)[:50]
    return Response([{"id": a.id, "crop": a.crop, "unit": a.unit, "region": a.region, "price": a.price,
                      "previous_price": a.previous_price, "change_pct": a.change_pct, "price_date": a.price_date,
                      "stock_quantity": a.stock_quantity, "message": a.message, "sent_on": a.sent_on,
                      "read": a.read_at is not None} for a in rows])


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def sent_read(request):
    """POST /market/insights/alerts/sent/read/ — mark all my price alerts as seen."""
    from .models import PriceMoveAlert

    n = PriceMoveAlert.objects.filter(user=request.user, read_at__isnull=True).update(read_at=timezone.now())
    return Response({"marked": n})
