"""
B2B trade API — /api/v1/trade/…

Buyer and seller sides of the marketplace: product pages, quotations, buyer
requests, inquiries, follows, likes, a server-side cart and messaging.
Seller-side actions on organization listings may be taken by the listing's
seller or by an owner, manager or clerk of the selling organization.
"""

import uuid
from collections import OrderedDict

from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from accounts.permissions import is_platform_admin
from activity.models import Event
from activity.record import record, record_search
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.limits import check_account, check_org
from config import throttles
from inventory.services import record_sale
from listings.models import Listing
from notifications.sms import send_sms
from orders.models import Order
from orders.ratings import seller_summary
from orders.serializers import DELIVERY_FEES, OrderSerializer
from organizations.models import OrgMembership, Organization
from organizations.permissions import record_audit
from regions.filters import by_place

from .models import (
    BuyerRequest, CartItem, Conversation, ConversationParticipant, Inquiry, ListingLike, Message,
    Quotation, QuotationRequest, SupplierRelation,
)
from .serializers import (
    BuyerRequestSerializer, CartItemSerializer, ConversationSerializer, InquirySerializer, ListingCardSerializer,
    ListingSpecSerializer, MessageSerializer, QuotationRequestSerializer, QuotationSerializer, QuoteCreateSerializer,
)

SELLER_ROLES = {"owner", "manager", "clerk"}


class TradePagination(PageNumberPagination):
    page_size = 24
    page_size_query_param = "page_size"
    max_page_size = 100


# ── helpers ─────────────────────────────────────────────────────────────────

def notify(phone, text):
    if phone:
        transaction.on_commit(lambda: send_sms(phone, text))


def acts_for_seller(user, seller_id, seller_org_id):
    if user.id == seller_id:
        return True
    return bool(seller_org_id) and OrgMembership.objects.filter(
        organization_id=seller_org_id, user=user, is_active=True, role__in=SELLER_ROLES
    ).exists()


def refuse_admin_trading(user):
    """The admin account belongs to the platform owners: it referees, it never buys or sells."""
    if is_platform_admin(user):
        raise PermissionDenied("The admin account cannot buy or sell on the marketplace.")


def seller_org_ids(user):
    return list(OrgMembership.objects.filter(user=user, is_active=True, role__in=SELLER_ROLES)
                .values_list("organization_id", flat=True))


def resolve_buyer_org(request):
    slug = request.data.get("buyer_org") or request.query_params.get("buyer_org")
    if not slug:
        return None
    m = OrgMembership.objects.select_related("organization").filter(
        organization__slug=slug, user=request.user, is_active=True).first()
    if not m:
        raise ValidationError({"buyer_org": "You are not a member of that organization."})
    return m.organization


def start_conversation(subject, listing, users, opening_from=None, opening_text=""):
    convo = Conversation.objects.create(subject=subject[:200], listing=listing)
    ConversationParticipant.objects.bulk_create(
        [ConversationParticipant(conversation=convo, user=u,
                                 last_read_at=timezone.now() if u == opening_from else None)
         for u in {u.id: u for u in users}.values()]
    )
    if opening_text:
        Message.objects.create(conversation=convo, sender=opening_from, body=opening_text[:4000])
    return convo


def public_listings():
    return (Listing.objects.filter(is_active=True, quantity__gt=0)
            .select_related("seller", "organization").prefetch_related("photos"))


def is_repeat_buyer(buyer, seller_id, seller_org_id):
    qs = Order.objects.filter(buyer=buyer, status=Order.Status.DELIVERED)
    qs = qs.filter(seller_organization_id=seller_org_id) if seller_org_id else qs.filter(seller_id=seller_id)
    return qs.exists()


# ── product browsing (public) ───────────────────────────────────────────────

SEARCH_FILTERS = ("category", "district", "incoterm", "certified", "verified", "min_price", "max_price", "month")


