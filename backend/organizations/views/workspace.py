"""Workspace-level endpoints: dashboard, search, documents, settlement accounts, wallet."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.limits import org_usage
from listings.models import Listing
from payments.models import Payout
from ..models import CollectionRecord, OrgDocument, SettlementAccount, Shipment
from ..permissions import FINANCE_ROLES, OrgScopedMixin
from ..serializers import OrgDocumentSerializer, SettlementAccountSerializer
from .core import OrgPagination


class DashboardView(OrgScopedMixin, APIView):
    """GET /org/<slug>/dashboard/ — everything the home screen needs in one request."""

    def get(self, request, org_slug=None):
        from trade.models import BuyerRequest, Inquiry, QuotationRequest
        from ..models import ProcurementOrder, ServiceRequest

        org = self.org
        today = timezone.localdate()
        since = timezone.now() - timedelta(days=30)

        pending_qs = org.collections.filter(payout_status=CollectionRecord.PayoutStatus.PENDING)
        unpaid = pending_qs.aggregate(n=Sum("net_payable"))
        unpaid_count = pending_qs.count()
        has_kyc = org.documents.filter(doc_type__in=OrgDocument.KYC_TYPES, status=OrgDocument.Status.APPROVED).exists()

        attention = []

        def add(kind, count, amount=None, path=""):
            if count:
                attention.append({"kind": kind, "count": count, "amount": amount, "path": path})

        add("unpaid_collections", unpaid_count, unpaid["n"] or 0, "scm/payouts")
        add("open_quotation_requests",
            QuotationRequest.objects.filter(seller_org=org, status=QuotationRequest.Status.OPEN).count(),
            path="marketplace/quotations")
        add("new_service_requests",
            ServiceRequest.objects.filter(service__organization=org, status=ServiceRequest.Status.NEW).count(),
            path="services/requests")
        add("stalled_shipments",
            org.shipments.filter(status=Shipment.Status.IN_TRANSIT, dispatched_at__lt=timezone.now() - timedelta(days=3)).count(),
            path="trace/shipments")
        add("procurement_due",
            org.procurement_orders.filter(status=ProcurementOrder.Status.OPEN, deadline__lte=today + timedelta(days=7)).count(),
            path="scm/procurement")
        add("documents_expiring",
            org.documents.filter(expires_at__isnull=False, expires_at__lte=today + timedelta(days=30)).count(),
            path="settings/kyc")
        if not has_kyc:
            attention.append({"kind": "kyc_missing", "count": 1, "amount": None, "path": "settings/kyc"})
        if org.plan_status == org.PlanStatus.PENDING_PAYMENT:
            attention.append({"kind": "plan_pending", "count": 1, "amount": None, "path": "settings/billing"})

        org_listings = Listing.objects.filter(organization=org)
        inquiries = (
            Inquiry.objects.filter(listing__organization=org, created_at__gte=since)
            .select_related("buyer", "listing")[:5]
        )
        buyer_requests = BuyerRequest.objects.filter(status=BuyerRequest.Status.OPEN, deadline__gte=today)
        if org.sells_categories:
            buyer_requests = buyer_requests.filter(category__in=org.sells_categories)
        buyer_requests = buyer_requests.exclude(buyer_org=org).select_related("buyer")[:5]

        suppliers = Listing.objects.none()
        if org.buys_categories:
            suppliers = (
                Listing.objects.filter(is_active=True, quantity__gt=0, category__in=org.buys_categories)
                .exclude(organization=org).select_related("seller").order_by("-created_at")[:5]
            )
        my_requests = BuyerRequest.objects.filter(buyer_org=org, status=BuyerRequest.Status.OPEN)[:5]

        collected_30d = org.collections.filter(collected_at__gte=since).aggregate(t=Sum("weight_kg"))["t"] or 0

        return Response({
            "checklist": {
                "profile": bool(org.phone and org.district and (org.tin_or_reg_no or org.description)),
                "first_purchase": org.collections.exists(),
                "first_batch": org.batches.exists(),
            },
            "kpis": {
                "farmers": org.outgrowers.filter(is_active=True).count(),
                "collected_kg_30d": collected_30d,
                "unpaid_ugx": unpaid["n"] or 0,
                "open_batches": org.batches.filter(is_closed=False).count(),
            },
            "attention": attention,
            "buyer_interest": {
                "views": org_listings.aggregate(v=Sum("views_count"))["v"] or 0,
                "inquiries": [
                    {"id": i.id, "kind": i.kind, "buyer": i.buyer.name, "product": i.listing.name, "created_at": i.created_at}
                    for i in inquiries
                ],
                "buyer_requests": [
                    {"id": r.id, "product": r.product_name, "quantity": r.quantity, "unit": r.unit,
                     "district": r.district, "deadline": r.deadline, "buyer": r.buyer.name}
                    for r in buyer_requests
                ],
            },
            "sourcing": {
                "suppliers": [
                    {"id": li.id, "slug": li.slug, "product": li.name, "seller": li.seller.name,
                     "district": li.district, "price": li.price, "unit": li.unit}
                    for li in suppliers
                ],
                "my_requests": [
                    {"id": r.id, "product": r.product_name, "quantity": r.quantity, "unit": r.unit,
                     "deadline": r.deadline, "quotes": r.quotations.count()}
                    for r in my_requests
                ],
            },
        })


class SearchView(OrgScopedMixin, APIView):
    """GET /org/<slug>/search/?q= — command palette results."""

    def get(self, request, org_slug=None):
        q = request.query_params.get("q", "").strip()
        if len(q) < 2:
            return Response([])
        org = self.org
        results = []
        for f in org.outgrowers.filter(is_active=True).filter(Q(full_name__icontains=q) | Q(phone__icontains=q))[:5]:
            results.append({"type": "farmer", "id": f.id, "label": f.full_name, "sub": f"{f.district} · {f.primary_crop}", "path": f"scm/farmers?open={f.id}"})
        for b in org.batches.filter(Q(batch_code__icontains=q) | Q(crop_name__icontains=q))[:5]:
            results.append({"type": "batch", "id": b.id, "label": b.batch_code, "sub": f"{b.crop_name} · {b.total_kg:,} kg", "path": f"trace/batches?open={b.id}"})
        for c in org.customers.filter(name__icontains=q)[:5]:
            results.append({"type": "customer", "id": c.id, "label": c.name, "sub": c.district, "path": "scm/customers"})
        for li in Listing.objects.filter(organization=org, name__icontains=q)[:5]:
            results.append({"type": "product", "id": li.id, "label": li.name, "sub": f"{li.quantity:,} {li.unit}", "path": "marketplace/products"})
        for p in org.projects.filter(title__icontains=q)[:5]:
            results.append({"type": "project", "id": p.id, "label": p.title, "sub": p.donor_or_partner, "path": f"projects/{p.id}"})
        return Response(results)


class DocumentViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = OrgDocumentSerializer
    pagination_class = OrgPagination
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        qs = self.org.documents.select_related("uploaded_by")
        kind = self.request.query_params.get("kind")
        if kind == "kyc":
            qs = qs.filter(doc_type__in=OrgDocument.KYC_TYPES)
        elif kind == "other":
            qs = qs.exclude(doc_type__in=OrgDocument.KYC_TYPES)
        return qs

    def perform_create(self, serializer):
        doc = serializer.save(organization=self.org, uploaded_by=self.request.user)
        self.audit("document.uploaded", doc, f"Uploaded {doc.title}")

    def perform_destroy(self, instance):
        self.audit("document.deleted", instance, f"Deleted {instance.title}")
        instance.file.delete(save=False)
        instance.delete()


class SettlementAccountViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = SettlementAccountSerializer
    read_roles = FINANCE_ROLES
    write_roles = FINANCE_ROLES
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    pagination_class = None

    def get_queryset(self):
        return self.org.settlement_accounts.all()

    @transaction.atomic
    def perform_create(self, serializer):
        first = not self.org.settlement_accounts.exists()
        acct = serializer.save(organization=self.org, is_default=serializer.validated_data.get("is_default") or first)
        self._single_default(acct)
        self.audit("settlement.added", acct, f"Added {acct.get_kind_display()} {acct.provider}")

    @transaction.atomic
    def perform_update(self, serializer):
        acct = serializer.save()
        self._single_default(acct)
        self.audit("settlement.updated", acct, f"Updated {acct.provider}")

    def perform_destroy(self, instance):
        self.audit("settlement.removed", instance, f"Removed {instance.provider}")
        instance.delete()

    def _single_default(self, acct):
        if acct.is_default:
            self.org.settlement_accounts.exclude(pk=acct.pk).update(is_default=False)


class WalletView(OrgScopedMixin, APIView):
    """GET /org/<slug>/wallet/ — marketplace proceeds for this organization's sales."""

    read_roles = FINANCE_ROLES

    def get(self, request, org_slug=None):
        payouts = Payout.objects.filter(order__seller_organization=self.org).select_related("order")
        totals = {
            status: payouts.filter(status=status).aggregate(t=Sum("net_amount"))["t"] or 0
            for status in ("pending", "sent", "failed")
        }
        default = self.org.settlement_accounts.filter(is_default=True).first()
        return Response({
            "pending_ugx": totals["pending"],
            "paid_out_ugx": totals["sent"],
            "failed_ugx": totals["failed"],
            "settlement_account": SettlementAccountSerializer(default).data if default else None,
            "recent": [
                {"id": p.id, "order": f"ORD-{p.order_id}", "item": p.order.item_name, "gross": p.gross_amount,
                 "commission": p.commission_amount, "net": p.net_amount, "status": p.status, "created_at": p.created_at}
                for p in payouts[:20]
            ],
        })



class UsageView(OrgScopedMixin, APIView):
    """GET /org/<slug>/usage/ — how much of each plan limit this organization has used."""

    def get(self, request, org_slug=None):
        return Response({"plan": self.org.plan, "usage": org_usage(self.org)})
