import uuid

from django.db import migrations
from django.utils.text import slugify


def backfill(apps, schema_editor):
    Listing = apps.get_model("listings", "Listing")
    for listing in Listing.objects.filter(slug__isnull=True).only("id", "name"):
        listing.slug = f"{slugify(listing.name)[:60] or 'product'}-{uuid.uuid4().hex[:7]}"
        listing.save(update_fields=["slug"])


class Migration(migrations.Migration):
    dependencies = [("listings", "0008_listing_certifications_listing_featured_until_and_more")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
