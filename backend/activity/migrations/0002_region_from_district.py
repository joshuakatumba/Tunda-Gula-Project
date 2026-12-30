"""Give every recorded event the region of its district (regions arrived after recording began)."""

from django.db import migrations


def backfill(apps, schema_editor):
    from regions.districts import region_of

    Event = apps.get_model("activity", "Event")
    for district in Event.objects.exclude(district="").values_list("district", flat=True).distinct():
        Event.objects.filter(district=district).update(region=region_of(district))


class Migration(migrations.Migration):
    dependencies = [("activity", "0001_record_what_people_do")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
