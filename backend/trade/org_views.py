"""
Organization-side marketplace — /api/v1/org/<slug>/…

Products, sales and purchase orders, received quotation requests and
marketplace analytics for one organization. Listing and selling need the
Premium plan (marketplace_selling); so does featuring a product.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from rest_framework import mixins, parsers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from inventory.services import save_product_form
from listings.models import Listing
from orders.models import Order
from orders.serializers import BuyerRatingSerializer, OrderSerializer
from organizations.permissions import FINANCE_ROLES, OrgScopedMixin, check_plan_quota
from organizations.views.core import OrgPagination

from .models import Inquiry, ListingLike, QuotationRequest
from .serializers import OrgProductSerializer, QuotationRequestSerializer
from .views import notify

SELLER_ROLES = frozenset({"owner", "manager", "clerk"})
FEATURE_DAYS = 30


class OrgProductViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = OrgProductSerializer
    pagination_class = OrgPagination
    write_roles = SELLER_ROLES
    required_feature = "marketplace_selling"
    parser_classes = [parsers.JSONParser, parsers.MultiPartParser, parsers.FormParser]

    def get_queryset(self):
        qs = (Listing.objects.filter(organization=self.org).select_related("batch")
              .prefetch_related("specs", "likes").order_by("-created_at"))
        p = self.request.query_params
        if p.get("q"):
            qs = qs.filter(name__icontains=p["q"][:80])
        if p.get("status") == "active":
            qs = qs.filter(is_active=True)
        elif p.get("status") == "hidden":
            qs = qs.filter(is_active=False)
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        check_plan_quota(self.org, "products")
        listing = serializer.save(seller=self.request.user, organization=self.org,
                                  district=serializer.validated_data.get("district") or self.org.district)
        self.audit("product.created", listing, f"Listed {listing.name}")

    @transaction.atomic
    def perform_update(self, serializer):
        if serializer.validated_data.get("is_active") and not serializer.instance.is_active:
            check_plan_quota(self.org, "products")
        listing = save_product_form(serializer, self.request.user)
        self.audit("product.updated", listing, f"Updated {listing.name}")

    def perform_destroy(self, instance):
        # Orders and quotations keep pointing at the listing, so hide it instead of deleting.
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        self.audit("product.hidden", instance, f"Hid {instance.name}")

    @action(detail=True, methods=["post"])
    def feature(self, request, org_slug=None, pk=None):
        if not self.org.has_feature("featured_products"):
            raise PermissionDenied({"detail": "Featured products are part of the Premium plan.",
                                    "code": "plan_feature_required", "feature": "featured_products"})
        listing = self.get_object()
        if not listing.is_active:
            raise ValidationError({"detail": "Show the product before featuring it."})
        listing.is_featured = True
        listing.featured_until = timezone.localdate() + timedelta(days=FEATURE_DAYS)
        listing.save(update_fields=["is_featured", "featured_until"])
        self.audit("product.featured", listing, f"Featured {listing.name} until {listing.featured_until}")
        return Response(self.get_serializer(listing).data)


class OrgSalesOrderViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Orders placed with this organization. Sellers accept and dispatch; the buyer confirms delivery."""

    serializer_class = OrderSerializer
    pagination_class = OrgPagination
    write_roles = SELLER_ROLES

    FLOW = {"accept": (Order.Status.PLACED, Order.Status.ACCEPTED),
            "dispatch": (Order.Status.ACCEPTED, Order.Status.OUT_FOR_DELIVERY)}

    def get_queryset(self):
        qs = (Order.objects.filter(seller_organization=self.org)
              .select_related("buyer", "seller", "listing", "organization", "rating", "buyer_rating"))
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs.order_by("-placed_at")

    def _move(self, pk, step):
        with transaction.atomic():
            order = self.get_queryset().select_for_update(of=("self",)).get(pk=pk)
            src, dst = self.FLOW[step]
            if order.status != src:
                raise ValidationError({"detail": f"Only orders that are '{Order.Status(src).label}' can be moved."})
            order.status = dst
            fields = ["status"]
            if dst == Order.Status.ACCEPTED:
                order.accepted_at = timezone.now()
                fields.append("accepted_at")
            order.save(update_fields=fields)
            self.audit(f"order.{step}", order, f"Order #{order.pk} {Order.Status(dst).label.lower()}")
            notify(order.buyer.phone, f"TundaGula: order #{order.pk} for {order.item_name} — {Order.Status(dst).label}.")
        return Response(self.get_serializer(order).data)

    @action(detail=True, methods=["post"])
    def accept(self, request, org_slug=None, pk=None):
        return self._move(pk, "accept")

    @action(detail=True, methods=["post"], url_path="dispatch")
    def dispatch_order(self, request, org_slug=None, pk=None):
        return self._move(pk, "dispatch")

    @action(detail=True, methods=["post"], url_path="rate-buyer")
    def rate_buyer(self, request, org_slug=None, pk=None):
        """An owner, manager or clerk rates the buyer of a delivered order for the cooperative (rules T1-T6)."""
        from orders.ratings import rate_buyer
        order = self.get_object()
        rating = rate_buyer(order.pk, request.user, request.data)
        self.audit("order.buyer_rated", order, f"Rated the buyer of order #{order.pk}: {rating.stars} stars")
        return Response(BuyerRatingSerializer(rating).data, status=201)


