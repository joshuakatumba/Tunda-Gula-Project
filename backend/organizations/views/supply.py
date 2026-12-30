"""Supply-chain endpoints (Phase 3)."""

import csv
import io

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from config.features import FinancingGateMixin
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from notifications.sms import send_sms
from ..models import (
    BatchEvent,
    CollectionRecord,
    InputDistribution,
    InputStockMovement,
    PayoutRun,
)
from ..permissions import FIELD_ROLES, FINANCE_ROLES, OrgScopedMixin
from ..serializers import (
    CustomerSerializer,
    InputDistributionSerializer,
    InputItemSerializer,
    InputStockMovementSerializer,
    InspectionSerializer,
    OutgrowerSerializer,
    PayoutRunCreateSerializer,
    PayoutRunSerializer,
    ProcurementOrderSerializer,
)
from .core import OrgPagination


class _SoftDeleteMixin:
    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        self.audit(f"{self.audit_noun}.deactivated", instance, f"Deactivated {instance}")


class CustomerViewSet(_SoftDeleteMixin, OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = CustomerSerializer
    pagination_class = OrgPagination
    audit_noun = "customer"
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = self.org.customers.filter(is_active=True)
        q = self.request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(contact_person__icontains=q) | Q(district__icontains=q))
        return qs

    def perform_create(self, serializer):
        c = serializer.save(organization=self.org)
        self.audit("customer.added", c, f"Added customer {c.name}")

    def perform_update(self, serializer):
        c = serializer.save()
        self.audit("customer.updated", c, f"Updated customer {c.name}")


class InspectionViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin,
                        mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = InspectionSerializer
    pagination_class = OrgPagination
    write_roles = FIELD_ROLES

    def get_queryset(self):
        qs = self.org.inspections.select_related("batch", "inspector")
        if self.request.query_params.get("batch"):
            qs = qs.filter(batch_id=self.request.query_params["batch"])
        return qs

    def perform_create(self, serializer):
        ins = serializer.save(organization=self.org, inspector=self.request.user)
        parts = [f"Grade {ins.grade}", ins.get_result_display()]
        if ins.moisture_pct is not None:
            parts.append(f"moisture {ins.moisture_pct}%")
        BatchEvent.objects.create(batch=ins.batch, kind=BatchEvent.Kind.INSPECTED, created_by=self.request.user,
                                  summary="Quality inspection: " + ", ".join(parts))
        self.audit("inspection.recorded", ins, f"Inspected {ins.batch.batch_code}: {ins.result}")


class ProcurementViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = ProcurementOrderSerializer
    pagination_class = OrgPagination
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = self.org.procurement_orders.select_related("centre")
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs

    def perform_create(self, serializer):
        po = serializer.save(organization=self.org, created_by=self.request.user)
        self.audit("procurement.created", po, f"{po.target_kg:,} kg {po.crop_name} at UGX {po.price_per_kg:,}/kg")

    def perform_update(self, serializer):
        po = serializer.save()
        self.audit("procurement.updated", po, f"Procurement {po.crop_name}: {po.status}")


class PayoutRunViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Record one bulk payment covering many unpaid purchases."""

    serializer_class = PayoutRunSerializer
    pagination_class = OrgPagination
    read_roles = FINANCE_ROLES
    write_roles = FINANCE_ROLES

    def get_queryset(self):
        return self.org.payout_runs.select_related("created_by")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        ser = PayoutRunCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ids = set(ser.validated_data["records"])
        records = list(
            CollectionRecord.objects.select_for_update(of=("self",)).select_related("outgrower")
            .filter(organization=self.org, pk__in=ids, payout_status=CollectionRecord.PayoutStatus.PENDING)
        )
        if len(records) != len(ids):
            raise ValidationError({"records": "Some purchases were not found or are already paid. Refresh and try again."})

        method, ref = ser.validated_data["payment_method"], ser.validated_data["reference"].strip()
        run = PayoutRun.objects.create(
            organization=self.org, payment_method=method, reference=ref, created_by=request.user,
            total_amount=sum(r.net_payable for r in records), record_count=len(records),
        )
        now = timezone.now()
        messages = []
        for r in records:
            r.payout_status = CollectionRecord.PayoutStatus.PAID
            r.payment_method, r.payment_reference = method, ref
            r.paid_at, r.paid_by, r.payout_run = now, request.user, run
            messages.append((r.outgrower.phone,
                             f"{self.org.name}: payment of UGX {r.net_payable:,} for {r.weight_kg}kg {r.crop_name} recorded."))
        CollectionRecord.objects.bulk_update(
            records, ["payout_status", "payment_method", "payment_reference", "paid_at", "paid_by", "payout_run"]
        )
        self.audit("payout_run.recorded", run, f"Paid {run.record_count} purchases, UGX {run.total_amount:,}",
                   {"reference": ref, "method": method})
        transaction.on_commit(lambda: [send_sms(p, m) for p, m in messages])
        return Response(PayoutRunSerializer(run).data, status=status.HTTP_201_CREATED)


class InputItemViewSet(_SoftDeleteMixin, OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = InputItemSerializer
    pagination_class = OrgPagination
    audit_noun = "input_item"
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return self.org.input_items.filter(is_active=True).annotate(stock_total=Sum("movements__quantity"))

    def perform_create(self, serializer):
        item = serializer.save(organization=self.org)
        self.audit("input_item.added", item, f"Added input {item.name}")

    def perform_update(self, serializer):
        item = serializer.save()
        self.audit("input_item.updated", item, f"Updated input {item.name}")


class InputStockViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Stock ledger: receive stock and record adjustments."""

    serializer_class = InputStockMovementSerializer
    pagination_class = OrgPagination
    write_roles = FIELD_ROLES

    def get_queryset(self):
        qs = self.org.input_movements.select_related("item", "centre", "created_by")
        if self.request.query_params.get("item"):
            qs = qs.filter(item_id=self.request.query_params["item"])
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        item = serializer.validated_data["item"]
        qty = serializer.validated_data["quantity"]
        if qty < 0:
            on_hand = item.movements.aggregate(t=Sum("quantity"))["t"] or 0
            if on_hand + qty < 0:
                raise ValidationError({"quantity": f"Only {on_hand:,} {item.unit} in stock."})
        mv = serializer.save(organization=self.org, created_by=self.request.user)
        self.audit("input_stock.moved", mv, f"{mv.get_kind_display()}: {qty:+,} {item.unit} {item.name}")


class InputDistributionViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = InputDistributionSerializer
    pagination_class = OrgPagination
    write_roles = FIELD_ROLES

    def get_queryset(self):
        qs = self.org.input_distributions.select_related("item", "outgrower")
        params = self.request.query_params
        if params.get("outgrower"):
            qs = qs.filter(outgrower_id=params["outgrower"])
        if params.get("credit") == "1":
            qs = qs.filter(on_credit=True, credit_balance__gt=0)
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        item = serializer.validated_data["item"].__class__.objects.select_for_update().get(pk=serializer.validated_data["item"].pk)
        qty = serializer.validated_data["quantity"]
        on_hand = item.movements.aggregate(t=Sum("quantity"))["t"] or 0
        if qty > on_hand:
            raise ValidationError({"quantity": f"Only {on_hand:,} {item.unit} of {item.name} in stock."})
        total = qty * item.unit_cost
        on_credit = serializer.validated_data.get("on_credit", False)
        dist = serializer.save(
            organization=self.org, unit_cost=item.unit_cost, total_value=total,
            credit_balance=total if on_credit else 0, distributed_by=self.request.user,
        )
        InputStockMovement.objects.create(
            organization=self.org, item=item, centre=dist.centre, quantity=-qty,
            kind=InputStockMovement.Kind.DISTRIBUTION, note=f"To {dist.outgrower.full_name}", created_by=self.request.user,
        )
        self.audit("input.distributed", dist, f"{qty:,} {item.unit} {item.name} to {dist.outgrower.full_name}",
                   {"value": total, "on_credit": on_credit})
        if on_credit:
            msg = (f"{self.org.name}: you received {qty} {item.unit} {item.name} on credit worth UGX {total:,}. "
                   f"It will be deducted from your next produce payment.")
            phone = dist.outgrower.phone
            transaction.on_commit(lambda: send_sms(phone, msg))


