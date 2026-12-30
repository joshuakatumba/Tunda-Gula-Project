"""
inventory/services.py — the one door every stock change goes through.

move_stock() locks the product row, works out stock left from the stock book, refuses to go
below zero, writes one line and sets the marketplace quantity to the new stock left. Callers
that also lock other rows lock them first, in this order, so two requests never wait on each
other in a circle:

    quote accept:   quotation request -> quotation -> product (listing)
    collection:     traceable batch -> product (listing)
    hand moves:     product (listing)
"""

from django.db import transaction
from django.db.models import Sum
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.permissions import is_platform_admin
from listings.models import Listing

from .models import StockMovement

Direction, Reason = StockMovement.Direction, StockMovement.Reason
STOCK_ROLES = frozenset({"owner", "manager", "clerk"})  # who may move a cooperative's stock by hand


class NotEnoughStock(ValidationError):
    pass


def _pause():
    """A seam for the concurrency test: it widens the window between reading and writing stock."""


def ledger_stock(listing_id):
    """Stock left by the book: everything in minus everything out."""
    totals = StockMovement.objects.filter(listing_id=listing_id).values("direction").annotate(total=Sum("quantity"))
    by_dir = {row["direction"]: row["total"] or 0 for row in totals}
    return by_dir.get(Direction.IN, 0) - by_dir.get(Direction.OUT, 0)


def can_move_stock(user, listing):
    """V6: a farmer moves their own product's stock; for a cooperative product, an owner, manager or clerk."""
    if not user or not user.is_authenticated or is_platform_admin(user):
        return False
    if listing.organization_id:
        from organizations.models import OrgMembership
        return OrgMembership.objects.filter(organization_id=listing.organization_id, user=user, is_active=True,
                                            role__in=STOCK_ROLES).exists()
    return listing.seller_id == user.id


def move_stock(listing, *, direction, reason, quantity, by=None, order=None, collection=None, note=""):
    """Write one stock line and bring the marketplace quantity in line with it. Returns the line."""
    if direction not in Direction.values:
        raise ValidationError({"direction": "Choose stock in or stock out."})
    allowed = StockMovement.REASONS_IN if direction == Direction.IN else StockMovement.REASONS_OUT
    if reason not in allowed:
        raise ValidationError({"reason": "That reason does not fit this kind of change."})
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise ValidationError({"quantity": "Enter a whole number bigger than zero."})

    listing_id = listing.pk if isinstance(listing, Listing) else listing
    with transaction.atomic():
        locked = Listing.objects.select_for_update().get(pk=listing_id)
        left = ledger_stock(listing_id)
        _pause()
        new = left + quantity if direction == Direction.IN else left - quantity
        if new < 0:
            raise NotEnoughStock({"quantity": f"You only have {left} {locked.unit} left."})
        line = StockMovement.objects.create(
            listing=locked, organization_id=locked.organization_id, seller_id=locked.seller_id,
            direction=direction, reason=reason, quantity=quantity, balance_after=new,
            order=order, collection=collection, note=(note or "")[:200], created_by=by,
        )
        # Queryset update: it skips the guard in signals.py, which refuses any other way to change quantity.
        Listing.objects.filter(pk=listing_id).update(quantity=new)
    if isinstance(listing, Listing):
        listing.quantity = new
    return line


def set_stock_level(listing, new_level, *, by=None, note="Count corrected on the product form"):
    """The product form still has a quantity box: a new number there becomes one 'count corrected' line."""
    if isinstance(new_level, bool) or not isinstance(new_level, int) or new_level < 0:
        raise ValidationError({"quantity": "Enter a whole number, zero or more."})
    with transaction.atomic():
        locked = Listing.objects.select_for_update().get(pk=listing.pk)
        diff = new_level - ledger_stock(locked.pk)
        if diff == 0:
            return None
        return move_stock(locked, direction=Direction.IN if diff > 0 else Direction.OUT, reason=Reason.ADJUSTMENT,
                          quantity=abs(diff), by=by, note=note)


def save_product_form(serializer, by, save=None):
    """
    Save a product edit form (V12). The row is locked and its stock re-read first, so a sale that
    happened while the form was open is never written over; a new quantity becomes one line.
    """
    with transaction.atomic():
        instance = serializer.instance
        locked = Listing.objects.select_for_update().get(pk=instance.pk)
        instance.quantity = locked.quantity
        new_level = serializer.validated_data.pop("quantity", None)
        if new_level is not None and new_level != locked.quantity and not can_move_stock(by, locked):
            raise PermissionDenied("Only the owner of this product can change its stock.")
        listing = (save or serializer.save)()
        if new_level is not None:
            set_stock_level(listing, new_level, by=by)
        return listing


def record_sale(order, listing, by=None):
    """V4: an accepted quote takes its quantity out of stock, once."""
    return move_stock(listing, direction=Direction.OUT, reason=Reason.SALE, quantity=order.quantity, by=by,
                      order=order, note=f"Order #{order.pk}")


def matching_product(collection):
    """V10: the one cooperative product a collection clearly belongs to, or None when it is not clear."""
    candidates = list(Listing.objects.filter(
        organization_id=collection.organization_id, is_active=True, unit=Listing.Unit.KG,
        name__iexact=collection.crop_name.strip(), grade=collection.grade,
    ).values_list("pk", flat=True)[:2])
    return candidates[0] if len(candidates) == 1 else None


def record_collection(collection, by=None):
    """
    A purchase from a farmer adds its weight to the matching product. The kilograms then sit on the
    marketplace, so they leave the batch's unlisted balance (the same as publishing them from the batch),
    and the batch cannot be listed a second time. The caller holds the batch lock.
    """
    product_id = matching_product(collection)
    if product_id is None:
        return None
    line = move_stock(product_id, direction=Direction.IN, reason=Reason.COLLECTION, quantity=collection.weight_kg,
                      by=by, collection=collection, note=f"From {collection.outgrower.full_name}"[:200])
    batch = collection.batch
    if batch is not None:
        from organizations.models import BatchEvent, TraceableBatch
        TraceableBatch.objects.filter(pk=batch.pk).update(remaining_kg=max(batch.remaining_kg - collection.weight_kg, 0))
        batch.remaining_kg = max(batch.remaining_kg - collection.weight_kg, 0)
        BatchEvent.objects.create(batch=batch, kind=BatchEvent.Kind.LISTED, created_by=by,
                                  summary=f"{collection.weight_kg:,} kg added to the marketplace stock")
    return line
