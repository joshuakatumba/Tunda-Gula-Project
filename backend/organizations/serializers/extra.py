from rest_framework import serializers

from accounts.utils import clean_phone
from ..models import (
    CollectionCentre,
    Customer,
    FinancingProduct,
    InputDistribution,
    InputItem,
    InputStockMovement,
    Inspection,
    OrgDocument,
    Outgrower,
    PayoutRun,
    ProcurementOrder,
    Project,
    ProjectActivity,
    ServiceListing,
    ServiceRequest,
    SettlementAccount,
    TraceableBatch,
)
from .core import OrgRelatedField

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_DOC_EXT = {".pdf", ".jpg", ".jpeg", ".png"}


# ── Settings ─────────────────────────────────────────────────────────


class OrgDocumentSerializer(serializers.ModelSerializer):
    uploaded_by_name = serializers.CharField(source="uploaded_by.name", read_only=True, default="")
    is_kyc = serializers.BooleanField(read_only=True)

    class Meta:
        model = OrgDocument
        fields = ["id", "doc_type", "title", "file", "status", "expires_at", "review_note",
                  "is_kyc", "uploaded_by_name", "created_at"]
        read_only_fields = ["status", "review_note", "created_at"]

    def validate_file(self, f):
        import os
        if f.size > MAX_UPLOAD_BYTES:
            raise serializers.ValidationError("Files must be 10 MB or smaller.")
        if os.path.splitext(f.name)[1].lower() not in ALLOWED_DOC_EXT:
            raise serializers.ValidationError("Upload a PDF, JPG or PNG file.")
        return f


class SettlementAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = SettlementAccount
        fields = ["id", "kind", "provider", "account_name", "account_number", "branch", "is_default", "created_at"]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        if attrs.get("kind", getattr(self.instance, "kind", None)) == SettlementAccount.Kind.MOBILE_MONEY:
            number = clean_phone(attrs.get("account_number", getattr(self.instance, "account_number", "")))
            if len(number) != 13:
                raise serializers.ValidationError({"account_number": "Enter a valid Mobile Money number."})
            attrs["account_number"] = number
        return attrs


# ── Supply chain ─────────────────────────────────────────────────────


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ["id", "name", "contact_person", "phone", "email", "district", "country", "notes", "is_active", "created_at"]
        read_only_fields = ["is_active", "created_at"]

    def validate_phone(self, value):
        return clean_phone(value) if value else ""


class InspectionSerializer(serializers.ModelSerializer):
    batch = OrgRelatedField(queryset=TraceableBatch.objects.all())
    batch_code = serializers.CharField(source="batch.batch_code", read_only=True)
    crop_name = serializers.CharField(source="batch.crop_name", read_only=True)
    inspector_display = serializers.SerializerMethodField()

    class Meta:
        model = Inspection
        fields = ["id", "batch", "batch_code", "crop_name", "inspector_name", "inspector_display", "moisture_pct",
                  "foreign_matter_pct", "grade", "result", "notes", "inspected_at"]
        read_only_fields = ["inspected_at"]

    def get_inspector_display(self, obj):
        return obj.inspector_name or (obj.inspector.name if obj.inspector else "")

    def validate(self, attrs):
        for field in ("moisture_pct", "foreign_matter_pct"):
            v = attrs.get(field)
            if v is not None and not 0 <= v <= 100:
                raise serializers.ValidationError({field: "Enter a percentage between 0 and 100."})
        attrs["grade"] = (attrs.get("grade") or "A").upper()
        return attrs


class ProcurementOrderSerializer(serializers.ModelSerializer):
    centre = OrgRelatedField(queryset=CollectionCentre.objects.all(), required=False, allow_null=True)
    centre_name = serializers.CharField(source="centre.name", read_only=True, default="")
    fulfilled_kg = serializers.IntegerField(read_only=True)

    class Meta:
        model = ProcurementOrder
        fields = ["id", "crop_name", "category", "target_kg", "price_per_kg", "centre", "centre_name",
                  "deadline", "status", "notes", "fulfilled_kg", "created_at"]
        read_only_fields = ["created_at"]

    def validate_target_kg(self, v):
        if v <= 0:
            raise serializers.ValidationError("Target must be greater than zero.")
        return v


class PayoutRunCreateSerializer(serializers.Serializer):
    records = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=500)
    payment_method = serializers.ChoiceField(choices=[("mobile_money", "Mobile Money"), ("bank", "Bank"), ("cash", "Cash")])
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["payment_method"] != "cash" and not attrs.get("reference", "").strip():
            raise serializers.ValidationError({"reference": "Enter the bulk payment reference."})
        return attrs


class PayoutRunSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.name", read_only=True, default="")

    class Meta:
        model = PayoutRun
        fields = ["id", "payment_method", "reference", "total_amount", "record_count", "created_by_name", "created_at"]
        read_only_fields = fields


class InputItemSerializer(serializers.ModelSerializer):
    stock = serializers.SerializerMethodField()

    class Meta:
        model = InputItem
        fields = ["id", "name", "category", "unit", "unit_cost", "is_active", "stock", "created_at"]
        read_only_fields = ["created_at"]

    def get_stock(self, obj):
        return getattr(obj, "stock_total", None)