class InputCreditView(FinancingGateMixin, OrgScopedMixin, APIView):
    """GET /org/<slug>/input-credit/ — outstanding input credit per farmer."""

    def get(self, request, org_slug=None):
        rows = (
            InputDistribution.objects.filter(organization=self.org, credit_balance__gt=0)
            .values("outgrower_id", "outgrower__full_name", "outgrower__phone", "outgrower__district")
            .annotate(outstanding=Sum("credit_balance"), issued=Sum("total_value"), items=Count("id"))
            .order_by("-outstanding")
        )
        outgrower = request.query_params.get("outgrower")
        if outgrower:
            rows = rows.filter(outgrower_id=outgrower)
        data = [
            {"outgrower": r["outgrower_id"], "name": r["outgrower__full_name"], "phone": r["outgrower__phone"],
             "district": r["outgrower__district"], "outstanding": r["outstanding"], "issued": r["issued"], "items": r["items"]}
            for r in rows
        ]
        return Response({"total_outstanding": sum(r["outstanding"] for r in data), "farmers": data})


IMPORT_COLUMNS = ["full_name", "phone", "nin", "gender", "district", "village", "primary_crop", "acreage", "gps_lat", "gps_lng", "consent_given"]
MAX_IMPORT_ROWS = 2000


class OutgrowerImportView(OrgScopedMixin, APIView):
    """
    POST /org/<slug>/outgrowers/import/  (multipart: file=<csv>, commit=0|1)
    commit=0 validates every row and returns errors; commit=1 imports only if all rows are valid.
    """

    parser_classes = [MultiPartParser, FormParser]
    write_roles = FIELD_ROLES

    def post(self, request, org_slug=None):
        upload = request.FILES.get("file")
        if not upload:
            raise ValidationError({"file": "Choose a CSV file to import."})
        if upload.size > 2 * 1024 * 1024:
            raise ValidationError({"file": "The file must be 2 MB or smaller."})
        try:
            text = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError({"file": "Save the file as CSV (UTF-8) and try again."})
        reader = csv.DictReader(io.StringIO(text))
        headers = [h.strip().lower() for h in (reader.fieldnames or [])]
        if "full_name" not in headers or "phone" not in headers:
            raise ValidationError({"file": "The CSV needs at least the columns full_name and phone."})

        rows, errors, seen_phones = [], [], set()
        ctx = {"org": self.org, "request": request}
        for i, raw in enumerate(reader, start=2):
            if i - 1 > MAX_IMPORT_ROWS:
                raise ValidationError({"file": f"Import at most {MAX_IMPORT_ROWS} farmers at a time."})
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
            data = {k: row[k] for k in IMPORT_COLUMNS if row.get(k)}
            if "consent_given" in data:
                data["consent_given"] = data["consent_given"].lower() in ("1", "yes", "true", "y")
            ser = OutgrowerSerializer(data=data, context=ctx)
            if not ser.is_valid():
                errors.append({"row": i, "errors": {k: v[0] if isinstance(v, list) else v for k, v in ser.errors.items()}})
                continue
            phone = ser.validated_data["phone"]
            if phone in seen_phones:
                errors.append({"row": i, "errors": {"phone": "Duplicate phone number in this file."}})
                continue
            seen_phones.add(phone)
            rows.append(ser)

        commit = str(request.data.get("commit", "0")) in ("1", "true")
        if not commit or errors:
            return Response({"valid": len(rows), "errors": errors[:200], "error_count": len(errors), "imported": 0})

        free = self.org.max_farmers - self.org.outgrowers.filter(is_active=True).count()
        if len(rows) > free:
            raise ValidationError({"file": f"Your plan has room for {free} more farmers; this file has {len(rows)}."})
        with transaction.atomic():
            for ser in rows:
                linked = User.objects.filter(phone=ser.validated_data["phone"]).first()
                ser.save(organization=self.org, linked_user=linked)
        self.audit("farmers.imported", summary=f"Imported {len(rows)} farmers from {upload.name}")
        return Response({"valid": len(rows), "errors": [], "error_count": 0, "imported": len(rows)}, status=status.HTTP_201_CREATED)


class MapView(OrgScopedMixin, APIView):
    """GET /org/<slug>/map/ — farmers with GPS and collection centres."""

    def get(self, request, org_slug=None):
        farmers = self.org.outgrowers.filter(is_active=True, gps_lat__isnull=False, gps_lng__isnull=False)
        return Response({
            "farmers": [
                {"id": f.id, "name": f.full_name, "crop": f.primary_crop, "acreage": float(f.acreage),
                 "lat": float(f.gps_lat), "lng": float(f.gps_lng), "district": f.district}
                for f in farmers[:3000]
            ],
            "centres": [{"id": c.id, "name": c.name, "district": c.district} for c in self.org.centres.all()],
            "district_counts": list(
                self.org.outgrowers.filter(is_active=True).values("district").annotate(n=Count("id")).order_by("-n")
            ),
        })
