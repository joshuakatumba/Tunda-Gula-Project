from rest_framework import generics, permissions, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from .models import ReferencePrice, Category, PriceHistory
from .serializers import ReferencePriceSerializer, CategorySerializer

from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page


# Prices are the "live" ticker — keep the server cache very short so changes
# show up within seconds instead of an hour.
@method_decorator(cache_page(30), name='dispatch')
class ReferencePriceListView(generics.ListAPIView):
    """
    GET /api/v1/market/prices/
    Public — returns current market reference prices for the PriceRail ticker.
    """
    queryset = ReferencePrice.objects.all()
    serializer_class = ReferencePriceSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None  # Always return all prices


class IsAdminOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)


class CategoryViewSet(viewsets.ModelViewSet):
    """
    /api/v1/market/categories/        GET public · POST admin
    /api/v1/market/categories/<id>/   PATCH/DELETE admin
    """
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None

    def perform_create(self, serializer):
        serializer.save(order=Category.objects.count() + 1)


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def market_predictions(request):
    """
    GET /api/v1/market/predictions/
    Combines ReferencePrice momentum, PriceHistory, and upcoming PreHarvestPlan supply
    to produce realistic 14-day price direction signals.
    """
    from datetime import timedelta
    from django.utils import timezone
    from django.db.models import Sum
    from listings.models import PreHarvestPlan

    now = timezone.localdate()
    horizon = now + timedelta(days=21)
    upcoming_supply = {
        row["name"].lower(): row["total_qty"] or 0
        for row in PreHarvestPlan.objects.filter(is_active=True, expected_harvest__lte=horizon)
        .values("name")
        .annotate(total_qty=Sum("quantity") - Sum("reserved"))
    }

    predictions = []
    for ref in ReferencePrice.objects.all():
        supply_left = upcoming_supply.get(ref.name.lower(), 0)
        # Momentum + supply pressure heuristic
        projected_change = ref.week_change
        if supply_left >= 1000:
            projected_change -= 5
            signal = "dip"
        elif ref.week_change >= 4:
            signal = "rise"
        elif ref.week_change <= -4:
            signal = "dip"
        else:
            signal = "stable"

        projected_price = max(100, round(ref.price * (1 + projected_change / 100)))
        predictions.append({
            "crop": ref.name,
            "unit": ref.unit,
            "current_price": ref.price,
            "projected_price": projected_price,
            "projected_change_pct": projected_change,
            "signal": signal,
            "upcoming_supply": max(0, supply_left),
        })

    return Response(predictions)


# ── Regional prices and the profit calculator (Phase 2) ───────────────

@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def regional_prices(request):
    """
    GET /api/v1/market/regional/[?crop=Maize]
    Public. Every crop with its newest price in each region, each with its date and source.
    """
    from django.core.cache import cache
    from regions.districts import REGION_LABELS, REGIONS
    from .regional import cache_key, current_prices

    crop = (request.query_params.get("crop") or "").strip()[:100]
    key = cache_key(crop)
    crops = cache.get(key)
    if crops is None:
        crops = current_prices(crop or None)
        cache.set(key, crops, 300)
    return Response({"regions": [{"slug": r, "name": REGION_LABELS[r]} for r in REGIONS], "crops": crops})


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def profit_calculator(request):
    """
    GET /api/v1/market/profit/?crop=Pineapples&quantity=500&from=central&to=northern[&unit=piece]
    Public. The money left after transport, spoilage and our fee, at home and there.
    """
    from rest_framework.exceptions import ValidationError
    from .regional import profit

    p = request.query_params
    try:
        quantity = int(float(p.get("quantity") or 0))
    except ValueError:
        raise ValidationError({"quantity": "Give the amount as a number."})
    if quantity > 10_000_000:
        raise ValidationError({"quantity": "That amount is too large."})
    try:
        return Response(profit((p.get("crop") or "").strip()[:100], quantity, (p.get("from") or "").lower(),
                               (p.get("to") or "").lower(), (p.get("unit") or "").strip().lower() or None))
    except ValueError as e:
        raise ValidationError({"detail": str(e)})


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def transport_costs(request):
    """GET /api/v1/market/transport/ — the transport and spoilage figures the calculator uses."""
    from .models import CropSpoilage, TransportCost

    return Response({
        "routes": list(TransportCost.objects.values("from_region", "to_region", "cost_per_kg", "is_estimate",
                                                    "updated_at")),
        "spoilage": list(CropSpoilage.objects.values("crop", "spoilage_pct", "kg_per_unit", "is_estimate")),
    })


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def import_price_sheet(request):
    """POST /api/v1/market/regional/import/ (file=<csv>) — platform admins upload our price sheet."""
    from rest_framework.exceptions import PermissionDenied, ValidationError
    from accounts.permissions import is_platform_admin
    from .importers import SHEET_COLUMNS, parse_sheet, save_rows

    if not is_platform_admin(request.user):
        raise PermissionDenied("Only the platform team can import prices.")
    f = request.FILES.get("file")
    if not f:
        raise ValidationError({"file": f"Choose a CSV file with the columns: {SHEET_COLUMNS}."})
    if f.size > 2 * 1024 * 1024:
        raise ValidationError({"file": "The file is too large (2 MB at most)."})
    try:
        text = f.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValidationError({"file": "Save the sheet as CSV (UTF-8) and try again."})
    rows, errors = parse_sheet(text)
    made, changed = save_rows(rows)
    return Response({"created": made, "updated": changed, "skipped": len(errors), "errors": errors[:50]})
