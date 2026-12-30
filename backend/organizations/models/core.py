import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from regions.models import HasRegion


PLAN_ORDER = ["starter", "premium", "enterprise"]

# Plans that no longer exist, and the plan that replaced each one (see organizations/plan_merge.py).
LEGACY_PLANS = {"growth": "premium", "prime": "premium"}

# Features unlocked by each plan. Higher plans include everything below them.
PLAN_FEATURES = {
    "starter": ["supply_chain", "traceability", "financing", "projects_join"],
    "premium": ["marketplace_selling", "projects_create", "analytics", "exports", "featured_products", "voice_records",
                "market_insights"],
    "enterprise": ["trace_branding"],
}


def features_for(plan):
    out = []
    for name in PLAN_ORDER[: PLAN_ORDER.index(plan) + 1]:
        out.extend(PLAN_FEATURES[name])
    return out


PLAN_LIMITS = {
    # ai_questions and voice count per calendar month; the rest are how many can exist at one time.
    "starter": {"members": 3, "farmers": 50, "centres": 2, "products": 0, "open_requests": 3,
                "ai_questions": 60, "voice": 60},
    "premium": {"members": 50, "farmers": 5000, "centres": 50, "products": 500, "open_requests": 200,
                "ai_questions": 10000, "voice": 10000},
    "enterprise": {"members": 500, "farmers": 100000, "centres": 1000, "products": 10000, "open_requests": 2000,
                   "ai_questions": 100000, "voice": 100000},
}


# Paths under /api/v1/org/ that an organization slug must never shadow.
RESERVED_SLUGS = {"trace", "financiers", "services", "service-requests", "national", "new", "public"}


class Organization(HasRegion, models.Model):
    class OrgType(models.TextChoices):
        COOPERATIVE = "cooperative", "Cooperative"
        EXPORTER = "exporter", "Agricultural Exporter"
        PROCESSOR = "processor", "Processor"
        NGO = "ngo", "NGO / Development Project"
        INPUT_SUPPLIER = "input_supplier", "Input Supplier"
        BULK_BUYER = "bulk_buyer", "Bulk Buyer"
        TRANSPORTER = "transporter", "Transporter"
        FINANCIER = "financier", "Financier (bank, SACCO, MFI)"
        SERVICE_PROVIDER = "service_provider", "Service provider"
        GOVERNMENT = "government", "Government agency"

    class Plan(models.TextChoices):
        STARTER = "starter", "Starter"
        PREMIUM = "premium", "Premium"
        ENTERPRISE = "enterprise", "Enterprise"

    name = models.CharField(max_length=200)
    org_type = models.CharField(max_length=24, choices=OrgType.choices, default=OrgType.COOPERATIVE)
    district = models.CharField(max_length=100, default="Wakiso")
    tin_or_reg_no = models.CharField(max_length=80, blank=True, default="")
    phone = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    description = models.TextField(blank=True, default="")
    website = models.URLField(blank=True, default="")
    address = models.CharField(max_length=255, blank=True, default="")
    logo = models.ImageField(upload_to="org_logos/", blank=True, null=True)
    brand_color = models.CharField(max_length=7, blank=True, default="", help_text="Hex colour for branded trace pages")
    buys_categories = models.JSONField(default=list, blank=True)
    sells_categories = models.JSONField(default=list, blank=True)

    class PlanStatus(models.TextChoices):
        ACTIVE = "active", "Active"
        PENDING_PAYMENT = "pending_payment", "Upgrade awaiting payment"
        SUSPENDED = "suspended", "Suspended"

    slug = models.SlugField(max_length=64, unique=True, null=True, blank=True)
    is_verified = models.BooleanField(default=False, help_text="KYB verified by platform staff")
    plan = models.CharField(max_length=20, choices=Plan.choices, default=Plan.STARTER)
    plan_status = models.CharField(max_length=20, choices=PlanStatus.choices, default=PlanStatus.ACTIVE)
    requested_plan = models.CharField(max_length=20, choices=Plan.choices, blank=True, default="")
    max_members = models.PositiveIntegerField(default=3)
    max_farmers = models.PositiveIntegerField(default=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_organizations"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.get_org_type_display()})"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:48] or "org"
            candidate = base if base not in RESERVED_SLUGS else f"{base}-org"
            while Organization.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base}-{uuid.uuid4().hex[:6]}"
            self.slug = candidate
        super().save(*args, **kwargs)

    @property
    def features(self):
        return features_for(self.plan)

    def has_feature(self, feature):
        return feature in self.features

    def apply_plan_limits(self, plan_name):
        plan_name = LEGACY_PLANS.get(plan_name, plan_name)
        if plan_name not in PLAN_LIMITS:
            raise ValueError(f"Unknown plan {plan_name!r}")
        limits = PLAN_LIMITS[plan_name]
        self.plan = plan_name
        self.max_members = limits["members"]
        self.max_farmers = limits["farmers"]


class OrgMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"
        CLERK = "clerk", "Collection Clerk"
        FIELD_OFFICER = "field_officer", "Field Officer"
        ACCOUNTANT = "accountant", "Accountant"
        VIEWER = "viewer", "Viewer"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="org_memberships")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.OWNER)
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_org_memberships"
        unique_together = [("organization", "user")]

    def __str__(self):
        return f"{self.user.name} @ {self.organization.name} ({self.role})"

    ADMIN_REFUSED = "The TundaGula admin account cannot join an organization's team."
    BUYER_REFUSED = "Business workspaces are for farmers and cooperatives. Buyers buy with their own account."

    def clean(self):
        from accounts.permissions import is_platform_admin
        from django.core.exceptions import ValidationError
        if self.is_active and self.user_id and is_platform_admin(self.user):
            raise ValidationError(self.ADMIN_REFUSED)
        if self.is_active and self.user_id and getattr(self.user, "role", None) == "buyer":
            raise ValidationError(self.BUYER_REFUSED)

    def save(self, *args, **kwargs):
        # Rule R3: the admin never holds an active membership, whichever path saves it.
        # Rule R3b: nor does a buyer; workspaces are for sellers only.
        self.clean()
        super().save(*args, **kwargs)


class Outgrower(HasRegion, models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="outgrowers")
    linked_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="outgrower_profiles",
    )
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    nin = models.CharField(max_length=20, blank=True, default="")
    district = models.CharField(max_length=100, default="Wakiso")
    village = models.CharField(max_length=120, blank=True, default="")
    primary_crop = models.CharField(max_length=100, default="Maize")
    acreage = models.DecimalField(max_digits=7, decimal_places=2, default=1.0)
    gps_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    gps_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    class Gender(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        UNDISCLOSED = "", "Not stated"

    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True, default="")
    consent_given = models.BooleanField(default=False, help_text="Farmer agreed to data processing (DPPA 2019)")
    consent_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_outgrowers"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "is_active"])]

    def __str__(self):
        return f"{self.full_name} ({self.primary_crop})"


class CollectionCentre(HasRegion, models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="centres")
    name = models.CharField(max_length=150)
    district = models.CharField(max_length=100, default="Wakiso")
    location_note = models.CharField(max_length=200, blank=True, default="")
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_centres",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_collection_centres"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.district})"


def _gen_batch_code():
    return f"TG-{timezone.now():%y%m}-{uuid.uuid4().hex[:6].upper()}"


class TraceableBatch(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="batches")
    batch_code = models.CharField(max_length=32, unique=True, default=_gen_batch_code)
    crop_name = models.CharField(max_length=120)
    category = models.CharField(max_length=20, default="Cereals")
    grade = models.CharField(max_length=5, default="A")
    total_kg = models.PositiveIntegerField(default=0)
    remaining_kg = models.PositiveIntegerField(default=0)
    is_closed = models.BooleanField(default=False, help_text="Closed batches stop accepting new collections")
    centre = models.ForeignKey(
        CollectionCentre,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="batches",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_traceable_batches"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.batch_code} — {self.crop_name} ({self.remaining_kg}/{self.total_kg} kg)"


class CollectionRecord(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="collections")
    centre = models.ForeignKey(CollectionCentre, on_delete=models.PROTECT, related_name="collections")
    outgrower = models.ForeignKey(Outgrower, on_delete=models.PROTECT, related_name="collections")
    batch = models.ForeignKey(
        TraceableBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="collections",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="recorded_collections",
    )
    crop_name = models.CharField(max_length=120)
    category = models.CharField(max_length=20, default="Cereals")
    grade = models.CharField(max_length=5, default="A")
    weight_kg = models.PositiveIntegerField()
    moisture_pct = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    procurement_order = models.ForeignKey(
        "organizations.ProcurementOrder", on_delete=models.SET_NULL, null=True, blank=True, related_name="collections"
    )
    payout_run = models.ForeignKey(
        "organizations.PayoutRun", on_delete=models.SET_NULL, null=True, blank=True, related_name="records"
    )
    price_per_kg = models.PositiveIntegerField()
    gross_amount = models.PositiveIntegerField(default=0)
    advance_deducted = models.PositiveIntegerField(default=0)
    class PayoutStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"

    class PaymentMethod(models.TextChoices):
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        BANK = "bank", "Bank transfer"
        CASH = "cash", "Cash"

    net_payable = models.PositiveIntegerField(default=0)
    payout_status = models.CharField(max_length=16, choices=PayoutStatus.choices, default=PayoutStatus.PENDING)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, blank=True, default="")
    payment_reference = models.CharField(max_length=100, blank=True, default="")
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="org_collection_payments",
    )
    collected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_collection_records"
        ordering = ["-collected_at"]
        indexes = [models.Index(fields=["organization", "payout_status"])]


class Project(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="projects")
    title = models.CharField(max_length=200)
    donor_or_partner = models.CharField(max_length=150, blank=True, default="")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    target_farmers = models.PositiveIntegerField(default=100)
    description = models.TextField(blank=True, default="")
    budget_ugx = models.PositiveBigIntegerField(default=0)
    partner_orgs = models.ManyToManyField(Organization, blank=True, related_name="partner_projects")
    status = models.CharField(max_length=20, default="active")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_projects"
        ordering = ["-created_at"]


