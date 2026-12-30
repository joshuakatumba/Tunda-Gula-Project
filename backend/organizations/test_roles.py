"""
The "who can do what" rules (R1 to R8), checked by a machine that plays the admin, a buyer,
a farmer, a cooperative owner and a stranger, and fires random sequences of real API calls.
After every step every rule is checked. The rules are stated in TUNDA_GULA_DISCUSSION.md, section 11.

  R1  the admin's trading actions are all refused and save nothing
  R2  the admin cannot create an organization; the number of organizations does not change
  R3  the admin never holds an active membership, whichever path tries to add one
  R4  a buyer cannot create an organization
  R5  only a seller creates an organization, and the creator is its only owner
  R6  the admin's look inside an organization only reads; write methods are refused
  R7  every admin look writes exactly one audit line in that organization; audit lines never change
  R8  members never lose access because of something the admin did
"""

import itertools
from datetime import timedelta
from unittest import mock

from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from hypothesis import HealthCheck, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from rest_framework.test import APIClient

from accounts.models import User
from accounts.permissions import is_platform_admin
from listings.models import Listing
from orders.models import Order
from organizations.models import AuditEvent, OrgMembership, Organization
from trade.models import BuyerRequest, CartItem, Inquiry, Message, Quotation, QuotationRequest

_seq = itertools.count(1)
LOOK = "admin.viewed"
ORG_TYPES = [t.value for t in Organization.OrgType]


def person(role, **extra):
    n = next(_seq)
    return User.objects.create_user(phone=f"+2567780{n:05d}", email=f"r{n}@roles.ug", name=f"{role.title()} {n}",
                                    role=role, is_verified=True, **extra)


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def soon(days=7):
    return (timezone.localdate() + timedelta(days=days)).isoformat()


def trade_counts():
    return (QuotationRequest.objects.count(), Quotation.objects.count(), Order.objects.count(),
            CartItem.objects.count(), BuyerRequest.objects.count(), Inquiry.objects.count(), Message.objects.count())


def everything():
    """What a read-only look must leave exactly as it found it (audit lines are checked on their own)."""
    return (trade_counts(), Organization.objects.count(),
            sorted(OrgMembership.objects.filter(is_active=True).values_list("organization_id", "user_id", "role")),
            sorted(Organization.objects.values_list("pk", "name", "plan", "is_verified")))


class World:
    """People, one cooperative and one open deal of every kind, so every admin trading call has a valid target."""

    def __init__(self):
        self.admin = person("admin", is_staff=True)
        self.buyer = person("buyer")
        self.farmer = person("seller")
        self.owner = person("seller")
        self.stranger = person("seller")
        self.staff = person("seller", is_staff=True)  # a staff account counts as the admin, whatever its role
        self.people = {"admin": self.admin, "buyer": self.buyer, "farmer": self.farmer,
                       "owner": self.owner, "stranger": self.stranger, "staff": self.staff}
        self.clients = {name: client(u) for name, u in self.people.items()}
        r = self.clients["owner"].post("/api/v1/org/", {"name": "Bugisu Growers", "org_type": "cooperative",
                                                        "district": "Mbale"}, format="json")
        assert r.status_code == 201, r.content
        self.org = Organization.objects.get(slug=r.data["slug"])
        self.listing = Listing.objects.create(seller=self.farmer, name="Beans", category="Legumes", quantity=500,
                                              unit="kg", price=3000, district="Mbale")
        r = self.clients["buyer"].post("/api/v1/trade/quotation-requests/",
                                       {"listing": self.listing.pk, "quantity": 5}, format="json")
        assert r.status_code == 201, r.content
        self.request_id = r.data["id"]
        r = client(self.farmer).post(f"/api/v1/trade/quotation-requests/{self.request_id}/quote/",
                                     {"unit_price": 2900, "valid_until": soon()}, format="json")
        assert r.status_code == 201, r.content
        self.quote_id = r.data["id"]
        r = self.clients["buyer"].post("/api/v1/trade/buyer-requests/", {
            "product_name": "Maize", "category": "Cereals", "quantity": 100, "unit": "kg", "deadline": soon(10)},
            format="json")
        assert r.status_code == 201, r.content
        self.buyer_request_id = r.data["id"]

    def trading_calls(self):
        """Every way to trade, each with a payload a buyer or seller could use successfully."""
        return {
            "request_quote": ("/api/v1/trade/quotation-requests/", {"listing": self.listing.pk, "quantity": 5}),
            "send_quote": (f"/api/v1/trade/quotation-requests/{self.request_id}/quote/",
                           {"unit_price": 2800, "valid_until": soon()}),
            "accept": (f"/api/v1/trade/quotations/{self.quote_id}/accept/", {"delivery_mode": "Motor truck"}),
            "add_to_cart": ("/api/v1/trade/cart/", {"listing": self.listing.pk, "quantity": 5}),
            "checkout": ("/api/v1/trade/cart/checkout/", {}),
            "buyer_request": ("/api/v1/trade/buyer-requests/", {
                "product_name": "Rice", "category": "Cereals", "quantity": 50, "unit": "kg", "deadline": soon(9)}),
            "respond": (f"/api/v1/trade/buyer-requests/{self.buyer_request_id}/respond/",
                        {"unit_price": 1200, "valid_until": soon()}),
            "inquiry": ("/api/v1/trade/inquiries/", {"listing": self.listing.pk, "kind": "question",
                                                     "message": "Is it dry?"}),
        }


