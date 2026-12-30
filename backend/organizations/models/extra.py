"""Traceability events, financing products, project activities and services."""

from django.conf import settings
from django.db import models

from regions.models import HasRegion

from .core import Organization, Outgrower, Project, TraceableBatch


class BatchEvent(models.Model):
    """Timeline entry for a batch, shown on the public trace page."""

    class Kind(models.TextChoices):
        COLLECTED = "collected", "Produce collected"
        INSPECTED = "inspected", "Quality inspected"
        LISTED = "listed", "Listed on marketplace"
        CLOSED = "closed", "Batch closed"
        SHIPPED = "shipped", "Shipment update"
        NOTE = "note", "Note"

    batch = models.ForeignKey(TraceableBatch, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    summary = models.CharField(max_length=255)
    is_public = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_batch_events"
        ordering = ["created_at"]


class FinancingProduct(models.Model):
    class Kind(models.TextChoices):
        INPUT_LOAN = "input_loan", "Input loan"
        TRADE_FINANCE = "trade_finance", "Trade finance"
        INVOICE_DISCOUNTING = "invoice_discounting", "Invoice discounting"
        WORKING_CAPITAL = "working_capital", "Working capital"
        ASSET_FINANCE = "asset_finance", "Asset finance"

    financier = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="financing_products")
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    min_amount = models.PositiveBigIntegerField(default=500_000)
    max_amount = models.PositiveBigIntegerField(default=50_000_000)
    interest_rate_pct = models.DecimalField(max_digits=5, decimal_places=2, help_text="Annual rate")
    max_tenor_months = models.PositiveSmallIntegerField(default=12)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_financing_products"
        ordering = ["financier__name", "name"]


class ProjectActivity(models.Model):
    class Kind(models.TextChoices):
        TRAINING = "training", "Training"
        INPUT_DISTRIBUTION = "input_distribution", "Input distribution"
        FIELD_VISIT = "field_visit", "Field visit"
        MEETING = "meeting", "Meeting"
        OTHER = "other", "Other"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="activities")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.TRAINING)
    title = models.CharField(max_length=200)
    date = models.DateField()
    location = models.CharField(max_length=150, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    attendees = models.ManyToManyField(Outgrower, blank=True, related_name="project_activities")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_project_activities"
        ordering = ["-date"]


class ServiceListing(HasRegion, models.Model):
    class Category(models.TextChoices):
        TRANSPORT = "transport", "Transport"
        STORAGE = "storage", "Storage / warehousing"
        QUALITY = "quality", "Quality testing"
        MECHANIZATION = "mechanization", "Mechanization"
        SPRAYING = "spraying", "Spraying"
        PROCESSING = "processing", "Processing"
        ADVISORY = "advisory", "Advisory / extension"
        OTHER = "other", "Other"

    class PriceUnit(models.TextChoices):
        TRIP = "trip", "per trip"
        KG = "kg", "per kg"
        HOUR = "hour", "per hour"
        DAY = "day", "per day"
        ACRE = "acre", "per acre"
        QUOTE = "quote", "on quotation"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="services")
    category = models.CharField(max_length=16, choices=Category.choices)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    price = models.PositiveIntegerField(default=0, help_text="UGX; 0 when priced on quotation")
    price_unit = models.CharField(max_length=8, choices=PriceUnit.choices, default=PriceUnit.QUOTE)
    district = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_service_listings"
        ordering = ["-created_at"]


class ServiceRequest(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        COMPLETED = "completed", "Completed"

    FLOW = {"new": {"accepted", "declined"}, "accepted": {"completed", "declined"}}

    service = models.ForeignKey(ServiceListing, on_delete=models.CASCADE, related_name="requests")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="service_requests")
    requester_org = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    message = models.TextField()
    preferred_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    response_note = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_service_requests"
        ordering = ["-created_at"]
