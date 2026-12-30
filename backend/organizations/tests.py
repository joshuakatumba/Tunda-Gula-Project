from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from .models import (
    AuditEvent,
    CollectionCentre,
    CollectionRecord,
    OrgMembership,
    Organization,
    Outgrower,
    Shipment,
    TraceableBatch,
    Transporter,
)

_phone_seq = iter(range(100, 999))


def make_user(name, role="seller"):
    n = next(_phone_seq)
    return User.objects.create_user(
        phone=f"+256772111{n:03d}", email=f"user{n}@test.ug", name=name, role=role, is_verified=True
    )


def client_for(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


class OrgTestBase(TestCase):
    def setUp(self):
        self.owner = make_user("Coop Owner")
        self.org = Organization.objects.create(name="Wakiso Growers Coop", org_type="cooperative", district="Wakiso")
        OrgMembership.objects.create(organization=self.org, user=self.owner, role="owner")
        self.centre = CollectionCentre.objects.create(organization=self.org, name="Kira Hub", district="Wakiso", manager=self.owner)
        self.farmer = Outgrower.objects.create(
            organization=self.org, full_name="Sarah Nambi", phone="+256772555001", district="Wakiso", primary_crop="Maize"
        )
        self.c = client_for(self.owner)
        self.base = f"/api/v1/org/{self.org.slug}"

    def add_member(self, role, name=None):
        user = make_user(name or f"{role} user")
        OrgMembership.objects.create(organization=self.org, user=user, role=role)
        return user, client_for(user)

    def collect(self, client=None, **overrides):
        payload = {
            "centre": self.centre.id, "outgrower": self.farmer.id, "crop_name": "Maize grain",
            "category": "Cereals", "grade": "A", "weight_kg": 200, "price_per_kg": 1500, "advance_deducted": 50000,
        }
        payload.update(overrides)
        with mock.patch("organizations.views.core.send_sms") as sms, self.captureOnCommitCallbacks(execute=True):
            res = (client or self.c).post(f"{self.base}/collections/", payload, format="json")
        return res, sms


class OrganizationTests(OrgTestBase):
    def test_create_org_makes_owner_with_slug_and_starter_plan(self):
        user = make_user("Exporter")
        res = client_for(user).post("/api/v1/org/", {"name": "Masaka Coffee Exporters", "org_type": "exporter", "plan": "enterprise"}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["plan"], "starter")
        self.assertEqual(res.data["slug"], "masaka-coffee-exporters")
        self.assertEqual(res.data["my_role"], "owner")

    def test_plan_cannot_be_changed_by_patch(self):
        res = self.c.patch(f"{self.base}/", {"plan": "enterprise", "district": "Mukono"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.org.refresh_from_db()
        self.assertEqual(self.org.plan, "starter")
        self.assertEqual(self.org.district, "Mukono")

    def test_upgrade_is_pending_until_staff_activates(self):
        res = self.c.post(f"{self.base}/subscribe/", {"plan": "premium"}, format="json")
        self.assertEqual(res.status_code, 202)
        self.org.refresh_from_db()
        self.assertEqual(self.org.plan, "starter")
        self.assertEqual(self.org.plan_status, "pending_payment")
        self.assertEqual(self.org.requested_plan, "premium")

    def test_only_owner_can_change_plan(self):
        _, mgr = self.add_member("manager")
        self.assertEqual(mgr.post(f"{self.base}/subscribe/", {"plan": "premium"}, format="json").status_code, 403)

    def test_downgrade_blocked_when_over_quota(self):
        self.org.apply_plan_limits("premium")
        self.org.save()
        for i in range(4):
            self.add_member("clerk", f"Clerk {i}")
        res = self.c.post(f"{self.base}/subscribe/", {"plan": "starter"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_viewer_cannot_edit_profile(self):
        _, viewer = self.add_member("viewer")
        self.assertEqual(viewer.patch(f"{self.base}/", {"district": "Lira"}, format="json").status_code, 403)


class TenantIsolationTests(OrgTestBase):
    ENDPOINTS = ["", "members/", "outgrowers/", "centres/", "collections/", "batches/", "projects/",
                 "transporters/", "shipments/", "financing/", "audit/", "invoice.csv"]

    def test_outsider_gets_404_everywhere(self):
        outsider = client_for(make_user("Outsider"))
        for ep in self.ENDPOINTS:
            with self.subTest(ep=ep):
                self.assertEqual(outsider.get(f"{self.base}/{ep}").status_code, 404)

    def test_unauthenticated_rejected(self):
        self.assertIn(APIClient().get(f"{self.base}/outgrowers/").status_code, (401, 403))

    def test_removed_member_loses_access(self):
        user, clerk = self.add_member("clerk")
        OrgMembership.objects.filter(user=user).update(is_active=False)
        self.assertEqual(clerk.get(f"{self.base}/outgrowers/").status_code, 404)

    def test_cannot_reference_other_orgs_records(self):
        other = Organization.objects.create(name="Other Coop", district="Lira")
        other_centre = CollectionCentre.objects.create(organization=other, name="Lira Hub", district="Lira")
        other_farmer = Outgrower.objects.create(organization=other, full_name="Okello John", phone="+256772555099", district="Lira")
        other_truck = Transporter.objects.create(organization=other, company_or_driver="Lira Haulage", phone="+256772555098")

        res, _ = self.collect(centre=other_centre.id)
        self.assertEqual(res.status_code, 400)
        res, _ = self.collect(outgrower=other_farmer.id)
        self.assertEqual(res.status_code, 400)

        batch = TraceableBatch.objects.create(organization=self.org, crop_name="Maize", total_kg=10, remaining_kg=10)
        res = self.c.post(f"{self.base}/shipments/", {"transporter": other_truck.id, "batch": batch.id, "origin": "Kira", "destination": "Kampala"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("transporter", res.data)


class FarmerTests(OrgTestBase):
    def test_duplicate_phone_rejected_in_any_format(self):
        res = self.c.post(f"{self.base}/outgrowers/", {"full_name": "Sarah N. Again", "phone": "0772555001"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("phone", res.data)

    def test_farmer_quota_enforced(self):
        self.org.max_farmers = 1
        self.org.save()
        res = self.c.post(f"{self.base}/outgrowers/", {"full_name": "New Farmer", "phone": "0772555002"}, format="json")
        self.assertEqual((res.status_code, res.json()["code"]), (403, "plan_limit"))

    def test_viewer_reads_but_cannot_register(self):
        _, viewer = self.add_member("viewer")
        self.assertEqual(viewer.get(f"{self.base}/outgrowers/").status_code, 200)
        res = viewer.post(f"{self.base}/outgrowers/", {"full_name": "New Farmer", "phone": "0772555002"}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_search(self):
        res = self.c.get(f"{self.base}/outgrowers/?q=nambi")
        self.assertEqual(res.data["count"], 1)

    def test_delete_deactivates(self):
        res = self.c.delete(f"{self.base}/outgrowers/{self.farmer.id}/")
        self.assertEqual(res.status_code, 204)
        self.farmer.refresh_from_db()
        self.assertFalse(self.farmer.is_active)


class CollectionTests(OrgTestBase):
    def test_collection_creates_batch_sends_receipt_and_audits(self):
        res, sms = self.collect()
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["gross_amount"], 300000)
        self.assertEqual(res.data["net_payable"], 250000)
        sms.assert_called_once()
        self.assertIn("UGX 250,000", sms.call_args[0][1])
        self.assertTrue(AuditEvent.objects.filter(organization=self.org, action="collection.recorded").exists())

        res2, _ = self.collect(weight_kg=100, advance_deducted=0)
        self.assertEqual(res2.data["batch"], res.data["batch"])
        self.assertEqual(TraceableBatch.objects.get(pk=res.data["batch"]).total_kg, 300)

    def test_advance_cannot_exceed_gross(self):
        res, _ = self.collect(weight_kg=10, price_per_kg=1000, advance_deducted=20000)
        self.assertEqual(res.status_code, 400)

    def test_zero_weight_rejected(self):
        res, _ = self.collect(weight_kg=0)
        self.assertEqual(res.status_code, 400)

    def test_records_are_append_only(self):
        res, _ = self.collect()
        url = f"{self.base}/collections/{res.data['id']}/"
        self.assertEqual(self.c.patch(url, {"weight_kg": 1}, format="json").status_code, 405)
        self.assertEqual(self.c.delete(url).status_code, 405)

    def test_payment_recording_rules(self):
        res, _ = self.collect()
        pay_url = f"{self.base}/collections/{res.data['id']}/pay/"

        _, clerk = self.add_member("clerk")
        self.assertEqual(clerk.post(pay_url, {"payment_method": "cash"}, format="json").status_code, 403)

        _, acct = self.add_member("accountant")
        r = acct.post(pay_url, {"payment_method": "mobile_money"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("payment_reference", r.data)

        with mock.patch("organizations.views.core.send_sms") as sms, self.captureOnCommitCallbacks(execute=True):
            r = acct.post(pay_url, {"payment_method": "mobile_money", "payment_reference": "MP240117.1234"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["payout_status"], "paid")
        self.assertIn("recorded", sms.call_args[0][1])
        self.assertNotIn("sent via", sms.call_args[0][1])

        r = acct.post(pay_url, {"payment_method": "cash"}, format="json")
        self.assertEqual(r.status_code, 400)
        rec = CollectionRecord.objects.get(pk=res.data["id"])
        self.assertEqual(rec.payment_reference, "MP240117.1234")


class BatchTests(OrgTestBase):
    def test_publish_needs_premium_plan(self):
        res, _ = self.collect()
        r = self.c.post(f"{self.base}/batches/{res.data['batch']}/publish/", {"quantity": 10, "price": 1800}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_publish_and_public_trace_hides_personal_data(self):
        self.org.apply_plan_limits("premium")
        self.org.save()
        res, _ = self.collect()
        batch_id, code = res.data["batch"], res.data["batch_code"]
        over = self.c.post(f"{self.base}/batches/{batch_id}/publish/", {"quantity": 999, "price": 1800}, format="json")
        self.assertEqual(over.status_code, 400)

        pub = self.c.post(f"{self.base}/batches/{batch_id}/publish/", {"quantity": 120, "price": 1800}, format="json")
        self.assertEqual(pub.status_code, 201)
        self.assertEqual(pub.data["batch"]["remaining_kg"], 80)

        trace = APIClient().get(f"/api/v1/org/trace/{code}/")
        self.assertEqual(trace.status_code, 200)
        self.assertEqual(trace.data["farmer_count"], 1)
        body = str(trace.data)
        self.assertNotIn(self.farmer.phone, body)
        self.assertNotIn(self.farmer.full_name, body)

    def test_clerk_cannot_publish(self):
        res, _ = self.collect()
        _, clerk = self.add_member("clerk")
        r = clerk.post(f"{self.base}/batches/{res.data['batch']}/publish/", {"quantity": 10, "price": 1800}, format="json")
        self.assertEqual(r.status_code, 403)


class MemberTests(OrgTestBase):
    def test_manager_cannot_grant_manager_or_touch_owner(self):
        _, mgr = self.add_member("manager")
        target = make_user("Target")
        r = mgr.post(f"{self.base}/members/", {"identifier": target.email, "role": "manager"}, format="json")
        self.assertEqual(r.status_code, 403)

        owner_m = OrgMembership.objects.get(user=self.owner)
        r = mgr.patch(f"{self.base}/members/{owner_m.id}/", {"role": "viewer"}, format="json")
        self.assertEqual(r.status_code, 403)
        r = mgr.delete(f"{self.base}/members/{owner_m.id}/")
        self.assertEqual(r.status_code, 403)

    def test_last_owner_cannot_leave_or_be_demoted(self):
        owner_m = OrgMembership.objects.get(user=self.owner)
        self.assertEqual(self.c.patch(f"{self.base}/members/{owner_m.id}/", {"role": "manager"}, format="json").status_code, 400)
        self.assertEqual(self.c.delete(f"{self.base}/members/{owner_m.id}/").status_code, 400)

    def test_invite_by_phone_and_duplicate_rejected(self):
        target = make_user("Clerk Person")
        local = "0" + target.phone[4:]
        r = self.c.post(f"{self.base}/members/", {"identifier": local, "role": "clerk"}, format="json")
        self.assertEqual(r.status_code, 201)
        r = self.c.post(f"{self.base}/members/", {"identifier": target.email, "role": "clerk"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_invalid_role_rejected(self):
        target = make_user("Someone")
        r = self.c.post(f"{self.base}/members/", {"identifier": target.email, "role": "superuser"}, format="json")
        self.assertEqual(r.status_code, 400)


class ShipmentTests(OrgTestBase):
    def test_status_only_moves_forward(self):
        truck = Transporter.objects.create(organization=self.org, company_or_driver="Kira Haulage", phone="+256772555097")
        batch = TraceableBatch.objects.create(organization=self.org, crop_name="Maize", total_kg=10, remaining_kg=10)
        r = self.c.post(f"{self.base}/shipments/", {"transporter": truck.id, "batch": batch.id, "origin": "Kira", "destination": "Kampala", "status": "delivered"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["status"], "assigned")
        url = f"{self.base}/shipments/{r.data['id']}/status/"
        self.assertEqual(self.c.post(url, {"status": "in_transit"}, format="json").status_code, 200)
        self.assertEqual(self.c.post(url, {"status": "picked_up"}, format="json").status_code, 400)
        self.assertEqual(self.c.post(url, {"status": "delivered"}, format="json").status_code, 400)
        done = self.c.post(url, {"status": "delivered", "received_by": "Okello Stores"}, format="json")
        self.assertEqual(done.status_code, 200)
        self.assertIsNotNone(done.data["delivered_at"])
        self.assertEqual(Shipment.objects.get(pk=r.data["id"]).status, "delivered")

    def test_shipment_needs_batch_or_order(self):
        truck = Transporter.objects.create(organization=self.org, company_or_driver="Kira Haulage", phone="+256772555097")
        r = self.c.post(f"{self.base}/shipments/", {"transporter": truck.id, "origin": "Kira", "destination": "Kampala"}, format="json")
        self.assertEqual(r.status_code, 400)


class FinanceAndReportTests(OrgTestBase):
    def test_financing_hidden_while_switched_off(self):
        with override_settings(FINANCING_ENABLED=False):
            self.assertEqual(self.c.get(f"{self.base}/financing/").status_code, 404)

    @override_settings(FINANCING_ENABLED=True)
    def test_financing_restricted_to_finance_roles(self):
        _, viewer = self.add_member("viewer")
        self.assertEqual(viewer.get(f"{self.base}/financing/").status_code, 403)
        r = self.c.post(f"{self.base}/financing/", {"requested_amount": 5_000_000, "purpose": "Working capital for maize season", "partner_financier": "Wakiso SACCO"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertIn("total_collected_kg", r.data["evidence_snapshot"])

    def test_statement_csv(self):
        _, clerk = self.add_member("clerk")
        self.assertEqual(clerk.get(f"{self.base}/invoice.csv").status_code, 403)
        self.assertEqual(self.c.get(f"{self.base}/invoice.csv?month=2026-13").status_code, 400)
        r = self.c.get(f"{self.base}/invoice.csv?month=2026-12")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Grand total", r.content.decode())

    def test_audit_log_for_admins_only(self):
        self.collect()
        _, viewer = self.add_member("viewer")
        self.assertEqual(viewer.get(f"{self.base}/audit/").status_code, 403)
        r = self.c.get(f"{self.base}/audit/")
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(r.data["count"], 1)

    def test_csv_formula_injection_neutralised(self):
        from .views.core import safe_cell
        self.assertEqual(safe_cell("=HYPERLINK(1)"), "'=HYPERLINK(1)")
        self.assertEqual(safe_cell("Maize"), "Maize")