class RolesFlow(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.savepoint = transaction.savepoint()
        self.w = World()
        self.orgs = [self.w.org]
        self.looks = {self.w.org.pk: 0}
        self.members = set(OrgMembership.objects.filter(is_active=True).values_list("organization_id", "user_id"))

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)

    actor = st.sampled_from(["admin", "staff", "buyer", "farmer", "owner", "stranger"])

    # ── R1 ──
    @rule(call=st.sampled_from(["request_quote", "send_quote", "accept", "add_to_cart", "checkout",
                                "buyer_request", "respond", "inquiry"]))
    def admin_tries_to_trade(self, call):
        url, data = self.w.trading_calls()[call]
        before = everything()
        r = self.w.clients["admin"].post(url, data, format="json")
        assert r.status_code in (400, 403, 404), f"{call}: admin got {r.status_code}"
        assert everything() == before, f"{call}: a refused admin action saved something"

    # ── R2, R4, R5 ──
    @rule(actor=actor, org_type=st.sampled_from(ORG_TYPES))
    def create_org(self, actor, org_type):
        u = self.w.people[actor]
        n = Organization.objects.count()
        owned = OrgMembership.objects.filter(user=u, role="owner", is_active=True).count()
        r = self.w.clients[actor].post("/api/v1/org/", {"name": f"Org {next(_seq)}", "org_type": org_type},
                                       format="json")
        allowed = u.role == "seller" and not is_platform_admin(u) and org_type != "bulk_buyer" and owned < 5
        if allowed:
            assert r.status_code == 201, r.content
            org = Organization.objects.get(slug=r.data["slug"])
            owners = list(org.memberships.filter(role="owner", is_active=True).values_list("user_id", flat=True))
            assert owners == [u.pk], "the creator must be the only owner"  # R5
            self.orgs.append(org)
            self.looks[org.pk] = 0
            self.members.add((org.pk, u.pk))
        else:
            assert r.status_code >= 400, f"{actor} created a {org_type} organization"
            assert Organization.objects.count() == n  # R2, R4

    # ── R3 ──
    @rule(invitee=actor, pick=st.integers(0, 9), role=st.sampled_from(["clerk", "viewer", "manager"]))
    def owner_invites(self, invitee, pick, role):
        org = self.orgs[pick % len(self.orgs)]
        owner = org.memberships.get(role="owner").user
        u = self.w.people[invitee]
        r = client(owner).post(f"/api/v1/org/{org.slug}/members/", {"identifier": u.phone, "role": role},
                               format="json")
        if is_platform_admin(u):
            assert r.status_code == 400, f"the admin was added to {org.name}"
        elif u.role == "buyer":  # R3b: workspaces are for sellers only
            assert r.status_code == 400, f"a buyer was added to {org.name}"
        elif (org.pk, u.pk) not in self.members:
            if r.status_code == 201:
                self.members.add((org.pk, u.pk))
            else:  # the only other honest answer is the plan's team-size limit
                assert r.data.get("code") == "plan_limit", r.content

    @rule(pick=st.integers(0, 9))
    def anyone_saves_an_admin_membership_directly(self, pick):
        """The Django admin site and any other code path go through the model, so the model refuses."""
        org = self.orgs[pick % len(self.orgs)]
        try:
            with transaction.atomic():
                OrgMembership.objects.create(organization=org, user=self.w.admin, role="viewer")
        except Exception:
            pass
        else:
            raise AssertionError("the model saved an admin membership")

    # ── R6, R7 ──
    @rule(pick=st.integers(0, 9))
    def admin_looks(self, pick):
        org = self.orgs[pick % len(self.orgs)]
        before = everything()
        lines = AuditEvent.objects.filter(organization=org).count()
        r = self.w.clients["admin"].get(f"/api/v1/platform/orgs/{org.slug}/")
        assert r.status_code == 200, r.content
        assert everything() == before, "a look changed something"  # R6
        assert AuditEvent.objects.filter(organization=org).count() == lines + 1  # R7: exactly one line
        line = AuditEvent.objects.filter(organization=org).first()
        assert line.action == LOOK and line.actor_id == self.w.admin.pk
        self.looks[org.pk] += 1

    @rule(pick=st.integers(0, 9), method=st.sampled_from(["post", "put", "patch", "delete"]))
    def admin_tries_to_write_through_the_look(self, pick, method):
        org = self.orgs[pick % len(self.orgs)]
        before, lines = everything(), AuditEvent.objects.count()
        r = getattr(self.w.clients["admin"], method)(f"/api/v1/platform/orgs/{org.slug}/",
                                                     {"name": "Renamed", "plan": "enterprise"}, format="json")
        assert r.status_code == 405, f"{method} got {r.status_code}"
        assert everything() == before and AuditEvent.objects.count() == lines  # R6

    @rule(actor=st.sampled_from(["buyer", "farmer", "owner", "stranger"]), pick=st.integers(0, 9))
    def others_cannot_use_the_look(self, actor, pick):
        org = self.orgs[pick % len(self.orgs)]
        lines = AuditEvent.objects.count()
        for url in ("/api/v1/platform/orgs/", f"/api/v1/platform/orgs/{org.slug}/"):
            assert self.w.clients[actor].get(url).status_code == 403
        assert AuditEvent.objects.count() == lines

    @rule(pick=st.integers(0, 9), change=st.booleans())
    def anyone_edits_an_audit_line(self, pick, change):
        org = self.orgs[pick % len(self.orgs)]
        line = AuditEvent.objects.filter(organization=org).first()
        if line is None:
            return
        before = (line.pk, line.action, line.summary)
        try:
            with transaction.atomic():
                if change:
                    line.summary = "nothing happened here"
                    line.save()
                else:
                    line.delete()
        except Exception:
            pass
        fresh = AuditEvent.objects.filter(pk=before[0]).first()
        assert fresh is not None and (fresh.pk, fresh.action, fresh.summary) == before  # R7

    # ── invariants ──
    @invariant()
    def r3_admin_has_no_membership(self):
        assert not OrgMembership.objects.filter(user__in=[self.w.admin, self.w.staff], is_active=True).exists()
        assert not OrgMembership.objects.filter(user__role="buyer", is_active=True).exists()  # R3b

    @invariant()
    def r5_every_org_has_a_seller_owner(self):
        for org in self.orgs:
            owners = User.objects.filter(org_memberships__organization=org, org_memberships__role="owner",
                                         org_memberships__is_active=True)
            assert owners.exists() and all(o.role == "seller" and not is_platform_admin(o) for o in owners)

    @invariant()
    def r7_owner_sees_every_look(self):
        for org in self.orgs:
            assert AuditEvent.objects.filter(organization=org, action=LOOK).count() == self.looks[org.pk]

    @invariant()
    def r8_members_keep_access(self):
        now = set(OrgMembership.objects.filter(is_active=True).values_list("organization_id", "user_id"))
        assert now == self.members, f"lost: {self.members - now}, gained: {now - self.members}"


