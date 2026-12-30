from rest_framework import serializers

from accounts.utils import clean_phone
from orders.models import Order
from django.utils import timezone

from ..models import (
    FinancingProduct,
    ProcurementOrder,
    AuditEvent,
    CollectionCentre,
    CollectionRecord,
    FinancingApplication,
    OrgMembership,
    Organization,
    Outgrower,
    Project,
    ProjectParticipation,
    Shipment,
    TraceableBatch,
    Transporter,
)


class OrgRelatedField(serializers.PrimaryKeyRelatedField):
    """
    Primary-key field limited to rows of the organization in serializer context.
    An id that belongs to another organization is rejected as "does not exist".
    """

    def get_queryset(self):
        qs = super().get_queryset()
        org = self.context.get("org")
        return qs.filter(organization=org) if org is not None else qs.none()


# ── Organization & team ──────────────────────────────────────────────


class OrganizationSerializer(serializers.ModelSerializer):
    member_count = serializers.SerializerMethodField()
    farmer_count = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()
    features = serializers.ListField(read_only=True)

    class Meta:
        model = Organization
        fields = [
            "id", "slug", "name", "org_type", "district", "region", "tin_or_reg_no",
            "phone", "email", "description", "website", "address", "logo", "brand_color",
            "buys_categories", "sells_categories", "is_verified",
            "plan", "plan_status", "requested_plan", "features",
            "max_members", "max_farmers", "member_count", "farmer_count",
            "my_role", "created_at",
        ]
        read_only_fields = [
            "slug", "is_verified", "plan", "plan_status", "requested_plan",
            "max_members", "max_farmers", "created_at",
        ]

    def validate_brand_color(self, value):
        import re
        if value and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise serializers.ValidationError("Use a hex colour like #2F6B2F.")
        return value

    def _validate_categories(self, value):
        from listings.models import Listing
        allowed = set(Listing.Category.values)
        bad = [v for v in value if v not in allowed]
        if bad:
            raise serializers.ValidationError(f"Unknown categories: {', '.join(bad)}")
        return sorted(set(value))

    def validate_buys_categories(self, value):
        return self._validate_categories(value)

    def validate_sells_categories(self, value):
        return self._validate_categories(value)

    def validate_name(self, value):
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError("Organization name must be at least 3 characters.")
        return value

    def validate_phone(self, value):
        return clean_phone(value) if value else ""

    def get_member_count(self, obj):
        return obj.memberships.filter(is_active=True).count()

    def get_farmer_count(self, obj):
        return obj.outgrowers.filter(is_active=True).count()

    def get_my_role(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        m = obj.memberships.filter(user=request.user, is_active=True).first()
        return m.role if m else None


class OrgMembershipSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.name", read_only=True)
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_phone = serializers.CharField(source="user.phone", read_only=True)

    class Meta:
        model = OrgMembership
        fields = ["id", "user", "user_name", "user_email", "user_phone", "role", "is_active", "joined_at"]
        read_only_fields = ["user", "is_active", "joined_at"]


class MemberInviteSerializer(serializers.Serializer):
    identifier = serializers.CharField(max_length=150, help_text="Email or phone of a registered user")
    role = serializers.ChoiceField(choices=OrgMembership.Role.choices, default=OrgMembership.Role.CLERK)


class SubscribeSerializer(serializers.Serializer):
    plan = serializers.ChoiceField(choices=Organization.Plan.choices)


# ── Supply chain ─────────────────────────────────────────────────────


class HidesContactDetails:
    """Blank personal contact details for roles that do not work with farmers or pay them."""

    private_fields = ()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if self.context.get("role") == OrgMembership.Role.VIEWER:
            data.update({f: "" for f in self.private_fields if f in data})
        return data


class OutgrowerSerializer(HidesContactDetails, serializers.ModelSerializer):
    private_fields = ("phone", "nin", "gps_lat", "gps_lng")

    class Meta:
        model = Outgrower
        fields = [
            "id", "linked_user", "full_name", "phone", "nin", "gender",
            "district", "region", "village", "primary_crop", "acreage",
            "gps_lat", "gps_lng", "consent_given", "consent_at", "is_active", "created_at",
        ]
        read_only_fields = ["linked_user", "consent_at", "is_active", "created_at"]

    def validate(self, attrs):
        consent = attrs.get("consent_given")
        if consent and not getattr(self.instance, "consent_given", False):
            attrs["consent_at"] = timezone.now()
        elif consent is False:
            attrs["consent_at"] = None
        return attrs

    def validate_full_name(self, value):
        value = " ".join(value.split())
        if len(value) < 3:
            raise serializers.ValidationError("Enter the farmer's full name.")
        return value

    def validate_phone(self, value):
        phone = clean_phone(value)
        if len(phone) != 13:
            raise serializers.ValidationError("Enter a valid Ugandan phone number.")
        org = self.context.get("org")
        dupes = Outgrower.objects.filter(organization=org, phone=phone, is_active=True)
        if self.instance:
            dupes = dupes.exclude(pk=self.instance.pk)
        if dupes.exists():
            raise serializers.ValidationError("A farmer with this phone number is already registered.")
        return phone

    def validate_nin(self, value):
        value = value.strip().upper()
        if not value:
            return ""
        org = self.context.get("org")
        dupes = Outgrower.objects.filter(organization=org, nin=value, is_active=True)
        if self.instance:
            dupes = dupes.exclude(pk=self.instance.pk)
        if dupes.exists():
            raise serializers.ValidationError("A farmer with this NIN is already registered.")
        return value

    def validate_acreage(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError("Acreage must be greater than zero.")
        return value


class CollectionCentreSerializer(serializers.ModelSerializer):
    manager_name = serializers.CharField(source="manager.name", read_only=True)

    class Meta:
        model = CollectionCentre
        fields = ["id", "name", "district", "region", "location_note", "manager", "manager_name", "created_at"]
        read_only_fields = ["manager", "created_at"]


class TraceableBatchSerializer(serializers.ModelSerializer):
    centre_name = serializers.CharField(source="centre.name", read_only=True)
    organization_name = serializers.CharField(source="organization.name", read_only=True)
    farmer_count = serializers.SerializerMethodField()

    class Meta:
        model = TraceableBatch
        fields = [
            "id", "organization_name", "batch_code",
            "crop_name", "category", "grade", "total_kg", "remaining_kg", "is_closed",
            "centre", "centre_name", "farmer_count", "created_at",
        ]
        read_only_fields = fields

    def get_farmer_count(self, obj):
        return obj.collections.values("outgrower").distinct().count()


class CollectionRecordSerializer(HidesContactDetails, serializers.ModelSerializer):
    private_fields = ("outgrower_phone",)

    centre = OrgRelatedField(queryset=CollectionCentre.objects.all())
    outgrower = OrgRelatedField(queryset=Outgrower.objects.filter(is_active=True))
    procurement_order = OrgRelatedField(queryset=ProcurementOrder.objects.filter(status="open"), required=False, allow_null=True)
    outgrower_name = serializers.CharField(source="outgrower.full_name", read_only=True)
    outgrower_phone = serializers.CharField(source="outgrower.phone", read_only=True)
    centre_name = serializers.CharField(source="centre.name", read_only=True)
    batch_code = serializers.CharField(source="batch.batch_code", read_only=True)
    recorded_by_name = serializers.CharField(source="recorded_by.name", read_only=True)
    paid_by_name = serializers.CharField(source="paid_by.name", read_only=True, default="")

    class Meta:
        model = CollectionRecord
        fields = [
            "id", "centre", "centre_name",
            "outgrower", "outgrower_name", "outgrower_phone",
            "batch", "batch_code", "crop_name", "category", "grade",
            "weight_kg", "moisture_pct", "procurement_order", "price_per_kg", "gross_amount", "advance_deducted",
            "net_payable", "payout_status", "payment_method", "payment_reference",
            "paid_at", "paid_by_name", "recorded_by_name", "collected_at",
        ]
        read_only_fields = [
            "batch", "gross_amount", "net_payable", "payout_status",
            "payment_method", "payment_reference", "paid_at", "collected_at",
        ]

    def validate_weight_kg(self, value):
        if value <= 0:
            raise serializers.ValidationError("Weight must be greater than zero.")
        return value

    def validate_price_per_kg(self, value):
        if value <= 0:
            raise serializers.ValidationError("Price per kg must be greater than zero.")
        return value

    def validate_grade(self, value):
        value = (value or "A").upper()
        if value not in {"A", "B", "C"}:
            raise serializers.ValidationError("Grade must be A, B or C.")
        return value

    def validate(self, attrs):
        gross = attrs["weight_kg"] * attrs["price_per_kg"]
        if attrs.get("advance_deducted", 0) > gross:
            raise serializers.ValidationError(
                {"advance_deducted": "Advance deducted cannot be more than the gross amount."}
            )
        return attrs


class CollectionPaymentSerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=CollectionRecord.PaymentMethod.choices)
    payment_reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        method = attrs["payment_method"]
        if method != CollectionRecord.PaymentMethod.CASH and not attrs.get("payment_reference", "").strip():
            raise serializers.ValidationError(
                {"payment_reference": "Enter the transaction reference for Mobile Money or bank payments."}
            )
        attrs["payment_reference"] = attrs.get("payment_reference", "").strip()
        return attrs


class BatchPublishSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)
    price = serializers.IntegerField(min_value=1, help_text="Price per kg in UGX")


