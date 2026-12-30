from django.db import migrations


def close_buyer_memberships(apps, schema_editor):
    """Workspaces are for sellers only (CTO decision, 31 Dec 2026): buyers keep buying with their own account."""
    OrgMembership = apps.get_model("organizations", "OrgMembership")
    OrgMembership.objects.filter(is_active=True, user__role="buyer").update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("organizations", "0006_region_from_district")]
    operations = [migrations.RunPython(close_buyer_memberships, migrations.RunPython.noop)]