class ProductSearchView(APIView):
    """GET /trade/products/?q=&category=&region=&district=&incoterm=&certified=1&min_price=&max_price=&sort="""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        p = request.query_params
        qs = public_listings()
        if p.get("q"):
            q = p["q"].strip()[:80]
            qs = qs.filter(Q(name__icontains=q) | Q(description__icontains=q) | Q(organization__name__icontains=q))
        if p.get("category"):
            qs = qs.filter(category=p["category"])
        qs = by_place(qs, p)
        if p.get("incoterm"):
            qs = qs.filter(incoterm=p["incoterm"])
        if p.get("certified") == "1":
            qs = qs.exclude(certifications=[])
        if p.get("verified") == "1":
            qs = qs.filter(Q(organization__is_verified=True) | Q(seller__is_verified=True))
        try:
            if p.get("min_price"):
                qs = qs.filter(price__gte=int(p["min_price"]))
            if p.get("max_price"):
                qs = qs.filter(price__lte=int(p["max_price"]))
        except ValueError:
            raise ValidationError({"price": "Prices must be whole numbers."})
        if p.get("month"):
            try:
                month = int(p["month"])
            except ValueError:
                raise ValidationError({"month": "Month must be 1–12."})
            qs = qs.filter(Q(seasonality_months=[]) | Q(seasonality_months__contains=[month]))
        order = {"price": "price", "-price": "-price", "popular": "-views_count"}.get(p.get("sort"), "-created_at")
        qs = qs.order_by("-is_featured", order)
        pager = TradePagination()
        page = pager.paginate_queryset(qs, request, view=self)
        response = pager.get_paginated_response(ListingCardSerializer(page, many=True, context={"request": request}).data)
        record_search(request, p, pager.page.paginator.count, SEARCH_FILTERS)
        return response


class RailsView(APIView):
    """GET /trade/rails/ — featured, new and per-category counts for the marketplace home."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        today = timezone.localdate()
        base = public_listings()
        featured = base.filter(is_featured=True).filter(Q(featured_until__isnull=True) | Q(featured_until__gte=today))
        ctx = {"request": request}
        categories = (Listing.objects.filter(is_active=True, quantity__gt=0)
                      .values("category").annotate(count=Count("id")).order_by("-count"))
        return Response({
            "featured": ListingCardSerializer(featured.order_by("-views_count")[:12], many=True, context=ctx).data,
            "new": ListingCardSerializer(base.order_by("-created_at")[:12], many=True, context=ctx).data,
            "categories": list(categories),
            "open_requests": BuyerRequest.objects.filter(status=BuyerRequest.Status.OPEN, deadline__gte=today).count(),
        })


class ProductDetailView(APIView):
    """GET /trade/products/<slug>/ — product page with specs, seller, related items and viewer flags."""

    permission_classes = [permissions.AllowAny]

    def get(self, request, slug):
        listing = get_object_or_404(Listing.objects.select_related("seller", "organization", "batch")
                                    .prefetch_related("photos", "specs"), slug=slug, is_active=True)
        Listing.objects.filter(pk=listing.pk).update(views_count=F("views_count") + 1)
        ctx = {"request": request}
        data = ListingCardSerializer(listing, context=ctx).data
        org = listing.organization
        data.update({
            "description": listing.description,
            "photos": [request.build_absolute_uri(ph.image.url) for ph in listing.photos.all()],
            "specs": ListingSpecSerializer(listing.specs.all(), many=True).data,
            "views": listing.views_count + 1,
            "likes": listing.likes.count(),
            "trace_code": listing.batch.batch_code if listing.batch_id else "",
            "seller": {
                "id": listing.seller_id,
                "org_slug": org.slug if org else "",
                "name": org.name if org else listing.seller.name,
                "district": (org.district if org else listing.seller.district) or "",
                "region": org.region if org else listing.seller.region,
                "is_verified": org.is_verified if org else listing.seller.is_verified,
                "description": org.description if org else "",
                "member_since": (org.created_at if org else listing.seller.date_joined).year,
                "products": public_listings().filter(
                    Q(organization=org) if org else Q(seller=listing.seller, organization__isnull=True)).count(),
                "followers": SupplierRelation.objects.filter(supplier_id=listing.seller_id,
                                                             kind=SupplierRelation.Kind.FOLLOW).count(),
                "rating": seller_summary(listing.seller_id, listing.organization_id),
            },
        })
        related = public_listings().filter(category=listing.category).exclude(pk=listing.pk).order_by("-views_count")[:8]
        data["related"] = ListingCardSerializer(related, many=True, context=ctx).data
        user = request.user
        if user.is_authenticated:
            rels = set(SupplierRelation.objects.filter(user=user, supplier_id=listing.seller_id).values_list("kind", flat=True))
            data["viewer"] = {
                "liked": ListingLike.objects.filter(user=user, listing=listing).exists(),
                "following": SupplierRelation.Kind.FOLLOW in rels,
                "saved": SupplierRelation.Kind.SAVED in rels,
                "in_cart": CartItem.objects.filter(user=user, listing=listing).exists(),
                "is_seller": acts_for_seller(user, listing.seller_id, listing.organization_id),
            }
        record(request, Event.Kind.VIEW, listing=listing)
        return Response(data)


class LikeToggleView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, slug):
        listing = get_object_or_404(Listing, slug=slug, is_active=True)
        like, created = ListingLike.objects.get_or_create(user=request.user, listing=listing)
        if not created:
            like.delete()
        return Response({"liked": created, "likes": listing.likes.count()})


class SupplierToggleView(APIView):
    """POST /trade/suppliers/<user_id>/<follow|saved>/ toggles the relation."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, supplier_id, kind):
        if kind not in SupplierRelation.Kind.values:
            raise ValidationError({"kind": "Unknown relation."})
        if supplier_id == request.user.id:
            raise ValidationError({"detail": "You cannot follow yourself."})
        if not Listing.objects.filter(seller_id=supplier_id).exists():
            raise ValidationError({"detail": "Supplier not found."})
        rel, created = SupplierRelation.objects.get_or_create(user=request.user, supplier_id=supplier_id, kind=kind)
        if not created:
            rel.delete()
        return Response({kind: created})