# ── Projects ─────────────────────────────────────────────────────────


class ProjectParticipationSerializer(serializers.ModelSerializer):
    outgrower = OrgRelatedField(queryset=Outgrower.objects.filter(is_active=True))
    outgrower_name = serializers.CharField(source="outgrower.full_name", read_only=True)
    outgrower_district = serializers.CharField(source="outgrower.district", read_only=True)

    class Meta:
        model = ProjectParticipation
        fields = ["id", "outgrower", "outgrower_name", "outgrower_district", "trained", "inputs_received", "notes", "updated_at"]
        read_only_fields = ["updated_at"]


class ProjectSerializer(serializers.ModelSerializer):
    participant_count = serializers.SerializerMethodField()
    trained_count = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id", "title", "donor_or_partner", "description", "budget_ugx",
            "start_date", "end_date", "target_farmers", "status",
            "participant_count", "trained_count", "owner_name", "is_owner", "created_at",
        ]
        read_only_fields = ["created_at"]

    owner_name = serializers.CharField(source="organization.name", read_only=True)
    is_owner = serializers.SerializerMethodField()

    def get_is_owner(self, obj):
        return obj.organization_id == getattr(self.context.get("org"), "id", None)

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "End date cannot be before the start date."})
        return attrs

    def get_participant_count(self, obj):
        return obj.participants.count()

    def get_trained_count(self, obj):
        return obj.participants.filter(trained=True).count()


