"""Supply-chain records: customers, inspections, procurement, payout runs and farm inputs."""

from django.conf import settings
from django.db import models
from django.db.models import Sum

from regions.models import HasRegion

from .core import CollectionCentre, Organization, Outgrower, Project, TraceableBatch


class Customer(HasRegion, models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="customers")
    name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=120, blank=True, default="")
    phone = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    district = models.CharField(max_length=100, blank=True, default="")
    country = models.CharField(max_length=60, default="Uganda")
    linked_org = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    notes = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_org_customers"
        ordering = ["name"]


class Inspection(models.Model):
    class Result(models.TextChoices):
        PASS = "pass", "Passed"
        CONDITIONAL = "conditional", "Passed with conditions"
        FAIL = "fail", "Failed"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="inspections")
    batch = models.ForeignKey(TraceableBatch, on_delete=models.CASCADE, related_name="inspections")
    inspector = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    inspector_name = models.CharField(max_length=120, blank=True, default="", help_text="External inspector, if any")
    moisture_pct = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    foreign_matter_pct = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    grade = models.CharField(max_length=5, default="A")
    result = models.CharField(max_length=12, choices=Result.choices, default=Result.PASS)
    notes = models.CharField(max_length=500, blank=True, default="")
    inspected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_org_inspections"
        ordering = ["-inspected_at"]


class ProcurementOrder(models.Model):
    """A purchasing target: buy N kg of a crop at a set price before a deadline."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="procurement_orders")
    crop_name = models.CharField(max_length=120)
    category = models.CharField(max_length=20, default="Cereals")
    target_kg = models.PositiveIntegerField()
    price_per_kg = models.PositiveIntegerField()
    centre = models.ForeignKey(CollectionCentre, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    deadline = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_procurement_orders"
        ordering = ["-created_at"]

    @property
    def fulfilled_kg(self):
        return self.collections.aggregate(t=Sum("weight_kg"))["t"] or 0


class PayoutRun(models.Model):
    """A batch of farmer payments recorded together (e.g. one bulk Mobile Money disbursement)."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="payout_runs")
    payment_method = models.CharField(max_length=20)
    reference = models.CharField(max_length=100, blank=True, default="")
    total_amount = models.PositiveBigIntegerField(default=0)
    record_count = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_payout_runs"
        ordering = ["-created_at"]


class InputItem(models.Model):
    class Category(models.TextChoices):
        SEED = "seed", "Seed / seedlings"
        FERTILIZER = "fertilizer", "Fertilizer"
        AGROCHEMICAL = "agrochemical", "Agrochemical"
        TOOL = "tool", "Tool / equipment"
        PACKAGING = "packaging", "Packaging"
        OTHER = "other", "Other"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="input_items")
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=16, choices=Category.choices, default=Category.SEED)
    unit = models.CharField(max_length=20, default="kg")
    unit_cost = models.PositiveIntegerField(default=0, help_text="UGX per unit")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_input_items"
        ordering = ["name"]


class InputStockMovement(models.Model):
    """Signed stock ledger: receipts are positive, distributions negative."""

    class Kind(models.TextChoices):
        RECEIPT = "receipt", "Stock received"
        DISTRIBUTION = "distribution", "Distributed to farmer"
        ADJUSTMENT = "adjustment", "Adjustment"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="input_movements")
    item = models.ForeignKey(InputItem, on_delete=models.PROTECT, related_name="movements")
    centre = models.ForeignKey(CollectionCentre, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    quantity = models.IntegerField()
    kind = models.CharField(max_length=14, choices=Kind.choices)
    note = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_input_movements"
        ordering = ["-created_at"]


class InputDistribution(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="input_distributions")
    item = models.ForeignKey(InputItem, on_delete=models.PROTECT, related_name="distributions")
    outgrower = models.ForeignKey(Outgrower, on_delete=models.PROTECT, related_name="input_distributions")
    centre = models.ForeignKey(CollectionCentre, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    project = models.ForeignKey(Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="input_distributions")
    quantity = models.PositiveIntegerField()
    unit_cost = models.PositiveIntegerField()
    total_value = models.PositiveBigIntegerField()
    on_credit = models.BooleanField(default=False)
    credit_balance = models.PositiveBigIntegerField(default=0, help_text="Unrecovered credit in UGX")
    distributed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    distributed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_input_distributions"
        ordering = ["-distributed_at"]
        indexes = [models.Index(fields=["organization", "outgrower", "credit_balance"])]
