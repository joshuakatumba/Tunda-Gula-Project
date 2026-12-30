"""
Stock screens.

  /api/v1/inventory/stock/                     a farmer's own products and their stock left
  /api/v1/org/<slug>/stock/                    a cooperative's products and their stock left
  …/stock/<id>/harvest/   POST {quantity, note}   stock in  (harvest, or stock received)
  …/stock/<id>/loss/      POST {quantity, note}   stock out (lost or spoiled)
  …/stock/<id>/movements/ GET                     that product's stock book
  …/stock/movements/      GET ?product=<id>       the whole stock book
"""

from django.db.models import Max
from rest_framework import mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from accounts.permissions import is_platform_admin
from listings.models import Listing
from organizations.permissions import OrgScopedMixin

from .models import StockMovement
from .serializers import StockMovementSerializer, StockMoveSerializer, StockProductSerializer
from .services import STOCK_ROLES, can_move_stock, move_stock

Direction, Reason = StockMovement.Direction, StockMovement.Reason
HAND_MOVES = {"harvest": (Direction.IN, Reason.HARVEST), "loss": (Direction.OUT, Reason.LOSS)}


class StockPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class _StockActions(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = StockProductSerializer
    pagination_class = StockPagination
    lookup_value_regex = r"\d+"

    def products(self):
        raise NotImplementedError

    def get_queryset(self):
        return (self.products().annotate(last_change_at=Max("stock_movements__created_at"))
                .order_by("-is_active", "name", "id"))

    def after_move(self, line):
        pass

    def _move(self, request, kind):
        listing = self.get_object()
        if not can_move_stock(request.user, listing):
            raise PermissionDenied("Only the owner of this product can change its stock.")
        ser = StockMoveSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        direction, reason = HAND_MOVES[kind]
        line = move_stock(listing, direction=direction, reason=reason, quantity=ser.validated_data["quantity"],
                          by=request.user, note=ser.validated_data["note"])
        self.after_move(line)
        listing.last_change_at = line.created_at
        return Response({"product": StockProductSerializer(listing).data,
                         "movement": StockMovementSerializer(line).data}, status=201)

    @action(detail=True, methods=["post"])
    def harvest(self, request, *args, **kwargs):
        return self._move(request, "harvest")

    @action(detail=True, methods=["post"])
    def loss(self, request, *args, **kwargs):
        return self._move(request, "loss")

    def _page(self, qs):
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(StockMovementSerializer(page, many=True).data)

    def book(self):
        return StockMovement.objects.filter(listing__in=self.products()).select_related("listing", "created_by")

    @action(detail=True, methods=["get"], url_path="movements")
    def product_movements(self, request, *args, **kwargs):
        return self._page(self.book().filter(listing=self.get_object()))

    @action(detail=False, methods=["get"])
    def movements(self, request, *args, **kwargs):
        qs = self.book()
        product = request.query_params.get("product")
        if product and product.isdigit():
            qs = qs.filter(listing_id=int(product))
        return self._page(qs)


class FarmerStockViewSet(_StockActions):
    """A farmer's own products (not the ones they list for a cooperative)."""

    permission_classes = [permissions.IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if is_platform_admin(request.user):
            raise PermissionDenied("The admin account does not keep stock.")

    def products(self):
        return Listing.objects.filter(seller=self.request.user, organization__isnull=True)


class OrgStockViewSet(OrgScopedMixin, _StockActions):
    """A cooperative's products. Every member can look; owners, managers and clerks can change stock."""

    write_roles = STOCK_ROLES

    def products(self):
        return Listing.objects.filter(organization=self.org)

    def after_move(self, line):
        self.audit(f"stock.{line.reason}", line.listing,
                   f"{'+' if line.direction == Direction.IN else '−'}{line.quantity} {line.listing.unit} "
                   f"{line.listing.name} ({line.get_reason_display().lower()})",
                   {"quantity": line.quantity, "balance_after": line.balance_after})