class InputStockMovementSerializer(serializers.ModelSerializer):
    item = OrgRelatedField(queryset=InputItem.objects.filter(is_active=True))
    centre = OrgRelatedField(queryset=CollectionCentre.objects.all(), required=False, allow_null=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_unit = serializers.CharField(source="item.unit", read_only=True)
    centre_name = serializers.CharField(source="centre.name", read_only=True, default="")
    created_by_name = serializers.CharField(source="created_by.name", read_only=True, default="")

    class Meta:
        model = InputStockMovement
        fields = ["id", "item", "item_name", "item_unit", "centre", "centre_name", "quantity", "kind", "note",
                  "created_by_name", "created_at"]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        kind, qty = attrs.get("kind"), attrs.get("quantity", 0)
        if kind == InputStockMovement.Kind.DISTRIBUTION:
            raise serializers.ValidationError({"kind": "Record distributions from the Input distributions page."})
        if kind == InputStockMovement.Kind.RECEIPT and qty <= 0:
            raise serializers.ValidationError({"quantity": "Received quantity must be greater than zero."})
        if qty == 0:
            raise serializers.ValidationError({"quantity": "Quantity cannot be zero."})
        return attrs


class InputDistributionSerializer(serializers.ModelSerializer):
    item = OrgRelatedField(queryset=InputItem.objects.filter(is_active=True))
    outgrower = OrgRelatedField(queryset=Outgrower.objects.filter(is_active=True))
    centre = OrgRelatedField(queryset=CollectionCentre.objects.all(), required=False, allow_null=True)
    project = OrgRelatedField(queryset=Project.objects.all(), required=False, allow_null=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_unit = serializers.CharField(source="item.unit", read_only=True)
    outgrower_name = serializers.CharField(source="outgrower.full_name", read_only=True)

    class Meta:
        model = InputDistribution
        fields = ["id", "item", "item_name", "item_unit", "outgrower", "outgrower_name", "centre", "project",
                  "quantity", "unit_cost", "total_value", "on_credit", "credit_balance", "distributed_at"]
        read_only_fields = ["unit_cost", "total_value", "credit_balance", "distributed_at"]

    def validate_quantity(self, v):
        if v <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return v


# ── Finance, projects, services ──────────────────────────────────────


class FinancingProductSerializer(serializers.ModelSerializer):
    financier_name = serializers.CharField(source="financier.name", read_only=True)
    financier_slug = serializers.CharField(source="financier.slug", read_only=True)

    class Meta:
        model = FinancingProduct
        fields = ["id", "financier_name", "financier_slug", "name", "kind", "min_amount", "max_amount",
                  "interest_rate_pct", "max_tenor_months", "description", "is_active", "created_at"]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        lo = attrs.get("min_amount", getattr(self.instance, "min_amount", 0))
        hi = attrs.get("max_amount", getattr(self.instance, "max_amount", 0))
        if lo > hi:
            raise serializers.ValidationError({"max_amount": "Maximum must be at least the minimum."})
        rate = attrs.get("interest_rate_pct")
        if rate is not None and not 0 <= rate <= 100:
            raise serializers.ValidationError({"interest_rate_pct": "Enter an annual rate between 0 and 100."})
        return attrs


class FinancingDecisionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[("under_review", "Under review"), ("approved", "Approved"), ("declined", "Declined")])
    decision_note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ProjectActivitySerializer(serializers.ModelSerializer):
    attendees = OrgRelatedField(queryset=Outgrower.objects.filter(is_active=True), many=True, required=False)
    attendee_count = serializers.SerializerMethodField()

    class Meta:
        model = ProjectActivity
        fields = ["id", "kind", "title", "date", "location", "notes", "attendees", "attendee_count", "created_at"]
        read_only_fields = ["created_at"]

    def get_attendee_count(self, obj):
        return obj.attendees.count()


class ServiceListingSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="organization.name", read_only=True)
    provider_verified = serializers.BooleanField(source="organization.is_verified", read_only=True)

    class Meta:
        model = ServiceListing
        fields = ["id", "provider_name", "provider_verified", "category", "title", "description", "price",
                  "price_unit", "district", "is_active", "created_at"]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        unit = attrs.get("price_unit", getattr(self.instance, "price_unit", "quote"))
        price = attrs.get("price", getattr(self.instance, "price", 0))
        if unit != "quote" and price <= 0:
            raise serializers.ValidationError({"price": "Enter a price, or choose 'on quotation'."})
        return attrs


class ServiceRequestSerializer(serializers.ModelSerializer):
    service_title = serializers.CharField(source="service.title", read_only=True)
    provider_name = serializers.CharField(source="service.organization.name", read_only=True)
    requester_name = serializers.CharField(source="requester.name", read_only=True)
    requester_phone = serializers.SerializerMethodField()

    class Meta:
        model = ServiceRequest
        fields = ["id", "service", "service_title", "provider_name", "requester_name", "requester_phone",
                  "message", "preferred_date", "status", "response_note", "created_at"]
        read_only_fields = ["status", "response_note", "created_at"]

    def get_requester_phone(self, obj):
        # Contact details are shared with the provider only once they accept.
        return obj.requester.phone if obj.status in ("accepted", "completed") else ""

    def validate_message(self, v):
        v = v.strip()
        if len(v) < 10:
            raise serializers.ValidationError("Describe what you need (at least 10 characters).")
        return v
