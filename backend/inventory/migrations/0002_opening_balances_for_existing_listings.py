"""Rule V9: every product that existed before the stock book gets one 'starting stock' line equal to its quantity."""

from django.db import migrations

NOTE = "Starting stock (from the product's quantity when the stock book began)"


def open_books(apps, schema_editor):
    Listing = apps.get_model("listings", "Listing")
    StockMovement = apps.get_model("inventory", "StockMovement")
    have_book = set(StockMovement.objects.values_list("listing_id", flat=True).distinct())
    lines = [
        StockMovement(listing_id=l.pk, organization_id=l.organization_id, seller_id=l.seller_id,
                      direction="in", reason="opening", quantity=l.quantity, balance_after=l.quantity,
                      note=NOTE, created_by_id=None)
        for l in Listing.objects.filter(quantity__gt=0).only("pk", "organization_id", "seller_id", "quantity").iterator()
        if l.pk not in have_book
    ]
    StockMovement.objects.bulk_create(lines, batch_size=500)


def close_books(apps, schema_editor):
    """Going back: the table goes away with 0001; nothing to undo here."""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_stock_book")]
    operations = [migrations.RunPython(open_books, close_books)]
