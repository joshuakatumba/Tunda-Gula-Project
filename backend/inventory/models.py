"""
inventory/models.py — the stock book.

Every change to a product's stock is one StockMovement line: stock in (harvest, a collection
from a farmer, a return) or stock out (a sale, a loss). Stock left is the sum of the lines, and
the product's marketplace quantity (Listing.quantity) always equals it. Lines are never edited
or deleted; a mistake is fixed by a new line. Rules V1 to V12: see test_stock_rules.py.
"""

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models


class AppendOnly(DjangoValidationError):
    pass


class StockMovementQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnly("Stock lines are never changed. Add a new line instead.")

    def delete(self):
        raise AppendOnly("Stock lines are never deleted. Add a new line instead.")


class StockMovement(models.Model):
    class Direction(models.TextChoices):
        IN = "in", "Stock in"
        OUT = "out", "Stock out"

    class Reason(models.TextChoices):
        OPENING = "opening", "Starting stock"
        HARVEST = "harvest", "Harvest"
        COLLECTION = "collection", "Bought from a farmer"
        RETURN = "return", "Came back"
        SALE = "sale", "Sold"
        LOSS = "loss", "Lost or spoiled"
        ADJUSTMENT = "adjustment", "Count corrected"

    REASONS_IN = frozenset({Reason.OPENING, Reason.HARVEST, Reason.COLLECTION, Reason.RETURN, Reason.ADJUSTMENT})
    REASONS_OUT = frozenset({Reason.SALE, Reason.LOSS, Reason.ADJUSTMENT})

    # The product, and who owns it: the organization for a cooperative product, otherwise the farmer.
    listing = models.ForeignKey("listings.Listing", on_delete=models.PROTECT, related_name="stock_movements")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="stock_movements")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stock_movements")

    direction = models.CharField(max_length=3, choices=Direction.choices)
    reason = models.CharField(max_length=12, choices=Reason.choices)
    quantity = models.PositiveIntegerField()
    balance_after = models.PositiveIntegerField(help_text="Stock left right after this line")

    # Where the line came from.
    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, null=True, blank=True,
                              related_name="stock_movements")
    collection = models.ForeignKey("organizations.CollectionRecord", on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="stock_movements")
    note = models.CharField(max_length=200, blank=True, default="")

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="stock_movements_made")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = StockMovementQuerySet.as_manager()

    class Meta:
        db_table = "tg_stock_movements"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["listing", "created_at"]), models.Index(fields=["organization", "created_at"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="stock_movement_quantity_positive"),
            models.CheckConstraint(
                condition=(models.Q(direction="in", reason__in=["opening", "harvest", "collection", "return", "adjustment"])
                           | models.Q(direction="out", reason__in=["sale", "loss", "adjustment"])),
                name="stock_movement_reason_fits_direction"),
            # One sale line per order and one line per collection, so nothing is counted twice.
            models.UniqueConstraint(fields=["order"], condition=models.Q(reason="sale"), name="one_sale_line_per_order"),
            models.UniqueConstraint(fields=["collection"], condition=models.Q(collection__isnull=False),
                                    name="one_line_per_collection"),
        ]

    def __str__(self):
        sign = "+" if self.direction == self.Direction.IN else "−"
        return f"{sign}{self.quantity} {self.listing_id} ({self.reason})"

    @property
    def signed(self):
        return self.quantity if self.direction == self.Direction.IN else -self.quantity

    def save(self, *args, **kwargs):
        if self.pk is not None and not kwargs.get("force_insert"):
            raise AppendOnly("Stock lines are never changed. Add a new line instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnly("Stock lines are never deleted. Add a new line instead.")
