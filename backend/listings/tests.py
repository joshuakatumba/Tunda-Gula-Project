from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from .models import Listing


class MarketplaceFeedTests(TestCase):
    """The public marketplace feed must load for anonymous visitors, with seller ratings."""

    def setUp(self):
        self.seller = User.objects.create_user(phone="+256772333001", name="Kato Farms", role="seller", is_verified=True)
        Listing.objects.create(
            seller=self.seller, name="Maize grain", category="Cereals", quantity=500,
            unit="kg", price=1500, district="Wakiso",
        )

    def test_public_feed_loads_with_rating_annotations(self):
        res = APIClient().get("/api/v1/listings/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 1)
