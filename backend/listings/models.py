"""
listings/models.py — Produce listings and pre-harvest plans.

Maps to frontend data structures:
  - SEED_LISTINGS → Listing model
  - SEED_PLANS   → PreHarvestPlan model
  - ListingForm.tsx fields → Listing fields
  - PlanForm.tsx fields → PreHarvestPlan fields
"""

from django.db import models
from django.conf import settings

from regions.models import HasRegion


class Listing(HasRegion, models.Model):
    """
    A produce listing posted by a verified seller.
    Maps 1:1 to seedData.ts SEED_LISTINGS structure.
    """

    class Category(models.TextChoices):
        FRUITS = "Fruits", "Fruits"
        VEGETABLES = "Vegetables", "Vegetables"
        CEREALS = "Cereals", "Cereals"
        LEGUMES = "Legumes", "Legumes"
        TUBERS = "Tubers", "Tubers"

    class Unit(models.TextChoices):
        KG = "kg", "Kilogram"
        BUNCH = "bunch", "Bunch"
        BAG = "bag", "Bag"
        HEAD = "head", "Head"
        TRAY = "tray", "Tray"

    class Grade(models.TextChoices):
        A = "A", "Grade A"
        B = "B", "Grade B"
        C = "C", "Grade C"

    # --- Core fields from ListingForm.tsx ---
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="listings",
        limit_choices_to={"role": "seller"},
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="listings",
    )
    batch = models.ForeignKey(
        "organizations.TraceableBatch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="listings",
    )
    name = models.CharField(max_length=200)  # "Fresh tomatoes"
    category = models.CharField(max_length=20, choices=Category.choices)
    quantity = models.PositiveIntegerField()  # available qty
    unit = models.CharField(max_length=10, choices=Unit.choices)
    price = models.PositiveIntegerField(help_text="Price per unit in UGX")
    description = models.TextField(blank=True, default="")  # "note" field in seed data

    # --- Media (from ListingForm.tsx) ---
    voice_duration = models.PositiveIntegerField(default=0, help_text="Voice note duration in seconds")
    voice_file = models.FileField(upload_to="listings/voice/", blank=True)
    thumbnail = models.ImageField(upload_to="listings/thumbnails/", blank=True, null=True, help_text="Product Thumbnail Image")

    # --- Location (inherited from seller, but can override) ---
    district = models.CharField(max_length=100)

    # --- B2B trade terms ---
    class Incoterm(models.TextChoices):
        EXW = "EXW", "Ex Works"
        FCA = "FCA", "Free Carrier"
        FOB = "FOB", "Free On Board"
        CIF = "CIF", "Cost, Insurance & Freight"
        DAP = "DAP", "Delivered At Place"
        DDP = "DDP", "Delivered Duty Paid"

    slug = models.SlugField(max_length=80, unique=True, null=True, blank=True)
    min_order_qty = models.PositiveIntegerField(default=1)
    incoterm = models.CharField(max_length=3, choices=Incoterm.choices, default=Incoterm.EXW)
    seasonality_months = models.JSONField(default=list, blank=True, help_text="Months available, 1-12; empty = all year")
    source_country = models.CharField(max_length=2, default="UG")
    certifications = models.JSONField(default=list, blank=True, help_text='e.g. ["Organic", "UNBS"]; empty = on demand')
    price_on_request = models.BooleanField(default=False)
    is_featured = models.BooleanField(default=False)
    featured_until = models.DateField(null=True, blank=True)
    views_count = models.PositiveIntegerField(default=0)

    # --- Computed / display fields ---
    grade = models.CharField(max_length=5, choices=Grade.choices, default=Grade.A)
    is_promoted = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tg_listings"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_active", "category", "district"]),
            models.Index(fields=["seller", "is_active"]),
        ]

    def __str__(self):
        return f"{self.name} — {self.seller.name} ({self.district})"

    @property
    def is_sold_out(self):
        return self.quantity <= 0

    def save(self, *args, **kwargs):
        if not self.slug:
            import uuid
            from django.utils.text import slugify
            self.slug = f"{slugify(self.name)[:60] or 'product'}-{uuid.uuid4().hex[:7]}"
        # Only process freshly uploaded thumbnails (not already-stored files)
        if self.thumbnail and not getattr(self.thumbnail, "_committed", True):
            import io
            import os
            from PIL import Image, ImageOps
            from django.core.files.base import ContentFile

            img = Image.open(self.thumbnail)
            img = ImageOps.exif_transpose(img)  # respect phone orientation
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.thumbnail((800, 800), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=82, optimize=True)
            base, _ = os.path.splitext(os.path.basename(self.thumbnail.name))
            self.thumbnail = ContentFile(buf.getvalue(), name=f"{base}.jpg")
        super().save(*args, **kwargs)


class ListingPhoto(models.Model):
    """Photos attached to a listing. Frontend: ListingForm.tsx → 'Take a photo'."""

    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="listings/photos/")
    order = models.PositiveSmallIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_listing_photos"
        ordering = ["order"]

    def __str__(self):
        return f"Photo {self.order + 1} for {self.listing.name}"

    def save(self, *args, **kwargs):
        if not self.image:
            return super().save(*args, **kwargs)
            
        from PIL import Image
        import io
        from django.core.files.base import ContentFile
        
        # Open the image using Pillow
        img = Image.open(self.image)
        
        # Convert to RGB if necessary
        if img.mode != 'RGB':
            img = img.convert('RGB')
            
        # Resize if too large (max 1024x1024)
        img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        
        # Save to a bytes buffer
        output = io.BytesIO()
        img.save(output, format='JPEG', quality=80, optimize=True)
        output.seek(0)
        
        # Change filename extension to .jpg
        import os
        filename, _ = os.path.splitext(self.image.name)
        new_filename = f"{filename}.jpg"
        
        self.image = ContentFile(output.read(), name=new_filename)
        super().save(*args, **kwargs)


