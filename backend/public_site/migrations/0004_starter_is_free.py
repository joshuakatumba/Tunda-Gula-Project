from django.db import migrations


def starter_free(apps, schema_editor):
    PlanPrice = apps.get_model("public_site", "PlanPrice")
    PlanPrice.objects.update_or_create(plan="starter", defaults={"monthly_ugx": 0, "yearly_ugx": 0, "trial_days": 0})


class Migration(migrations.Migration):
    """Starter is free (CTO decision, 30 Dec 2026). The pricing pages show "Free" for it."""

    dependencies = [("public_site", "0003_three_plan_prices")]
    operations = [migrations.RunPython(starter_free, migrations.RunPython.noop)]