class OrgPurchaseOrderViewSet(OrgScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Marketplace orders this organization placed as a buyer."""

    serializer_class = OrderSerializer
    pagination_class = OrgPagination

    def get_queryset(self):
        return Order.objects.filter(organization=self.org).select_related("seller", "listing").order_by("-placed_at")


class OrgQuotationRequestViewSet(OrgScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Quotation requests received on this organization's products. Quote via /trade/quotation-requests/<id>/quote/."""

    serializer_class = QuotationRequestSerializer
    pagination_class = OrgPagination

    def get_queryset(self):
        qs = QuotationRequest.objects.filter(seller_org=self.org).select_related("buyer", "buyer_org", "listing")
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs


class MarketplaceAnalyticsView(OrgScopedMixin, APIView):
    """GET /org/<slug>/marketplace/analytics/ — views, interest, conversion and sales trend."""

    read_roles = FINANCE_ROLES
    read_feature = "analytics"

    def get(self, request, org_slug=None):
        org = self.org
        since = timezone.now() - timedelta(days=30)
        products = Listing.objects.filter(organization=org)
        sales = Order.objects.filter(seller_organization=org).exclude(status=Order.Status.CANCELLED)
        recent = sales.filter(placed_at__gte=since)
        delivered_value = sum(o.quantity * o.price_per_unit for o in recent.filter(status=Order.Status.DELIVERED)
                              .only("quantity", "price_per_unit"))
        pipeline_value = sum(o.quantity * o.price_per_unit for o in recent.exclude(status=Order.Status.DELIVERED)
                             .only("quantity", "price_per_unit"))
        rfqs = QuotationRequest.objects.filter(seller_org=org, created_at__gte=since)
        inquiries = Inquiry.objects.filter(listing__organization=org, created_at__gte=since).count()
        views = products.aggregate(v=Sum("views_count", default=0))["v"]
        months = []
        start = (timezone.localdate().replace(day=1) - timedelta(days=150)).replace(day=1)
        by_month = {r["m"].strftime("%Y-%m"): r for r in sales.filter(placed_at__date__gte=start)
                    .annotate(m=TruncMonth("placed_at")).values("m").annotate(orders=Count("id"), qty=Sum("quantity"))}
        cursor = start
        for _ in range(6):
            key = cursor.strftime("%Y-%m")
            months.append({"month": key, "orders": by_month.get(key, {}).get("orders", 0)})
            cursor = (cursor + timedelta(days=32)).replace(day=1)
        top = products.filter(is_active=True).annotate(
            n_orders=Count("orders", filter=Q(orders__placed_at__gte=since)),
            n_rfq=Count("quotation_requests", filter=Q(quotation_requests__created_at__gte=since)),
        ).order_by("-views_count")[:5]
        interest = inquiries + rfqs.count()
        return Response({
            "products_active": products.filter(is_active=True).count(),
            "views_total": views,
            "likes_total": ListingLike.objects.filter(listing__organization=org).count(),
            "inquiries_30d": inquiries,
            "quotation_requests_30d": rfqs.count(),
            "quotation_requests_open": QuotationRequest.objects.filter(seller_org=org, status=QuotationRequest.Status.OPEN).count(),
            "orders_30d": recent.count(),
            "delivered_value_30d": delivered_value,
            "pipeline_value_30d": pipeline_value,
            "interest_to_order_pct": round(100 * recent.count() / interest, 1) if interest else None,
            "orders_by_month": months,
            "top_products": [{"id": p.id, "name": p.name, "slug": p.slug, "views": p.views_count,
                              "orders": p.n_orders, "rfqs": p.n_rfq} for p in top],
        })
