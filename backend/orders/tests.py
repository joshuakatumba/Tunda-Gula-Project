from unittest import mock

from django.test import TestCase

from listings.models import Listing
from organizations.tests import client_for, make_user

from .models import Order


class OrderApiTests(TestCase):
    """From placing an order to the buyer confirming it arrived."""

    def setUp(self):
        self.seller, self.buyer = make_user("Grace Nakato"), make_user("Kampala Fresh", role="buyer")
        self.s, self.b = client_for(self.seller), client_for(self.buyer)
        self.listing = Listing.objects.create(seller=self.seller, name="Maize", category="Cereals", quantity=100, unit="kg", price=1000)
        patcher = mock.patch("notifications.sms.send_sms")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_order_goes_from_placed_to_delivered(self):
        # Direct buying is closed (rule Q2): the order comes from an accepted quote.
        r = self.b.post("/api/v1/orders/", {"listing": self.listing.pk, "quantity": 10, "delivery_mode": "Motorcycle"}, format="json")
        self.assertEqual(r.status_code, 410)
        qr = self.b.post("/api/v1/trade/quotation-requests/", {"listing": self.listing.pk, "quantity": 10}, format="json")
        self.assertEqual(qr.status_code, 201, qr.content)
        q = self.s.post(f"/api/v1/trade/quotation-requests/{qr.data['id']}/quote/",
                        {"unit_price": 1000, "valid_until": "2999-01-01"}, format="json")
        self.assertEqual(q.status_code, 201, q.content)
        a = self.b.post(f"/api/v1/trade/quotations/{q.data['id']}/accept/", {"delivery_mode": "Motorcycle"}, format="json")
        self.assertEqual(a.status_code, 200, a.content)
        order = Order.objects.get()
        for client in (self.s, self.b):
            self.assertEqual(client.get("/api/v1/orders/").status_code, 200)
            self.assertEqual(client.get(f"/api/v1/orders/{order.pk}/").status_code, 200)
        url = f"/api/v1/orders/{order.pk}/"
        self.assertEqual(self.s.post(url + "accept/").status_code, 200)
        self.assertEqual(self.b.post(url + "dispatch/").status_code, 403)
        self.assertEqual(self.s.post(url + "dispatch/", {"delivery_mode": "Motorcycle"}, format="json").status_code, 200)
        self.assertEqual(self.s.post(url + "deliver/").status_code, 403)  # only the buyer releases the money
        self.assertEqual(self.b.post(url + "deliver/").status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, "delivered")

    def test_strangers_see_nothing(self):
        Order.objects.create(buyer=self.buyer, seller=self.seller, listing=self.listing, item_name="Maize", unit="kg", quantity=1, price_per_unit=1000)
        stranger = client_for(make_user("Other Buyer", role="buyer"))
        r = stranger.get("/api/v1/orders/").json()
        self.assertEqual(r["results"] if isinstance(r, dict) else r, [])
