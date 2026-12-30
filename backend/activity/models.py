"""
What people do on TundaGula: searches, product views, cart adds, quote requests, purchases
and page or feature use. This is the raw material for recommendations and the admin's
control room, so it is kept small and plain.

Privacy: no IP address is stored, search text is masked for contacts before it is saved,
a person's events go with their account, and the admin's own actions are never recorded.
"""

from django.conf import settings
from django.db import models


class Event(models.Model):
    class Kind(models.TextChoices):
        SEARCH = "search", "Search"
        VIEW = "view", "Product view"
        QUOTE_REQUEST = "quote_request", "Quote request"
        CART_ADD = "cart_add", "Added to cart"
        PURCHASE = "purchase", "Purchase (accepted quote)"
        PAGE = "page", "Page opened"
        FEATURE = "feature", "Feature used"
        REC_SHOWN = "rec_shown", "Recommendation shown"
        REC_TAP = "rec_tap", "Recommendation tapped"

    # Who: a signed-in person, or for a visitor the random id their browser keeps. Never both.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="activity_events")
    visitor_id = models.CharField(max_length=64, blank=True, default="", db_index=True)

    kind = models.CharField(max_length=20, choices=Kind.choices)
    # What it is about. A plain id, so deleting a listing later never deletes the history.
    listing_id = models.IntegerField(null=True, blank=True, db_index=True)
    category = models.CharField(max_length=20, blank=True, default="")
    name = models.TextField(blank=True, default="")  # page route or feature name

    # Searches. The text is masked for contacts and lower-cased before it is saved.
    query = models.TextField(blank=True, default="")
    filters = models.JSONField(default=dict, blank=True)
    result_count = models.IntegerField(null=True, blank=True)
    no_results = models.BooleanField(default=False)

    # Where: the listing's district, or the person's own. The region is filled from the district later.
    district = models.CharField(max_length=100, blank=True, default="")
    region = models.CharField(max_length=50, null=True, blank=True)

    # Recommendations: which list it was shown in and its place there (slot 0 is the first).
    # For a shown item, `name` holds the signal that put it there ("region", "trending", …).
    rec_id = models.CharField(max_length=32, blank=True, default="", db_index=True)
    slot = models.PositiveSmallIntegerField(null=True, blank=True)

    # When, in Kampala time, so habits by time of day are cheap to read.
    hour = models.PositiveSmallIntegerField()     # 0-23
    weekday = models.PositiveSmallIntegerField()  # 0 = Monday … 6 = Sunday
    created_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["kind", "created_at"]),
            models.Index(fields=["user", "created_at"]),
        ]

    def __str__(self):
        return f"{self.kind} at {self.created_at:%Y-%m-%d %H:%M}"
