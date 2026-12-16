from django.db import migrations

# Placeholder prices in UGX. Staff change them in the Django admin (Public website → Plan prices).
SEED = [
    ("starter", 35_000, 350_000),
    ("growth", 350_000, 3_500_000),
    ("prime", 3_500_000, 35_000_000),
    ("enterprise", None, None),
]


def seed(apps, schema_editor):
    PlanPrice = apps.get_model("public_site", "PlanPrice")
    for plan, monthly, yearly in SEED:
        PlanPrice.objects.get_or_create(plan=plan, defaults={"monthly_ugx": monthly, "yearly_ugx": yearly})


class Migration(migrations.Migration):
    dependencies = [("public_site", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