class ProjectParticipation(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="participants")
    outgrower = models.ForeignKey(Outgrower, on_delete=models.CASCADE, related_name="project_participations")
    trained = models.BooleanField(default=False)
    inputs_received = models.BooleanField(default=False)
    notes = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tg_project_participations"
        unique_together = [("project", "outgrower")]


class Transporter(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="transporters")
    company_or_driver = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    vehicle_type = models.CharField(max_length=60, default="Motor truck")
    capacity_kg = models.PositiveIntegerField(default=2000)
    plate_number = models.CharField(max_length=30, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_transporters"
        ordering = ["-created_at"]


class Shipment(models.Model):
    class Status(models.TextChoices):
        ASSIGNED = "assigned", "Assigned"
        PICKED_UP = "picked_up", "Picked up"
        IN_TRANSIT = "in_transit", "In transit"
        DELIVERED = "delivered", "Delivered"

    # Shipments only move forward through these states.
    FLOW = [Status.ASSIGNED, Status.PICKED_UP, Status.IN_TRANSIT, Status.DELIVERED]

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="shipments")
    transporter = models.ForeignKey(Transporter, on_delete=models.PROTECT, related_name="shipments")
    batch = models.ForeignKey(TraceableBatch, on_delete=models.SET_NULL, null=True, blank=True, related_name="shipments")
    order = models.ForeignKey("orders.Order", on_delete=models.SET_NULL, null=True, blank=True, related_name="shipments")
    origin = models.CharField(max_length=150)
    destination = models.CharField(max_length=150)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ASSIGNED)
    notes = models.CharField(max_length=255, blank=True, default="")
    dispatched_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    received_by = models.CharField(max_length=150, blank=True, default="", help_text="Proof of delivery: receiver's name")
    delivery_note = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_shipments"
        ordering = ["-created_at"]

    def can_move_to(self, new_status):
        flow = [str(x) for x in self.FLOW]
        if new_status not in flow:
            return False
        return flow.index(new_status) > flow.index(self.status)


class FinancingApplication(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="financing_apps")
    order_or_contract_ref = models.CharField(max_length=120, blank=True, default="")
    requested_amount = models.PositiveIntegerField()
    purpose = models.CharField(max_length=255)
    partner_financier = models.CharField(max_length=150, blank=True, default="")
    product = models.ForeignKey(
        "organizations.FinancingProduct", on_delete=models.SET_NULL, null=True, blank=True, related_name="applications"
    )
    financier = models.ForeignKey(
        Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="received_financing_apps"
    )
    tenor_months = models.PositiveSmallIntegerField(default=6)
    decision_note = models.CharField(max_length=500, blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="financing_decisions"
    )
    evidence_snapshot = models.JSONField(default=dict, blank=True)
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_financing_applications"
        ordering = ["-created_at"]



class AuditEvent(models.Model):
    """Append-only record of every change made inside an organization workspace."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="audit_events")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="org_audit_events",
    )
    action = models.CharField(max_length=60)
    object_type = models.CharField(max_length=60, blank=True, default="")
    object_id = models.CharField(max_length=40, blank=True, default="")
    summary = models.CharField(max_length=255, blank=True, default="")
    data = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "tg_org_audit_events"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["organization", "-created_at"])]

    def __str__(self):
        return f"{self.action} by {self.actor_id} @ {self.organization_id}"

    def save(self, *args, **kwargs):
        # Rule R7: an audit line is written once and never changed.
        if not self._state.adding:
            raise PermissionError("Audit lines cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit lines cannot be deleted.")


class OrgDocument(models.Model):
    """KYC/KYB and other business documents uploaded by an organization."""

    class DocType(models.TextChoices):
        INCORPORATION = "incorporation", "Certificate of incorporation"
        TIN = "tin", "TIN certificate"
        TRADING_LICENCE = "trading_licence", "Trading licence"
        EXPORT_LICENCE = "export_licence", "Export licence"
        UNBS = "unbs", "UNBS certificate"
        ORGANIC = "organic", "Organic certificate"
        DIRECTOR_ID = "director_id", "Director national ID"
        CONTRACT = "contract", "Contract"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    KYC_TYPES = {"incorporation", "tin", "trading_licence", "export_licence", "director_id"}

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=24, choices=DocType.choices)
    title = models.CharField(max_length=150)
    file = models.FileField(upload_to="org_documents/%Y/%m/")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_org_documents"
        ordering = ["-created_at"]

    @property
    def is_kyc(self):
        return self.doc_type in self.KYC_TYPES


class SettlementAccount(models.Model):
    """Where an organization receives marketplace proceeds."""

    class Kind(models.TextChoices):
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        BANK = "bank", "Bank account"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="settlement_accounts")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    provider = models.CharField(max_length=80, help_text="MTN, Airtel or bank name")
    account_name = models.CharField(max_length=150)
    account_number = models.CharField(max_length=40)
    branch = models.CharField(max_length=80, blank=True, default="")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_settlement_accounts"
        ordering = ["-is_default", "-created_at"]
