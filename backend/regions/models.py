"""
HasRegion: the region of a record is always worked out from its district when it is saved.

Nobody types a region. The field is not editable, every serializer shows it read-only,
and save() overwrites whatever was put in it. Stored (not computed on read) so the
marketplace can filter and group by region in the database, which regional prices need.
QuerySet.update() and bulk_create() skip save(); code that changes a district that way
must set region=region_of(district) itself (nothing in the app does today).
"""

from django.db import models

from .districts import REGION_CHOICES, region_of


class HasRegion(models.Model):
    region = models.CharField(max_length=10, choices=REGION_CHOICES, null=True, blank=True,
                              editable=False, db_index=True,
                              help_text="Worked out from the district; never typed")

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.region = region_of(self.district)
        fields = kwargs.get("update_fields")
        if fields is not None and "district" in fields and "region" not in fields:
            kwargs["update_fields"] = [*fields, "region"]
        super().save(*args, **kwargs)


def backfill(model):
    """Set region from district on every row of a model. Used by the data migrations."""
    rows = list(model._default_manager.only("pk", "district", "region"))
    changed = []
    for row in rows:
        r = region_of(row.district)
        if row.region != r:
            row.region = r
            changed.append(row)
    model._default_manager.bulk_update(changed, ["region"], batch_size=500)
    return len(changed)
