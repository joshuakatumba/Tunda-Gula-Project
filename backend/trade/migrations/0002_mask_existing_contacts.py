"""Hide contacts that were saved before masking existed (everything saved from now on is masked on save)."""

from django.db import migrations

FIELDS = {
    ("trade", "Message"): ["body"],
    ("trade", "QuotationRequest"): ["comment"],
    ("trade", "BuyerRequest"): ["notes"],
    ("trade", "Quotation"): ["notes"],
    ("trade", "Inquiry"): ["message"],
    ("listings", "Listing"): ["description"],
    ("organizations", "ServiceRequest"): ["message", "response_note"],
}


def mask_existing(apps, schema_editor):
    from trade.privacy import mask_contacts

    for (app, model), fields in FIELDS.items():
        Model = apps.get_model(app, model)
        for obj in Model.objects.only("pk", *fields).iterator():
            changed = {f: mask_contacts(getattr(obj, f)) for f in fields
                       if getattr(obj, f) and mask_contacts(getattr(obj, f)) != getattr(obj, f)}
            if changed:
                Model.objects.filter(pk=obj.pk).update(**changed)


class Migration(migrations.Migration):
    dependencies = [
        ("trade", "0001_initial"),
        ("listings", "0009_backfill_listing_slugs"),
        ("organizations", "0003_platform_modules"),
    ]
    operations = [migrations.RunPython(mask_existing, migrations.RunPython.noop)]
