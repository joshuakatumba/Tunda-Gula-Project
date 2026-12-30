from datetime import date, timedelta
from unittest import mock

from django.utils import timezone

from accounts.models import User
from listings.models import Listing
from organizations.tests import OrgTestBase, client_for, make_user

from . import limits
from .models import AccountPlan


class AccountLimitTests(OrgTestBase):
    def setUp(self):
        super().setUp()
        self.seller = make_user("Solo Seller")
        self.s = client_for(self.seller)

    def _list(self):
        return self.s.post("/api/v1/listings/", {"name": "Maize", "category": "Cereals", "quantity": 10, "unit": "kg", "price": 1000,
                                                 "grade": "A", "district": "Wakiso"}, format="json")

    def test_free_seller_is_capped_and_pro_is_not(self):
        for _ in range(5):
            self.assertEqual(self._list().status_code, 201)
        r = self._list()
        self.assertEqual((r.status_code, r.json()["code"], r.json()["limit"]), (403, "plan_limit", 5))
        plan = AccountPlan.objects.create(user=self.seller, plan="pro", paid_until=timezone.localdate())
        self.assertEqual(self._list().status_code, 201)
        plan.paid_until -= timedelta(days=1)
        plan.save()
        self.assertEqual(self._list().status_code, 403)  # Pro ran out; nothing already listed is lost
        self.assertEqual(Listing.objects.filter(seller=self.seller, is_active=True).count(), 6)

    def test_plan_page_and_upgrade_request(self):
        body = self.s.get("/api/v1/billing/me/").json()
        self.assertEqual(body["usage"]["listings"], {"used": 0, "limit": 5})
        self.assertTrue(self.s.post("/api/v1/billing/me/").json()["upgrade_requested"])
        self.assertEqual(limits.account_plan(self.seller), "free")  # only staff can switch Pro on

    def test_buyer_requests_are_capped(self):
        buyer = client_for(make_user("A Buyer", role="buyer"))
        body = {"product_name": "Beans", "category": "Cereals", "quantity": 100, "unit": "kg",
                "deadline": (date.today() + timedelta(days=9)).isoformat(), "district": "Kampala"}
        codes = [buyer.post("/api/v1/trade/buyer-requests/", body, format="json") for _ in range(4)]
        self.assertEqual([r.status_code for r in codes], [201, 201, 201, 403], codes[0].content)


class OrgLimitTests(OrgTestBase):
    def test_starter_cannot_see_paid_features(self):
        for path in ("marketplace/analytics/", "reports/farmers.csv"):
            r = self.c.get(f"{self.base}/{path}")
            self.assertEqual(r.status_code, 403, path)
        self.org.apply_plan_limits("premium")
        self.org.save()
        for path in ("marketplace/analytics/", "reports/farmers.csv"):
            self.assertEqual(self.c.get(f"{self.base}/{path}").status_code, 200, path)
            _, clerk = self.add_member("clerk")
            self.assertEqual(clerk.get(f"{self.base}/{path}").status_code, 403, path)

    def test_viewer_does_not_see_farmer_contacts(self):
        _, viewer = self.add_member("viewer")
        _, clerk = self.add_member("clerk")
        self.assertEqual(viewer.get(f"{self.base}/outgrowers/").json()["results"][0]["phone"], "")
        self.assertTrue(clerk.get(f"{self.base}/outgrowers/").json()["results"][0]["phone"])

    def test_centres_are_capped_and_usage_is_reported(self):
        self.assertEqual(self.c.post(f"{self.base}/centres/", {"name": "Second", "district": "Wakiso"}, format="json").status_code, 201)
        self.assertEqual(self.c.post(f"{self.base}/centres/", {"name": "Third", "district": "Wakiso"}, format="json").status_code, 403)
        self.assertEqual(self.c.get(f"{self.base}/usage/").json()["usage"]["centres"], {"used": 2, "limit": 2})

    def test_metered_use_never_passes_the_limit(self):
        self.assertEqual([limits.take("t", "x", "p", 2) for _ in range(3)], [True, True, False])
        limits.give_back("t", "x", "p")
        self.assertTrue(limits.take("t", "x", "p", 2))
        self.assertFalse(limits.take("t", "big", "p", 10, 11))


class StaffTests(OrgTestBase):
    def test_staff_are_not_capped(self):
        with mock.patch.object(User, "is_staff_member", True):
            self.assertIsNone(limits.check_account(self.owner, "listings"))
            self.assertTrue(limits.take_translation(self.owner, limits.TRANSLATE_DAILY["pro"] + 1))