# ── Logistics ────────────────────────────────────────────────────────


class TransporterSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transporter
        fields = ["id", "company_or_driver", "phone", "vehicle_type", "capacity_kg", "plate_number", "is_active", "created_at"]
        read_only_fields = ["is_active", "created_at"]

    def validate_phone(self, value):
        phone = clean_phone(value)
        if len(phone) != 13:
            raise serializers.ValidationError("Enter a valid Ugandan phone number.")
        return phone

    def validate_plate_number(self, value):
        return value.strip().upper()


class ShipmentSerializer(serializers.ModelSerializer):
    transporter = OrgRelatedField(queryset=Transporter.objects.filter(is_active=True))
    batch = OrgRelatedField(queryset=TraceableBatch.objects.all(), required=False, allow_null=True)
    order = OrgRelatedField(queryset=Order.objects.all(), required=False, allow_null=True)
    transporter_name = serializers.CharField(source="transporter.company_or_driver", read_only=True)
    batch_code = serializers.CharField(source="batch.batch_code", read_only=True, default="")

    class Meta:
        model = Shipment
        fields = [
            "id", "transporter", "transporter_name",
            "batch", "batch_code", "order", "origin", "destination",
            "status", "notes", "received_by", "delivery_note", "dispatched_at", "delivered_at", "created_at",
        ]
        read_only_fields = ["status", "received_by", "delivery_note", "dispatched_at", "delivered_at", "created_at"]

    def validate(self, attrs):
        if not attrs.get("batch") and not attrs.get("order"):
            raise serializers.ValidationError({"batch": "Choose the batch or order being shipped."})
        for field in ("origin", "destination"):
            attrs[field] = attrs.get(field, "").strip()
            if not attrs[field]:
                raise serializers.ValidationError({field: "This field is required."})
        return attrs


class ShipmentStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Shipment.Status.choices)
    received_by = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    delivery_note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["status"] == Shipment.Status.DELIVERED and not attrs.get("received_by", "").strip():
            raise serializers.ValidationError({"received_by": "Enter the name of the person who received the delivery."})
        return attrs


# ── Financing ────────────────────────────────────────────────────────


class FinancingApplicationSerializer(serializers.ModelSerializer):
    product = serializers.PrimaryKeyRelatedField(
        queryset=FinancingProduct.objects.filter(is_active=True), required=False, allow_null=True
    )
    product_name = serializers.CharField(source="product.name", read_only=True, default="")
    financier_name = serializers.CharField(source="financier.name", read_only=True, default="")
    applicant_name = serializers.CharField(source="organization.name", read_only=True)

    class Meta:
        model = FinancingApplication
        fields = [
            "id", "applicant_name", "order_or_contract_ref", "requested_amount", "tenor_months",
            "purpose", "product", "product_name", "financier_name", "partner_financier",
            "evidence_snapshot", "status", "decision_note", "decided_at", "created_at",
        ]
        read_only_fields = ["evidence_snapshot", "status", "decision_note", "decided_at", "created_at"]

    def validate(self, attrs):
        product = attrs.get("product")
        if product:
            amount = attrs.get("requested_amount", 0)
            if not product.min_amount <= amount <= product.max_amount:
                raise serializers.ValidationError(
                    {"requested_amount": f"{product.name} lends UGX {product.min_amount:,} to {product.max_amount:,}."}
                )
            if attrs.get("tenor_months", 6) > product.max_tenor_months:
                raise serializers.ValidationError({"tenor_months": f"Maximum tenor is {product.max_tenor_months} months."})
        elif not attrs.get("partner_financier", "").strip():
            raise serializers.ValidationError({"product": "Choose a financing product or name the financier."})
        return attrs

    def validate_requested_amount(self, value):
        if value < 100_000:
            raise serializers.ValidationError("The minimum financing request is UGX 100,000.")
        return value

    def validate_purpose(self, value):
        value = value.strip()
        if len(value) < 10:
            raise serializers.ValidationError("Describe what the financing is for (at least 10 characters).")
        return value


# ── Audit ────────────────────────────────────────────────────────────


class AuditEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.name", read_only=True, default="")

    class Meta:
        model = AuditEvent
        fields = ["id", "actor_name", "action", "object_type", "object_id", "summary", "data", "created_at"]
        read_only_fields = fields
