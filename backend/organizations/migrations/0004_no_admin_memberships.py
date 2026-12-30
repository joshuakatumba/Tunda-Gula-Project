"""Rule R3: the platform admin never works inside an organization, so switch off any old admin memberships."""

from django.db import migrations
from django.db.models import Q


def deactivate(apps, schema_editor):
    OrgMembership = apps.get_model("organizations", "OrgMembership")
    OrgMembership.objects.filter(
        Q(user__role="admin") | Q(user__is_staff=True) | Q(user__is_superuser=True), is_active=True
    ).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("organizations", "0003_platform_modules")]
    operations = [migrations.RunPython(deactivate, migrations.RunPython.noop)]