class PreHarvestPlan(HasRegion, models.Model):
    """
    Pre-harvest listing — farmers list produce before it's harvested.
    Maps to SEED_PLANS and PlanForm.tsx.
    Buyers can reserve quantities with a deposit.
    """

    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="harvest_plans",
        limit_choices_to={"role": "seller"},
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="harvest_plans",
    )
    name = models.CharField(max_length=200)  # "Green peppers"
    category = models.CharField(max_length=20, choices=Listing.Category.choices)
    district = models.CharField(max_length=100)

    # --- Dates ---
    date_planted = models.DateField()
    expected_harvest = models.DateField()

    # --- Quantities ---
    quantity = models.PositiveIntegerField(help_text="Expected total yield")
    reserved = models.PositiveIntegerField(default=0, help_text="Quantity reserved by buyers")
    unit = models.CharField(max_length=10, choices=Listing.Unit.choices)

    # --- Pricing ---
    price = models.PositiveIntegerField(help_text="Price per unit in UGX")
    deposit_percentage = models.PositiveSmallIntegerField(
        default=30,
        help_text="Deposit required to reserve (%)",
    )

    is_active = models.BooleanField(default=True)
    advance_drawn = models.PositiveIntegerField(default=0, help_text="Pre-harvest deposit advance drawn in UGX")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_harvest_plans"
        ordering = ["expected_harvest"]

    def __str__(self):
        return f"{self.name} — harvest {self.expected_harvest}"

    @property
    def available(self):
        return self.quantity - self.reserved


class FarmExpense(models.Model):
    """Simple farm cost record per crop/season for profit & credit-ready bookkeeping."""

    class Category(models.TextChoices):
        SEEDS = "seeds", "Seeds"
        FERTILIZER = "fertilizer", "Fertilizer"
        LABOR = "labor", "Labor"
        TRANSPORT = "transport", "Transport"
        OTHER = "other", "Other"

    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="farm_expenses",
        limit_choices_to={"role": "seller"},
    )
    # Set when a cooperative member recorded it for the organization; then it is the organization's, not theirs.
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, null=True, blank=True,
                                     related_name="farm_expenses")
    crop_name = models.CharField(max_length=120)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    amount = models.PositiveIntegerField(help_text="Expense amount in UGX")
    note = models.CharField(max_length=200, blank=True, default="")
    date = models.DateField()
    spoken = models.BooleanField(default=False, help_text="Recorded by voice and confirmed on the card")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_farm_expenses"
        ordering = ["-date", "-created_at"]

    def __str__(self):
        return f"{self.crop_name} ({self.category}) — UGX {self.amount:,}"


class FarmIncome(models.Model):
    """Money a farmer or cooperative got outside a TundaGula order: a sale at the market, to a neighbour..."""

    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="farm_incomes",
                               help_text="Whose record it is, or for a cooperative, who recorded it")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, null=True, blank=True,
                                     related_name="farm_incomes")
    listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True, blank=True, related_name="incomes")
    crop_name = models.CharField(max_length=120, blank=True, default="")
    quantity = models.PositiveIntegerField(null=True, blank=True)
    unit = models.CharField(max_length=20, blank=True, default="")
    amount = models.PositiveBigIntegerField(help_text="Money received in UGX")
    note = models.CharField(max_length=200, blank=True, default="")
    date = models.DateField()
    spoken = models.BooleanField(default=False, help_text="Recorded by voice and confirmed on the card")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_farm_incomes"
        ordering = ["-date", "-created_at"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="farm_income_amount_positive")]

    def __str__(self):
        return f"{self.crop_name or 'Sale'} — UGX {self.amount:,}"


class InputCreditRequest(models.Model):
    """Agro-input credit tied to a farmer's on-platform sales & credit score."""

    class ItemType(models.TextChoices):
        SEEDS = "seeds", "Seeds"
        FERTILIZER = "fertilizer", "Fertilizer"
        PESTICIDES = "pesticides", "Pesticides"
        TRANSPORT = "transport", "Transport"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        DEDUCTED = "deducted", "Repaid via payout"
        REJECTED = "rejected", "Rejected"

    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="credit_requests",
        limit_choices_to={"role": "seller"},
    )
    item_type = models.CharField(max_length=20, choices=ItemType.choices, default=ItemType.SEEDS)
    amount = models.PositiveIntegerField(help_text="Credit requested in UGX")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.APPROVED)
    note = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_input_credit_requests"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Credit UGX {self.amount:,} ({self.item_type}) — {self.seller.name}"


class ListingSpec(models.Model):
    """Specification rows shown on the product page (e.g. Moisture: 13%)."""

    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="specs")
    label = models.CharField(max_length=80)
    value = models.CharField(max_length=255)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "tg_listing_specs"
        ordering = ["position", "id"]
