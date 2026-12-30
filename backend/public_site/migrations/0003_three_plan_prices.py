from django.db import migrations

from organizations.plan_merge import merge_plan_prices


def forwards(apps, schema_editor):
    # Premium takes the Growth price; the Growth and Prime rows are removed.
    merge_plan_prices(apps.get_model("public_site", "PlanPrice"))


class Migration(migrations.Migration):
    dependencies = [("public_site", "0002_seed_plan_prices")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
