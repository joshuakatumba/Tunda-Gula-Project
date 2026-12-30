"""
market_data/models.py — Market reference prices.

Maps to frontend:
  - refPrices.ts → ReferencePrice model
  - PriceRail.tsx → live ticker display
  - Marketplace.tsx → "% below/above market reference" calculations
"""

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