class MySuppliersView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        rels = SupplierRelation.objects.filter(user=request.user).select_related("supplier")
        out = {}
        for r in rels:
            row = out.setdefault(r.supplier_id, {"id": r.supplier_id, "name": r.supplier.name,
                                                 "district": r.supplier.district, "region": r.supplier.region, "following": False, "saved": False})
            row["following" if r.kind == SupplierRelation.Kind.FOLLOW else "saved"] = True
        return Response(list(out.values()))


# ── quotations ──────────────────────────────────────────────────────────────

class QuotationRequestViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                              viewsets.GenericViewSet):
    """?box=sent (default) lists what I asked for; ?box=received lists what sellers I act for were asked."""

    serializer_class = QuotationRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = TradePagination
    throttle_classes = [throttles.Trade]

    def get_queryset(self):
        u = self.request.user
        qs = QuotationRequest.objects.select_related("buyer", "buyer_org", "seller", "seller_org", "listing")
        if self.action == "list":
            if self.request.query_params.get("box") == "received":
                return qs.filter(Q(seller=u) | Q(seller_org_id__in=seller_org_ids(u)))
            return qs.filter(buyer=u)
        return qs.filter(Q(buyer=u) | Q(seller=u) | Q(seller_org_id__in=seller_org_ids(u)))

    @transaction.atomic
    def perform_create(self, serializer):
        listing = serializer.validated_data["listing"]
        u = self.request.user
        refuse_admin_trading(u)
        if not listing.is_active:
            raise ValidationError({"listing": "This product is no longer available."})
        if acts_for_seller(u, listing.seller_id, listing.organization_id):
            raise ValidationError({"listing": "You cannot request a quotation on your own product."})
        if serializer.validated_data["quantity"] < listing.min_order_qty:
            raise ValidationError({"quantity": f"The minimum order is {listing.min_order_qty} {listing.unit}."})
        buyer_org = resolve_buyer_org(self.request)
        comment = serializer.validated_data.get("comment", "")
        convo = start_conversation(
            f"Quotation: {listing.name}", listing, [u, listing.seller], opening_from=u,
            opening_text=f"Requested a quotation for {serializer.validated_data['quantity']} {listing.unit}. {comment}".strip(),
        )
        qr = serializer.save(buyer=u, buyer_org=buyer_org, seller=listing.seller, seller_org=listing.organization,
                             product_name=listing.name, unit=listing.unit, conversation=convo)
        notify(listing.seller.phone, f"TundaGula: new quotation request for {qr.quantity} {qr.unit} of {qr.product_name}.")
        record(self.request, Event.Kind.QUOTE_REQUEST, listing=listing)

    def _seller_obj(self, pk):
        qr = get_object_or_404(self.get_queryset(), pk=pk)
        if not acts_for_seller(self.request.user, qr.seller_id, qr.seller_org_id):
            raise PermissionDenied("Only the seller can do this.")
        return qr

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def quote(self, request, pk=None):
        refuse_admin_trading(request.user)
        qr = self._seller_obj(pk)
        if qr.status not in (QuotationRequest.Status.OPEN, QuotationRequest.Status.QUOTED):
            raise ValidationError({"detail": "This request is closed."})
        s = QuoteCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        quotation = Quotation.objects.create(
            request=qr, listing=qr.listing, product_name=qr.product_name, seller=qr.seller, seller_org=qr.seller_org,
            buyer=qr.buyer, quantity=d.get("quantity") or qr.quantity, unit=qr.unit, unit_price=d["unit_price"],
            incoterm=d["incoterm"], valid_until=d["valid_until"], notes=d["notes"],
        )
        qr.status = QuotationRequest.Status.QUOTED
        qr.save(update_fields=["status"])
        if qr.conversation_id:
            Message.objects.create(conversation_id=qr.conversation_id, sender=request.user,
                                   body=f"Quotation sent: UGX {quotation.unit_price:,} per {quotation.unit}, "
                                        f"total UGX {quotation.total:,}, valid until {quotation.valid_until:%d %b %Y}.")
            Conversation.objects.filter(pk=qr.conversation_id).update(last_message_at=timezone.now())
        if qr.seller_org_id:
            record_audit(request, qr.seller_org, "quotation.sent", quotation, f"Quoted {quotation.product_name}")
        notify(qr.buyer.phone, f"TundaGula: you have a quotation for {quotation.product_name}. Total UGX {quotation.total:,}.")
        return Response(QuotationSerializer(quotation).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def decline(self, request, pk=None):
        qr = self._seller_obj(pk)
        if qr.status != QuotationRequest.Status.OPEN:
            raise ValidationError({"detail": "Only open requests can be declined."})
        qr.status = QuotationRequest.Status.DECLINED
        qr.save(update_fields=["status"])
        return Response(self.get_serializer(qr).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        qr = get_object_or_404(QuotationRequest, pk=pk, buyer=request.user)
        if qr.status not in (QuotationRequest.Status.OPEN, QuotationRequest.Status.QUOTED):
            raise ValidationError({"detail": "This request can no longer be cancelled."})
        qr.status = QuotationRequest.Status.CANCELLED
        qr.save(update_fields=["status"])
        qr.quotations.filter(status=Quotation.Status.PENDING).update(status=Quotation.Status.WITHDRAWN)
        return Response(self.get_serializer(qr).data)


class QuotationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """?box=received (default) lists quotations sent to me; ?box=sent lists those I or my organizations sent."""

    serializer_class = QuotationSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = TradePagination

    def get_queryset(self):
        u = self.request.user
        qs = Quotation.objects.select_related("seller", "seller_org", "buyer", "order")
        sent = Q(seller=u) | Q(seller_org_id__in=seller_org_ids(u))
        if self.action == "list":
            return qs.filter(sent) if self.request.query_params.get("box") == "sent" else qs.filter(buyer=u)
        return qs.filter(Q(buyer=u) | sent)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def accept(self, request, pk=None):
        refuse_admin_trading(request.user)
        found = get_object_or_404(Quotation.objects.only("id", "request_id"), pk=pk, buyer=request.user)
        if found.request_id:
            # Lock order: the request first, then the quote. Two accepts on one request queue here,
            # so at most one quote per request is ever accepted (rule Q5), with no deadlock.
            QuotationRequest.objects.select_for_update().filter(pk=found.request_id).first()
        q = Quotation.objects.select_for_update(of=("self",)).get(pk=found.pk)
        if q.request_id and QuotationRequest.objects.filter(pk=q.request_id).exclude(
                status__in=(QuotationRequest.Status.OPEN, QuotationRequest.Status.QUOTED)).exists():
            raise ValidationError({"detail": "This request is already closed."})
        if q.status != Quotation.Status.PENDING:
            raise ValidationError({"detail": "This quotation is no longer open."})
        if q.valid_until < timezone.localdate():
            raise ValidationError({"detail": "This quotation has expired. Ask the seller for a new one."})
        mode = request.data.get("delivery_mode") or Order.DeliveryMode.TRUCK
        if mode not in Order.DeliveryMode.values:
            raise ValidationError({"delivery_mode": "Choose a delivery mode."})
        buyer_org = resolve_buyer_org(request) or (q.request.buyer_org if q.request_id else None) or \
            (q.buyer_request.buyer_org if q.buyer_request_id else None)
        listing = Listing.objects.select_for_update().filter(pk=q.listing_id).first() if q.listing_id else None
        if listing and listing.quantity < q.quantity:
            raise ValidationError({"detail": f"Only {listing.quantity} {listing.unit} are now available."})
        order = Order.objects.create(
            buyer=request.user, seller=q.seller, listing=listing, item_name=q.product_name, quantity=q.quantity,
            unit=q.unit, price_per_unit=q.unit_price, delivery_mode=mode, delivery_fee=DELIVERY_FEES.get(mode, 0),
            order_type=Order.OrderType.ORDER, organization=buyer_org, seller_organization=q.seller_org,
            is_repeat_b2b=is_repeat_buyer(request.user, q.seller_id, q.seller_org_id),
            batch_ref=f"QT-{uuid.uuid4().hex[:10].upper()}",
        )
        if listing:
            # Rule V4: one sale line in the stock book, through the one stock door (same lock order).
            record_sale(order, listing, by=request.user)
        q.status, q.order = Quotation.Status.ACCEPTED, order
        q.save(update_fields=["status", "order"])
        transaction.on_commit(lambda: _record_sale_price(q.pk))
        if q.request_id:
            QuotationRequest.objects.filter(pk=q.request_id).update(status=QuotationRequest.Status.ACCEPTED)
            Quotation.objects.filter(request_id=q.request_id, status=Quotation.Status.PENDING).exclude(pk=q.pk) \
                .update(status=Quotation.Status.DECLINED)
        if q.seller_org_id:
            record_audit(request, q.seller_org, "quotation.accepted", q, f"Order #{order.pk} from quotation")
        notify(q.seller.phone, f"TundaGula: your quotation for {q.product_name} was accepted. Order #{order.pk}.")
        record(request, Event.Kind.PURCHASE, listing=listing,
               category=listing.category if listing else (q.buyer_request.category if q.buyer_request_id else ""))
        return Response({"quotation": QuotationSerializer(q).data, "order": OrderSerializer(order).data})

    @action(detail=True, methods=["post"])
    def decline(self, request, pk=None):
        q = get_object_or_404(Quotation, pk=pk, buyer=request.user, status=Quotation.Status.PENDING)
        q.status = Quotation.Status.DECLINED
        q.save(update_fields=["status"])
        return Response(self.get_serializer(q).data)

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        q = get_object_or_404(self.get_queryset(), pk=pk, status=Quotation.Status.PENDING)
        if not acts_for_seller(request.user, q.seller_id, q.seller_org_id):
            raise PermissionDenied("Only the seller can withdraw a quotation.")
        q.status = Quotation.Status.WITHDRAWN
        q.save(update_fields=["status"])
        return Response(self.get_serializer(q).data)


class BuyerRequestViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                          viewsets.GenericViewSet):
    """Open buyer requests are visible to signed-in users; ?mine=1 lists my own, including closed ones."""

    serializer_class = BuyerRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = TradePagination
    throttle_classes = [throttles.Trade]

    def get_queryset(self):
        qs = BuyerRequest.objects.select_related("buyer", "buyer_org")
        p = self.request.query_params
        if p.get("mine") == "1":
            return qs.filter(buyer=self.request.user)
        qs = qs.filter(Q(status=BuyerRequest.Status.OPEN, deadline__gte=timezone.localdate()) | Q(buyer=self.request.user))
        if p.get("category"):
            qs = qs.filter(category=p["category"])
        if p.get("q"):
            qs = qs.filter(product_name__icontains=p["q"][:80])
        return by_place(qs, p)

    @transaction.atomic
    def perform_create(self, serializer):
        refuse_admin_trading(self.request.user)
        org = resolve_buyer_org(self.request)
        if org:
            check_org(org, "open_requests")
        else:
            check_account(self.request.user, "open_requests")
        serializer.save(buyer=self.request.user, buyer_org=org)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        br = get_object_or_404(BuyerRequest, pk=pk, buyer=request.user)
        br.status = BuyerRequest.Status.CLOSED
        br.save(update_fields=["status"])
        return Response(self.get_serializer(br).data)

    @action(detail=True, methods=["get"])
    def quotations(self, request, pk=None):
        br = get_object_or_404(BuyerRequest, pk=pk, buyer=request.user)
        return Response(QuotationSerializer(br.quotations.select_related("seller", "seller_org"), many=True).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def respond(self, request, pk=None):
        """A seller answers with a quotation, optionally tied to one of their listings."""
        refuse_admin_trading(request.user)
        br = get_object_or_404(BuyerRequest, pk=pk, status=BuyerRequest.Status.OPEN)
        if br.deadline < timezone.localdate():
            raise ValidationError({"detail": "This request has passed its deadline."})
        if br.buyer_id == request.user.id:
            raise ValidationError({"detail": "You cannot quote on your own request."})
        s = QuoteCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        listing, seller_org = None, None
        if request.data.get("listing"):
            listing = get_object_or_404(Listing, pk=request.data["listing"], is_active=True)
            if not acts_for_seller(request.user, listing.seller_id, listing.organization_id):
                raise PermissionDenied("You can only quote with your own products.")
            seller_org = listing.organization
        elif request.data.get("seller_org"):
            m = OrgMembership.objects.select_related("organization").filter(
                organization__slug=request.data["seller_org"], user=request.user, is_active=True,
                role__in=SELLER_ROLES).first()
            if not m:
                raise PermissionDenied("You cannot quote for that organization.")
            seller_org = m.organization
        if Quotation.objects.filter(buyer_request=br, seller=request.user, status=Quotation.Status.PENDING).exists():
            raise ValidationError({"detail": "You already have a pending quotation on this request."})
        q = Quotation.objects.create(
            buyer_request=br, listing=listing, product_name=br.product_name, seller=request.user,
            seller_org=seller_org, buyer=br.buyer, quantity=d.get("quantity") or br.quantity, unit=br.unit,
            unit_price=d["unit_price"], incoterm=d["incoterm"], valid_until=d["valid_until"], notes=d["notes"],
        )
        notify(br.buyer.phone, f"TundaGula: new quotation on your request for {br.product_name}.")
        return Response(QuotationSerializer(q).data, status=status.HTTP_201_CREATED)


class InquiryCreateView(APIView):
    """POST /trade/inquiries/ — I'm interested, request sample, ask a question or request a meeting."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Trade]

    @transaction.atomic
    def post(self, request):
        refuse_admin_trading(request.user)
        s = InquirySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        listing = s.validated_data["listing"]
        u = request.user
        if acts_for_seller(u, listing.seller_id, listing.organization_id):
            raise ValidationError({"listing": "This is your own product."})
        kind = s.validated_data["kind"]
        if kind == Inquiry.Kind.MEETING:
            raise ValidationError({"kind": "Meetings are not arranged on TundaGula. Ask a question or request a quote."})
        label = Inquiry.Kind(kind).label
        text = s.validated_data.get("message", "").strip() or f"{label}: {listing.name}"
        if s.validated_data.get("preferred_date"):
            text += f"\nPreferred date: {s.validated_data['preferred_date']:%d %b %Y}"
        convo = start_conversation(f"{label}: {listing.name}", listing, [u, listing.seller], opening_from=u, opening_text=text)
        inquiry = s.save(buyer=u, seller=listing.seller, conversation=convo)
        notify(listing.seller.phone, f"TundaGula: {u.name} — {label.lower()} on {listing.name}. Reply in Messages.")
        return Response(InquirySerializer(inquiry).data, status=status.HTTP_201_CREATED)


# ── cart ────────────────────────────────────────────────────────────────────

class CartViewSet(viewsets.ModelViewSet):
    serializer_class = CartItemSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete"]
    pagination_class = None

    def get_queryset(self):
        return CartItem.objects.filter(user=self.request.user).select_related(
            "listing", "listing__seller", "listing__organization").prefetch_related("listing__photos")

    def _check(self, listing, qty):
        if not listing.is_active:
            raise ValidationError({"listing": "This product is no longer available."})
        if acts_for_seller(self.request.user, listing.seller_id, listing.organization_id):
            raise ValidationError({"listing": "You cannot buy your own product."})
        if listing.price_on_request:
            raise ValidationError({"listing": "This product is priced on request. Ask for a quotation instead."})
        if qty < listing.min_order_qty:
            raise ValidationError({"quantity": f"The minimum order is {listing.min_order_qty} {listing.unit}."})
        if qty > listing.quantity:
            raise ValidationError({"quantity": f"Only {listing.quantity} {listing.unit} available."})

    def list(self, request, *args, **kwargs):
        groups = OrderedDict()
        for item in self.get_queryset():
            lst = item.listing
            key = f"org-{lst.organization_id}" if lst.organization_id else f"user-{lst.seller_id}"
            g = groups.setdefault(key, {"seller": lst.organization.name if lst.organization_id else lst.seller.name,
                                        "items": [], "subtotal": 0})
            row = self.get_serializer(item).data
            g["items"].append(row)
            g["subtotal"] += row["line_total"]
        sellers = list(groups.values())
        return Response({"sellers": sellers, "total": sum(g["subtotal"] for g in sellers),
                         "count": sum(len(g["items"]) for g in sellers)})

    def create(self, request, *args, **kwargs):
        refuse_admin_trading(request.user)
        listing = get_object_or_404(Listing, pk=request.data.get("listing"))
        try:
            qty = int(request.data.get("quantity") or listing.min_order_qty)
        except (TypeError, ValueError):
            raise ValidationError({"quantity": "Enter a whole number."})
        item = CartItem.objects.filter(user=request.user, listing=listing).first()
        total = qty + (item.quantity if item else 0)
        self._check(listing, total)
        if item:
            item.quantity = total
            item.save(update_fields=["quantity"])
        else:
            item = CartItem.objects.create(user=request.user, listing=listing, quantity=qty)
        record(request, Event.Kind.CART_ADD, listing=listing)  # adding more of the same product counts too
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        item = self.get_object()
        try:
            qty = int(request.data.get("quantity"))
        except (TypeError, ValueError):
            raise ValidationError({"quantity": "Enter a whole number."})
        self._check(item.listing, qty)
        item.quantity = qty
        item.save(update_fields=["quantity"])
        return Response(self.get_serializer(item).data)

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def checkout(self, request):
        """Request quotes for everything in the cart: one quote request per product.

        Nothing is bought here. Each seller confirms a price, the buyer accepts a quote,
        and only then is an order made and paid for (rule Q2).
        """
        refuse_admin_trading(request.user)
        buyer_org = resolve_buyer_org(request)
        comment = str(request.data.get("comment") or "").strip()[:2000]
        items = list(CartItem.objects.filter(user=request.user).select_related("listing", "listing__seller")
                     .order_by("listing_id"))
        if not items:
            raise ValidationError({"detail": "Your cart is empty."})
        requests_made = []
        for item in items:
            listing = item.listing
            self._check(listing, item.quantity)
            if acts_for_seller(request.user, listing.seller_id, listing.organization_id):
                raise ValidationError({"detail": f"{listing.name} is your own product. Remove it from the cart."})
            convo = start_conversation(
                f"Quotation: {listing.name}", listing, [request.user, listing.seller], opening_from=request.user,
                opening_text=f"Requested a quotation for {item.quantity} {listing.unit}. {comment}".strip(),
            )
            qr = QuotationRequest.objects.create(
                listing=listing, product_name=listing.name, quantity=item.quantity, unit=listing.unit, comment=comment,
                buyer=request.user, buyer_org=buyer_org, seller=listing.seller, seller_org=listing.organization,
                conversation=convo,
            )
            requests_made.append(qr)
            record(request, Event.Kind.QUOTE_REQUEST, listing=listing)
            notify(listing.seller.phone, f"TundaGula: new quotation request for {qr.quantity} {qr.unit} of {qr.product_name}.")
        CartItem.objects.filter(pk__in=[i.pk for i in items]).delete()
        return Response({"requests": QuotationRequestSerializer(requests_made, many=True, context={"request": request}).data,
                         "count": len(requests_made)}, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def fee_preview(request):
    """What a seller receives for a quote total, using the same fee rules as payouts (F1-F3)."""
    from payments.fees import split_fee
    from payments.models import PlatformSettings
    try:
        total = int(request.query_params.get("total", 0))
    except (TypeError, ValueError):
        raise ValidationError({"total": "Enter a whole number."})
    if total < 0:
        raise ValidationError({"total": "Enter a whole number."})
    rate = PlatformSettings.load().commission_rate
    fee, receive = split_fee(total, rate)
    return Response({"total": total, "rate": str(rate), "fee": fee, "seller_receives": receive})


# ── messaging ───────────────────────────────────────────────────────────────

class ConversationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = ConversationSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = TradePagination

    def get_queryset(self):
        return (Conversation.objects.filter(participants__user=self.request.user)
                .select_related("listing").prefetch_related("participants__user").distinct())

    @action(detail=True, methods=["get", "post"])
    def messages(self, request, pk=None):
        convo = get_object_or_404(self.get_queryset(), pk=pk)
        ctx = {"request": request}
        if request.method == "POST":
            s = MessageSerializer(data=request.data, context=ctx)
            s.is_valid(raise_exception=True)
            msg = s.save(conversation=convo, sender=request.user)
            Conversation.objects.filter(pk=convo.pk).update(last_message_at=msg.created_at)
            ConversationParticipant.objects.filter(conversation=convo, user=request.user).update(last_read_at=msg.created_at)
            return Response(MessageSerializer(msg, context=ctx).data, status=status.HTTP_201_CREATED)
        ConversationParticipant.objects.filter(conversation=convo, user=request.user).update(last_read_at=timezone.now())
        msgs = convo.messages.select_related("sender").order_by("-created_at")[:200]
        return Response({"conversation": ConversationSerializer(convo, context=ctx).data,
                         "messages": MessageSerializer(reversed(list(msgs)), many=True, context=ctx).data})


class TradeSummaryView(APIView):
    """GET /trade/summary/ — badge counts for the workspace and marketplace header."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        u = request.user
        unread = 0
        for p in ConversationParticipant.objects.filter(user=u).only("conversation_id", "last_read_at"):
            qs = Message.objects.filter(conversation_id=p.conversation_id).exclude(sender=u)
            if p.last_read_at:
                qs = qs.filter(created_at__gt=p.last_read_at)
            unread += qs.count()
        orgs = seller_org_ids(u)
        return Response({
            "unread_messages": unread,
            "cart_items": CartItem.objects.filter(user=u).count(),
            "quotations_to_review": Quotation.objects.filter(buyer=u, status=Quotation.Status.PENDING,
                                                             valid_until__gte=timezone.localdate()).count(),
            "requests_to_quote": QuotationRequest.objects.filter(
                Q(seller=u) | Q(seller_org_id__in=orgs), status=QuotationRequest.Status.OPEN).count(),
        })


def _record_sale_price(quotation_id):
    """An accepted quote's unit price joins the regional prices (by crop and region).
    A price that cannot be recorded never undoes the sale."""
    import logging
    from market_data.importers import record_platform_sale

    try:
        record_platform_sale(Quotation.objects.select_related("listing", "seller").get(pk=quotation_id))
    except Exception:
        logging.getLogger(__name__).exception("Could not record the sale price of quotation %s", quotation_id)
