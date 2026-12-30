"""
market_data/models.py — Market reference prices.

Maps to frontend:
  - refPrices.ts → ReferencePrice model
  - PriceRail.tsx → live ticker display
  - Marketplace.tsx → "% below/above market reference" calculations
"""

from django.conf import settings
from django.db import models

from regions.districts import REGION_CHOICES, region_of
from regions.models import HasRegion


class ReferencePrice(models.Model):
    """
    Weekly market reference prices from InfoTrade Connect / WFP food price database.
    Maps to REF_PRICES in refPrices.ts.
    """

    name = models.CharField(max_length=100)  # "Tomatoes", "Maize grain"
    unit = models.CharField(max_length=20)   # "kg", "bunch"
    price = models.PositiveIntegerField(help_text="Current reference price in UGX")
    week_change = models.IntegerField(
        default=0,
        help_text="Percentage change from previous week (e.g. 6 = up 6%, -3 = down 3%)",
    )
    source = models.CharField(max_length=100, default="InfoTrade Connect")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tg_reference_prices"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} — UGX {self.price:,}/{self.unit} ({self.week_change:+d}%)"


class Category(models.Model):
    """
    Produce categories — matches CATEGORIES array in categories.tsx.
    Stored in DB so admin can add new ones without code deployment.
    """

    name = models.CharField(max_length=50, unique=True)  # "Fruits", "Vegetables"
    examples = models.TextField(
        blank=True,
        help_text="Example produce, e.g. 'Tomatoes, mangoes, avocados'",
    )
    color_tint = models.CharField(
        max_length=7,
        default="#DDE6D2",
        help_text="Hex colour for listing card backgrounds",
    )
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "tg_categories"
        ordering = ["order"]
        verbose_name_plural = "Categories"

    def __str__(self):
        return self.name


class PriceHistory(HasRegion, models.Model):
    """Historical price snapshots used for trend & seasonal market predictions."""

    crop_name = models.CharField(max_length=100, db_index=True)
    district = models.CharField(max_length=100, blank=True, default="Kampala")
    price = models.PositiveIntegerField()
    recorded_at = models.DateField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "tg_price_history"
        ordering = ["-recorded_at"]

    def __str__(self):
        return f"{self.crop_name} ({self.district}) — UGX {self.price:,} @ {self.recorded_at}"


class PriceAlertSubscription(models.Model):
    """
    A basic phone that asked for market price SMS for one crop in one region.
    Made from the USSD menu (option 3), so no account is needed. The price SMS
    goes out with `manage.py send_daily_price_alerts`.
    """

    phone = models.CharField(max_length=20, db_index=True, help_text="+256… as the network sent it")
    crop_name = models.CharField(max_length=100)
    region = models.CharField(max_length=10, choices=REGION_CHOICES, null=True, blank=True,
                              help_text="Empty means prices for the whole country")
    is_active = models.BooleanField(default=True)
    source = models.CharField(max_length=10, default="ussd")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_price_alert_subscriptions"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["phone", "crop_name", "region"], name="uniq_price_alert_per_phone_crop_region"),
        ]

    def __str__(self):
        return f"{self.phone} — {self.crop_name} ({self.region or 'all regions'})"


