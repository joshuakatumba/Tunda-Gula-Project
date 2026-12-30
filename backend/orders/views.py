import uuid
from django.db import transaction
from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action, api_view, permission_classes as perm
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from listings.models import Listing, PreHarvestPlan
from .models import Order, Rating, SubscriptionOrder
from .serializers import (
    DELIVERY_FEES,
    OrderSerializer,
    OrderCreateSerializer,
    PreorderCreateSerializer,
    RatingSerializer,
    SubscriptionOrderSerializer,
)


def _is_admin(user):
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser or getattr(user, "role", None) == "admin"))


QUOTE_FIRST = "Buying now goes through Request a quote: the seller confirms the price, you accept it, then you pay."


class OrderViewSet(viewsets.ModelViewSet):
    """
    /api/v1/orders/
    Direct PUT/PATCH/DELETE is disabled so status & pricing cannot be tampered with.
    """
    serializer_class = OrderSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Order.objects.none()
        if _is_admin(user):
            return Order.objects.all().select_related("buyer", "seller", "rating", "listing", "harvest_plan")
        if user.role == "seller":
            return Order.objects.filter(seller=user).select_related("buyer", "rating", "listing", "harvest_plan")
        return Order.objects.filter(buyer=user).select_related("seller", "rating", "listing", "harvest_plan")

    def get_serializer_class(self):
        if self.action == "create":
            return OrderCreateSerializer
        return OrderSerializer

    def create(self, request, *args, **kwargs):
        # Rule Q2: every marketplace order comes from an accepted quote. Nobody buys around one.
        return Response({"error": QUOTE_FIRST}, status=status.HTTP_410_GONE)

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        order = self.get_object()
        if order.seller != request.user and not _is_admin(request.user):
            return Response({"error": "Not your order"}, status=status.HTTP_403_FORBIDDEN)
        if order.status != "placed":
            return Response({"error": f"Cannot accept order in status '{order.status}'"}, status=status.HTTP_400_BAD_REQUEST)
        order.status = "accepted"
        order.accepted_at = timezone.now()
        order.save(update_fields=["status", "accepted_at"])

        from notifications.sms import send_sms
        send_sms(order.buyer.phone, f"Your order for {order.item_name} has been accepted by {order.seller.name}.")
        return Response(OrderSerializer(order).data)

    # Not named dispatch: that would replace the method Django calls for every request to this view.
    @action(detail=True, methods=["post"], url_path="dispatch", url_name="dispatch")
    def send_out(self, request, pk=None):
        order = self.get_object()
        if order.seller != request.user and not _is_admin(request.user):
            return Response({"error": "Not your order"}, status=status.HTTP_403_FORBIDDEN)
        if order.status not in ["placed", "accepted"]:
            return Response({"error": f"Cannot dispatch order in status '{order.status}'"}, status=status.HTTP_400_BAD_REQUEST)
        order.status = "out_for_delivery"
        mode = request.data.get("delivery_mode")
        if mode in [c[0] for c in Order.DeliveryMode.choices]:
            order.delivery_mode = mode
        order.save(update_fields=["status", "delivery_mode"])

        from notifications.sms import send_sms
        send_sms(order.buyer.phone, f"Your order for {order.item_name} is on the way via {order.delivery_mode}.")
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def deliver(self, request, pk=None):
        """Only the buyer (confirming receipt) or a platform admin can release escrow."""
        order = Order.objects.select_for_update().get(pk=self.get_object().pk)
        if order.buyer != request.user and not _is_admin(request.user):
            return Response(
                {"error": "Only the buyer or an administrator can confirm delivery and release escrow."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if order.status not in ["placed", "accepted", "out_for_delivery"]:
            return Response({"error": f"Order in status '{order.status}' cannot be marked as delivered."}, status=status.HTTP_400_BAD_REQUEST)
        if order.disputes.filter(status="open").exists():
            return Response({"error": "Cannot release escrow while an open dispute exists."}, status=status.HTTP_400_BAD_REQUEST)

        order.status = "delivered"
        order.delivered_at = timezone.now()
        order.save(update_fields=["status", "delivered_at"])

        from payments.models import Payment, Payout
        payment = Payment.objects.filter(order=order, status="held").first()
        net_amount = 0
        if payment:
            payment.status = "released"
            payment.save(update_fields=["status"])

            from payments.fees import rate_for, split_fee
            commission_rate = rate_for(order)
            gross_amount = payment.amount
            commission_amount, net_amount = split_fee(gross_amount, commission_rate)

            Payout.objects.get_or_create(
                order=order,
                defaults={
                    "seller": order.seller,
                    "gross_amount": gross_amount,
                    "commission_rate": commission_rate,
                    "commission_amount": commission_amount,
                    "net_amount": net_amount,
                    "status": "sent",
                    "payout_phone": order.seller.phone or "",
                    "sent_at": timezone.now(),
                },
            )

        from notifications.sms import send_sms
        send_sms(order.buyer.phone, f"Your order for {order.item_name} is marked delivered.")
        if payment and order.seller.phone:
            send_sms(order.seller.phone, f"Order {order.id} confirmed. Payout of UGX {net_amount:,} initiated.")
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=["post"])
    def rate(self, request, pk=None):
        order = self.get_object()
        if order.buyer != request.user:
            return Response({"error": "Not your order"}, status=status.HTTP_403_FORBIDDEN)
        if order.status != "delivered":
            return Response({"error": "Can only rate delivered orders"}, status=status.HTTP_400_BAD_REQUEST)
        if hasattr(order, "rating"):
            return Response({"error": "Already rated"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            stars = int(request.data.get("stars", 5))
        except (TypeError, ValueError):
            return Response({"error": "Stars must be an integer between 1 and 5."}, status=status.HTTP_400_BAD_REQUEST)
        if stars < 1 or stars > 5:
            return Response({"error": "Stars must be between 1 and 5."}, status=status.HTTP_400_BAD_REQUEST)

        rating = Rating.objects.create(
            order=order,
            buyer=request.user,
            seller=order.seller,
            stars=stars,
            comment=str(request.data.get("comment", ""))[:1000],
        )
        return Response(RatingSerializer(rating).data, status=status.HTTP_201_CREATED)


class RatingViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RatingSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        seller_id = self.request.query_params.get("seller")
        if seller_id:
            return Rating.objects.filter(seller_id=seller_id).select_related("buyer", "seller", "order")
        user = self.request.user
        if not user.is_authenticated:
            return Rating.objects.none()
        if user.role == "seller":
            return Rating.objects.filter(seller=user).select_related("buyer", "seller", "order")
        if user.role == "buyer":
            return Rating.objects.filter(buyer=user).select_related("buyer", "seller", "order")
        return Rating.objects.all().select_related("buyer", "seller", "order")

    @action(detail=False, methods=["get"])
    def summary(self, request):
        from accounts.models import User
        from django.db.models import Avg, Count

        seller_id = request.query_params.get("seller")
        seller = None
        if seller_id:
            seller = User.objects.filter(id=seller_id).first()
        elif request.user.is_authenticated and request.user.role == "seller":
            seller = request.user

        qs = Rating.objects.all()
        if seller:
            qs = qs.filter(seller=seller)

        agg = qs.aggregate(avg=Avg("stars"), count=Count("id"))
        repeat_buyers = qs.values("buyer").annotate(c=Count("id")).filter(c__gt=1).count() if seller else 0
        total_unique_buyers = qs.values("buyer").distinct().count() if seller else 0

        return Response({
            "avg_rating": round(agg["avg"] or 0, 1),
            "total_reviews": agg["count"] or 0,
            "repeat_buyers": repeat_buyers,
            "total_buyers": total_unique_buyers,
        })


@api_view(["POST"])
@perm([permissions.IsAuthenticated])
@transaction.atomic
def create_preorder(request):
    serializer = PreorderCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    plan = PreHarvestPlan.objects.select_for_update().get(pk=serializer.validated_data["harvest_plan"].pk)
    qty = serializer.validated_data["quantity"]
    if _is_admin(request.user):
        return Response({"error": "The admin account cannot buy or sell on the marketplace."}, status=status.HTTP_403_FORBIDDEN)
    if plan.seller == request.user:
        return Response({"error": "You cannot reserve your own harvest plan."}, status=status.HTTP_400_BAD_REQUEST)
    if plan.available < qty:
        return Response({"error": f"Only {plan.available} {plan.unit} available."}, status=status.HTTP_400_BAD_REQUEST)

    order = serializer.save(
        buyer=request.user,
        seller=plan.seller,
        harvest_plan=plan,
        item_name=plan.name,
        unit=plan.unit,
        price_per_unit=plan.price,
        deposit_percentage=plan.deposit_percentage,
        order_type="preorder",
        status="reserved",
    )
    plan.reserved += order.quantity
    plan.save(update_fields=["reserved"])
    return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@perm([permissions.IsAuthenticated])
@transaction.atomic
def batch_checkout(request):
    """
    POST /api/v1/orders/batch-checkout/ — retired. Buying goes through Request a quote (rule Q2).
    """
    return Response({"error": QUOTE_FIRST}, status=status.HTTP_410_GONE)


class SubscriptionOrderViewSet(viewsets.ModelViewSet):
    """B2B recurring weekly/monthly supply contracts — visible to both buyer and matched seller."""
    serializer_class = SubscriptionOrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.role == "seller":
            return SubscriptionOrder.objects.filter(listing__seller=user, is_active=True).select_related("listing", "buyer")
        return SubscriptionOrder.objects.filter(buyer=user).select_related("listing", "buyer")

    def perform_create(self, serializer):
        serializer.save(buyer=self.request.user)
