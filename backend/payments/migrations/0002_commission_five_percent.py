from decimal import Decimal

from django.db import migrations, models


def to_five(apps, schema_editor):
    # The agreed platform fee is 5%. Only move the old default; a rate the admin set on purpose stays.
    PlatformSettings = apps.get_model("payments", "PlatformSettings")
    PlatformSettings.objects.filter(pk=1, commission_rate=Decimal("7.00")).update(commission_rate=Decimal("5.00"))


class Migration(migrations.Migration):
    dependencies = [("payments", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="platformsettings", name="commission_rate",
            field=models.DecimalField(decimal_places=2, default=5.0, help_text="Platform commission percentage (5% agreed; admin can change it)", max_digits=4),
        ),
        migrations.AlterField(
            model_name="payout", name="commission_rate",
            field=models.DecimalField(decimal_places=2, help_text="e.g. 5.00", max_digits=4),
        ),
        migrations.RunPython(to_five, migrations.RunPython.noop),
    ]
