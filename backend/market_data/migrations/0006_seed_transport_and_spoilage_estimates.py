"""Starting estimates for transport between regions and crop spoilage. All marked as
estimates; the team edits them in the Django admin as real figures come in."""

from django.db import migrations

# UGX to move 1 kg by truck between regions (rough, for a shared lorry on main roads).
ROUTES = {
    ("central", "eastern"): 80, ("central", "northern"): 120, ("central", "western"): 100,
    ("eastern", "northern"): 110, ("eastern", "western"): 160, ("northern", "western"): 170,
}

# crop: (percent lost on a trip between regions, kg per selling unit)
SPOILAGE = {
    "Maize": (2, 1), "Beans": (2, 1), "Millet": (2, 1), "Sorghum": (2, 1), "Rice": (1, 1),
    "Groundnuts": (2, 1), "Simsim": (1, 1), "Coffee": (1, 1), "Cassava": (10, 1),
    "Matooke": (10, 18), "Tomatoes": (15, 1), "Onions": (5, 1), "Irish potatoes": (6, 1),
    "Sweet potatoes": (8, 1), "Cabbage": (8, 2), "Pineapples": (8, 1.5), "Avocados": (10, 1),
    "Mangoes": (12, 1), "Oranges": (8, 1),
}


def seed(apps, schema_editor):
    TransportCost = apps.get_model("market_data", "TransportCost")
    CropSpoilage = apps.get_model("market_data", "CropSpoilage")
    for (a, b), cost in ROUTES.items():
        for f, t in ((a, b), (b, a)):
            TransportCost.objects.get_or_create(from_region=f, to_region=t, defaults={
                "cost_per_kg": cost, "is_estimate": True, "note": "Starting estimate"})
    for crop, (pct, kg) in SPOILAGE.items():
        CropSpoilage.objects.get_or_create(crop=crop, defaults={
            "spoilage_pct": pct, "kg_per_unit": kg, "is_estimate": True})


class Migration(migrations.Migration):
    dependencies = [("market_data", "0005_regional_prices_transport_spoilage")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
