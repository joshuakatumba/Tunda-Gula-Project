"""
Versions of the "For you" ranking. A version is the weight given to each of the four
signals (habit, similar, region, trending), plus the item-to-item neighbours worked out
from the data the night it was trained.

Exactly one version is live at a time. A new version only becomes live when it scores a
better hit rate than the live one on the same held-back slice of real behaviour (the
referee, recs/train.py). Every version is kept, with its score and the live one's score.
"""

from django.db import models


class ModelVersion(models.Model):
    weights = models.JSONField(help_text='{"habit": 0.1, "similar": 0.2, "region": 0.35, "trending": 0.35}')
    # {"<listing id>": [[other listing id, similarity], …]}: people who bought or asked for one also did the other.
    neighbours = models.JSONField(default=dict, blank=True)

    score = models.FloatField(null=True, blank=True, help_text="Hit rate of this version on the held-back slice")
    live_score = models.FloatField(null=True, blank=True, help_text="Hit rate of the live version on the same slice")
    holdout_people = models.PositiveIntegerField(default=0)
    holdout_days = models.PositiveSmallIntegerField(default=7)

    is_live = models.BooleanField(default=False, db_index=True)
    promoted = models.BooleanField(default=False, help_text="It beat the live version and replaced it")
    verdict = models.CharField(max_length=200, blank=True, default="")
    details = models.JSONField(default=dict, blank=True, help_text="Candidates tried, rewards per signal")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"v{self.pk} ({'live' if self.is_live else 'kept aside'})"