class FieldReport(HasRegion, models.Model):
    """
    PAUSED: built as a data model only. Do not add screens, a role or payments
    until the CTO says go.

    The plan: field agents send the market price they see, with a photo and the
    phone's GPS. Their phones keep reports while offline and send them later
    (`client_ref` stops the same report arriving twice). Each report is checked
    against other reports and known prices for the same crop and market, then
    marked verified or rejected. Agents would be paid per verified report.
    For now only the Django admin can see and review these.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting to be checked"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    agent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="field_reports")
    crop_name = models.CharField(max_length=100, db_index=True)
    price = models.PositiveIntegerField(help_text="UGX per unit")
    unit = models.CharField(max_length=20, default="kg")
    market = models.CharField(max_length=120, help_text="Market or trading centre name")
    district = models.CharField(max_length=100)
    photo = models.ImageField(upload_to="field_reports/", null=True, blank=True)
    gps_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    gps_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    captured_at = models.DateTimeField(help_text="When the agent took it (may be earlier than sent, when offline)")
    received_at = models.DateTimeField(auto_now_add=True)
    client_ref = models.CharField(max_length=64, unique=True, null=True, blank=True,
                                  help_text="Id made on the phone, so an offline report is saved once")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="verified_field_reports")
    verified_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "tg_field_reports"
        ordering = ["-captured_at"]

    def __str__(self):
        return f"{self.crop_name} UGX {self.price:,}/{self.unit} at {self.market} ({self.get_status_display()})"


class RegionalPrice(models.Model):
    """One price for one crop in one place on one day, from one source.

    The region is worked out from the district when there is one (never typed then); a row
    from a spreadsheet that only names a region keeps that region. Every price carries its
    date and source, and `is_estimate` says when the number is modelled, not measured.
    """

    class Source(models.TextChoices):
        PLATFORM = "platform", "TundaGula sales"
        SHEET = "sheet", "TundaGula price sheet"
        WFP = "wfp", "WFP (HDX)"
        FEWSNET = "fewsnet", "FEWS NET"
        FAO = "fao", "FAO FPMA"
        WORLDBANK = "worldbank", "World Bank RTFP"

    crop = models.CharField(max_length=100, db_index=True)
    unit = models.CharField(max_length=20, default="kg")
    price = models.PositiveIntegerField(help_text="UGX per unit")
    district = models.CharField(max_length=100, blank=True, default="")
    region = models.CharField(max_length=10, choices=REGION_CHOICES, db_index=True)
    market = models.CharField(max_length=120, blank=True, default="")
    date = models.DateField(db_index=True)
    source = models.CharField(max_length=12, choices=Source.choices, db_index=True)
    is_estimate = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tg_regional_prices"
        ordering = ["-date", "crop"]
        constraints = [models.UniqueConstraint(fields=["crop", "unit", "region", "market", "source", "date"],
                                               name="one_price_per_crop_market_source_day")]
        indexes = [models.Index(fields=["crop", "region", "-date"])]

    def save(self, *args, **kwargs):
        if self.district:
            self.region = region_of(self.district) or self.region
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.crop} {self.region} UGX {self.price:,}/{self.unit} ({self.get_source_display()}, {self.date})"


class TransportCost(models.Model):
    """What it costs to move one kg of produce from one region to another (UGX). Estimates
    until the team enters real quotes from transporters."""

    from_region = models.CharField(max_length=10, choices=REGION_CHOICES)
    to_region = models.CharField(max_length=10, choices=REGION_CHOICES)
    cost_per_kg = models.PositiveIntegerField(help_text="UGX to move 1 kg")
    is_estimate = models.BooleanField(default=True)
    note = models.CharField(max_length=200, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tg_transport_costs"
        ordering = ["from_region", "to_region"]
        constraints = [models.UniqueConstraint(fields=["from_region", "to_region"], name="one_cost_per_route")]

    def __str__(self):
        return f"{self.from_region} -> {self.to_region}: UGX {self.cost_per_kg}/kg"


class CropSpoilage(models.Model):
    """How much of a crop is lost on a trip to another region, and how heavy one unit is
    (so transport per kg can be worked out for crops sold by the piece or bunch)."""

    crop = models.CharField(max_length=100, unique=True)
    spoilage_pct = models.DecimalField(max_digits=4, decimal_places=1, default=5,
                                       help_text="Percent lost on a trip between regions")
    kg_per_unit = models.DecimalField(max_digits=6, decimal_places=2, default=1,
                                      help_text="Weight of one selling unit in kg (1 for kg)")
    is_estimate = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tg_crop_spoilage"
        ordering = ["crop"]
        verbose_name_plural = "Crop spoilage"

    def __str__(self):
        return f"{self.crop}: {self.spoilage_pct}% lost, {self.kg_per_unit} kg/unit"


class PriceWatch(models.Model):
    """A Premium farmer (or a cooperative member, for the cooperative's stock) asked to be told when
    a crop's regional price moves by `threshold_pct` or more. Empty region means every region."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="price_watches")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, null=True, blank=True,
                                     related_name="price_watches",
                                     help_text="Set when made in a cooperative workspace: its stock is mentioned")
    crop = models.CharField(max_length=100)
    region = models.CharField(max_length=10, choices=REGION_CHOICES, null=True, blank=True,
                              help_text="Empty means every region")
    threshold_pct = models.PositiveSmallIntegerField(default=15, help_text="Tell me when the price moves this % or more")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_price_watches"
        ordering = ["crop", "region"]
        constraints = [
            # Empty organization or region are kept to one row by the API (update_or_create).
            models.UniqueConstraint(fields=["user", "organization", "crop", "region"], name="one_watch_per_crop_region"),
            models.CheckConstraint(condition=models.Q(threshold_pct__gte=1, threshold_pct__lte=100),
                                   name="price_watch_threshold_1_to_100"),
        ]

    def __str__(self):
        return f"{self.user} watches {self.crop} ({self.region or 'all regions'}) at {self.threshold_pct}%"


class PriceMoveAlert(models.Model):
    """One price move told to one person: shown in the app and sent by SMS. At most one per person,
    crop and region a day, and never twice for the same price."""

    watch = models.ForeignKey(PriceWatch, on_delete=models.SET_NULL, null=True, blank=True, related_name="alerts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="price_alerts")
    crop = models.CharField(max_length=100)
    unit = models.CharField(max_length=20)
    region = models.CharField(max_length=10, choices=REGION_CHOICES)
    price = models.PositiveIntegerField()
    previous_price = models.PositiveIntegerField()
    change_pct = models.IntegerField(help_text="Rounded % change from the previous price")
    price_date = models.DateField()
    previous_date = models.DateField()
    stock_quantity = models.PositiveIntegerField(null=True, blank=True)
    message = models.CharField(max_length=320)
    sent_on = models.DateField(db_index=True)
    sms_sent = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_price_move_alerts"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "crop", "region", "sent_on"], name="one_price_alert_per_day"),
            models.UniqueConstraint(fields=["user", "crop", "unit", "region", "price_date"],
                                    name="one_price_alert_per_price"),
        ]

    def __str__(self):
        return f"{self.user}: {self.crop} {self.region} {self.change_pct:+d}% ({self.sent_on})"
