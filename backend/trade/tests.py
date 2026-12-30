from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from listings.models import Listing
from orders.models import Order
from organizations.models import OrgMembership, Organization
from organizations.tests import client_for, make_user


class TradeFlowTests(TestCase):
    def setUp(self):
        self.seller = make_user("Coop Seller")
        self.org = Organization.objects.create(name="Mbale Coffee Coop", org_type="cooperative", plan="growth")
        OrgMembership.objects.create(organization=self.org, user=self.seller, role="owner")
        self.listing = Listing.objects.create(
            seller=self.seller, organization=self.org, name="Arabica coffee", category="Cereals",
            quantity=5000, unit="kg", price=8000, district="Mbale", min_order_qty=100,
        )
        self.buyer = make_user("Exporter", role="buyer")
        self.b = client_for(self.buyer)
        self.s = client_for(self.seller)
        patcher = mock.patch("trade.views.send_sms")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_product_page_is_public_and_counts_views(self):
        res = self.client.get(f"/api/v1/trade/products/{self.listing.slug}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["seller"]["name"], "Mbale Coffee Coop")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.views_count, 1)

    def test_quotation_round_trip_creates_org_order(self):
        res = self.b.post("/api/v1/trade/quotation-requests/", {"listing": self.listing.id, "quantity": 50}, format="json")
        self.assertEqual(res.status_code, 400)  # below minimum order
        res = self.b.post("/api/v1/trade/quotation-requests/", {"listing": self.listing.id, "quantity": 1000}, format="json")
        self.assertEqual(res.status_code, 201)
        valid = (timezone.localdate() + timedelta(days=7)).isoformat()
        with self.captureOnCommitCallbacks(execute=True):
            q = self.s.post(f"/api/v1/trade/quotation-requests/{res.data['id']}/quote/",
                            {"unit_price": 7600, "valid_until": valid}, format="json")
        self.assertEqual(q.status_code, 201)
        # the buyer cannot quote their own request
        self.assertEqual(self.b.post(f"/api/v1/trade/quotation-requests/{res.data['id']}/quote/",
                                     {"unit_price": 1, "valid_until": valid}, format="json").status_code, 403)
        acc = self.b.post(f"/api/v1/trade/quotations/{q.data['id']}/accept/", {}, format="json")
        self.assertEqual(acc.status_code, 200)
        order = Order.objects.get(pk=acc.data["order"]["id"])
        self.assertEqual((order.seller_organization, order.price_per_unit, order.quantity), (self.org, 7600, 1000))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.quantity, 4000)
        self.assertEqual(self.s.get(f"/api/v1/org/{self.org.slug}/sales-orders/").data["count"], 1)

    def test_cart_checkout_groups_by_seller(self):
        self.assertEqual(self.s.post("/api/v1/trade/cart/", {"listing": self.listing.id, "quantity": 100},
                                     format="json").status_code, 400)  # own product
        self.assertEqual(self.b.post("/api/v1/trade/cart/", {"listing": self.listing.id, "quantity": 200},
                                     format="json").status_code, 201)
        cart = self.b.get("/api/v1/trade/cart/").data
        self.assertEqual((cart["count"], cart["total"]), (1, 1_600_000))
        res = self.b.post("/api/v1/trade/cart/checkout/", {}, format="json")
        self.assertEqual(res.status_code, 201)
        # The cart requests quotes (rule Q2): one request per product, and no order yet.
        self.assertEqual(res.data["count"], 1)
        self.assertEqual(res.data["requests"][0]["status"], "open")
        self.assertFalse(Order.objects.exists())
        self.assertEqual(self.b.get("/api/v1/trade/cart/").data["count"], 0)

    def test_listing_products_needs_growth_plan(self):
        self.org.plan = "starter"
        self.org.save(update_fields=["plan"])
        res = self.s.post(f"/api/v1/org/{self.org.slug}/products/", {
            "name": "Robusta", "category": "Cereals", "quantity": 100, "unit": "kg", "price": 6000}, format="json")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.data["code"], "plan_feature_required")


class PublicSiteTests(TestCase):
    def test_plans_and_stats(self):
        plans = self.client.get("/api/v1/public/plans/").json()
        self.assertEqual([p["plan"] for p in plans], ["starter", "growth", "prime", "enterprise"])
        self.assertIn("marketplace_selling", plans[1]["features"])
        self.assertEqual(self.client.get("/api/v1/public/stats/").status_code, 200)