class RolesRulesTest(TestCase):
    def test_roles_rules_hold_for_random_action_sequences(self):
        throttle = mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True)
        sms = mock.patch("notifications.sms.send_sms")
        notify = mock.patch("trade.views.notify")
        with throttle, sms, notify:
            run_state_machine_as_test(RolesFlow, settings=settings(
                max_examples=30, stateful_step_count=25, deadline=None,
                suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))


class RolesRuleScenarios(TestCase):
    """Fixed checks that keep the machine honest."""

    def setUp(self):
        for target in ("trade.views.notify", "notifications.sms.send_sms"):
            p = mock.patch(target)
            p.start()
            self.addCleanup(p.stop)
        self.w = World()

    def test_r1_the_same_calls_work_for_real_traders(self):
        """Positive control: the admin is refused because it is the admin, not because the payload is wrong."""
        calls = self.w.trading_calls()
        buyer, farmer = self.w.clients["buyer"], client(self.w.farmer)
        for name in ("request_quote", "add_to_cart", "checkout", "buyer_request", "inquiry"):
            url, data = calls[name]
            self.assertLess(buyer.post(url, data, format="json").status_code, 300, name)
        for name in ("send_quote", "respond"):
            url, data = calls[name]
            self.assertLess(farmer.post(url, data, format="json").status_code, 300, name)
        url, data = calls["accept"]
        self.assertEqual(buyer.post(url, data, format="json").status_code, 200)

    def test_r4_buyer_sees_why(self):
        r = self.w.clients["buyer"].post("/api/v1/org/", {"name": "My Hotel", "org_type": "cooperative"},
                                         format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("farmers and cooperatives", str(r.data))

    def test_r7_owner_reads_the_look_in_their_log(self):
        self.w.clients["admin"].get(f"/api/v1/platform/orgs/{self.w.org.slug}/")
        r = self.w.clients["owner"].get(f"/api/v1/org/{self.w.org.slug}/audit/")
        self.assertEqual(r.status_code, 200)
        rows = r.data["results"] if isinstance(r.data, dict) else r.data
        self.assertEqual(rows[0]["action"], LOOK)

    def test_r3_old_membership_cannot_be_switched_back_on(self):
        m = OrgMembership(organization=self.w.org, user=self.w.admin, role="viewer", is_active=False)
        m.save()  # an inactive record is allowed (that is what the clean-up migration leaves)
        r = self.w.clients["owner"].post(f"/api/v1/org/{self.w.org.slug}/members/",
                                         {"identifier": self.w.admin.phone, "role": "viewer"}, format="json")
        self.assertEqual(r.status_code, 400)
        m.refresh_from_db()
        self.assertFalse(m.is_active)

    def test_r6_overview_shows_the_workspace(self):
        r = self.w.clients["admin"].get(f"/api/v1/platform/orgs/{self.w.org.slug}/")
        self.assertEqual(r.data["name"], "Bugisu Growers")
        self.assertEqual(r.data["team"], [{"name": self.w.owner.name, "role": "owner"}])
        names = [o["name"] for o in self.w.clients["admin"].get("/api/v1/platform/orgs/").data]
        self.assertIn("Bugisu Growers", names)
