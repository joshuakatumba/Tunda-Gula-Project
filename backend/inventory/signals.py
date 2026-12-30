"""
Keep Listing.quantity tied to the stock book.

  * A new product starts its book with one 'starting stock' line equal to its quantity (V9).
  * Any other attempt to save a different quantity on an existing product is refused (V2): stock
    only changes through inventory.services.move_stock.
"""

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from listings.models import Listing


class StockChangedOutsideTheBook(Exception):
    pass


@receiver(pre_save, sender=Listing)
def refuse_quantity_changes_outside_the_book(sender, instance, raw=False, update_fields=None, **kwargs):
    if raw or instance.pk is None:
        return
    if update_fields is not None and "quantity" not in update_fields:
        return
    stored = Listing.objects.filter(pk=instance.pk).values_list("quantity", flat=True).first()
    if stored is not None and stored != instance.quantity:
        raise StockChangedOutsideTheBook(
            f"Listing {instance.pk}: quantity {stored} -> {instance.quantity} must go through the stock book.")


@receiver(post_save, sender=Listing)
def open_the_book(sender, instance, created, raw=False, **kwargs):
    if raw or not created or not instance.quantity:
        return
    from .models import StockMovement
    from .services import move_stock

    starting = instance.quantity
    # The book is empty, so the new stock left equals the starting quantity.
    move_stock(instance, direction=StockMovement.Direction.IN, reason=StockMovement.Reason.OPENING,
               quantity=starting, by=instance.seller, note="Starting stock")
