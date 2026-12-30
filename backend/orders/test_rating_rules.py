"""
The ratings rules (T1 to T9): after delivery the buyer rates the seller and the seller rates the buyer.
A machine plays a farmer, a cooperative (owner, clerk, accountant and a member who comes and goes), two buyers,
the admin, two staff accounts (which count as the admin), and a stranger, and fires random sequences of real
API calls on three paths: the buyer's rate, the farmer app's rate-buyer and the workspace's rate-buyer.
After every step every rule is checked.

  T1  only a delivered order is rated, on either side; on any other status the call is refused and saves nothing
  T2  only the two sides rate: the seller is rated only by the order's buyer; the buyer only by the order's
      seller, or for a cooperative sale (seller_organization set) only by an active owner, manager or clerk
      of that cooperative. Anyone else is refused and nothing is saved
  T3  at most one rating per side per order; a second try is refused and the first stays as it was
  T4  stars are whole numbers from 1 to 5; anything else (0, 6, 4.5, "abc", true, nothing) is refused
  T5  no saved comment and no response carries a phone number or email of the other people in the deal
  T6  the admin (role admin, staff or superuser) never rates, on any path, even on an order it is named on
  T7  outside an order, people see only the average and the count: a single rating never reaches anyone
      who is not a side of that order (its buyer, its seller, a member of the selling cooperative, the admin)
  T8  a rating names the true parties: Rating(buyer, seller) = the order's; BuyerRating(buyer, buyer org,
      seller org) = the order's, and rated_by is the person who rated
  T9  the average and count shown equal the stars actually given: count = n, avg = round(sum / n, 1),
      and no average (None) when n = 0. A cooperative and a buying organization are judged on their own orders
"""

import itertools
import os
import re
from datetime import timedelta
import unittest
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from accounts.models import User
from listings.models import Listing
from orders.models import BuyerRating, Order, Rating
from orders.ratings import parse_stars
from organizations.models import AuditEvent, OrgMembership, Organization
from trade.models import Quotation, QuotationRequest
from trade.privacy import has_contact

_seq = itertools.count(1)
SELLER_ROLES = {"owner", "manager", "clerk"}
STATUSES = ["placed", "accepted", "out_for_delivery", "delivered", "reserved", "cancelled"]
MISSING = object()
# Every kind of stars value a person or a script might send.
STARS = st.one_of(st.integers(-1, 7), st.sampled_from(["1", "5", " 4 ", "0", "6", "abc", "4.5", "", None, True, False,
                                                       4.5, 3.0, MISSING]))
# Half the time a valid number, so the other rules get their turn to refuse.
SOME_STARS = st.one_of(st.integers(1, 5), STARS)


def person(role, **extra):
    n = next(_seq)
    return User.objects.create_user(phone=f"+2567760{n:05d}", email=f"t{n}@ratings.ug", name=f"{role.title()} {n}",
                                    role=role, is_verified=True, **extra)


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def contacts(user):
    return [user.email, re.sub(r"\D", "", user.phone)[-9:]]


def stars_ok(value):
    """The rule T4, written apart from the code it checks."""
    if value is MISSING or isinstance(value, bool):
        return False
    if isinstance(value, str):
        return bool(re.fullmatch(r"[0-9]+", value.strip())) and 1 <= int(value.strip()) <= 5
    return type(value) is int and 1 <= value <= 5


def expected(stars):
    return {"avg": round(sum(stars) / len(stars), 1) if stars else None, "count": len(stars)}


def payload(stars, comment):
    data = {"comment": comment}
    if stars is not MISSING:
        data["stars"] = stars
    return data


class RatingFlow(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.savepoint = transaction.savepoint()
        self.farmer, self.owner, self.clerk = person("seller"), person("seller"), person("seller")
        self.accountant, self.comer = person("seller"), person("seller")  # the comer joins, leaves, changes role
        self.buyers = [person("buyer"), person("buyer")]
        self.admin = person("admin", is_staff=True)
        self.staff_buyer = person("buyer", is_staff=True)  # counts as the admin, whatever its role (T6)
        self.staff_seller = person("seller", is_staff=True)
        self.stranger = person("seller")
        self.people = {"farmer": self.farmer, "owner": self.owner, "clerk": self.clerk, "accountant": self.accountant,
                       "comer": self.comer, "buyer0": self.buyers[0], "buyer1": self.buyers[1], "admin": self.admin,
                       "staff_buyer": self.staff_buyer, "staff_seller": self.staff_seller, "stranger": self.stranger}
        self.clients = {u.pk: client(u) for u in self.people.values()}
        r = self.clients[self.owner.pk].post("/api/v1/org/", {"name": "Bugisu Growers", "org_type": "cooperative",
                                                              "district": "Mbale"}, format="json")
        assert r.status_code == 201, r.content
        self.coop = Organization.objects.get(slug=r.data["slug"])
        for u, role in [(self.clerk, "clerk"), (self.accountant, "accountant"), (self.comer, "clerk")]:
            OrgMembership.objects.create(organization=self.coop, user=u, role=role, is_active=True)
        self.ever_members = {self.owner.pk, self.clerk.pk, self.accountant.pk, self.comer.pk}
        self.solo_listing = Listing.objects.create(seller=self.farmer, name="Beans", category="Legumes", quantity=500,
                                                   unit="kg", price=3000, district="Mbale")
        self.coop_listing = Listing.objects.create(seller=self.comer, organization=self.coop, name="Coffee",
                                                   category="Cereals", quantity=900, unit="kg", price=8000,
                                                   district="Mbale")
        # Open requests and quotes, so both sides' averages show where people decide (T7, T9).
        for b in self.buyers:
            for listing in (self.solo_listing, self.coop_listing):
                qr = QuotationRequest.objects.create(listing=listing, product_name=listing.name, quantity=10,
                                                     unit="kg", buyer=b, seller=listing.seller,
                                                     seller_org=listing.organization)
                Quotation.objects.create(request=qr, listing=listing, product_name=listing.name,
                                         seller=listing.seller, seller_org=listing.organization, buyer=b, quantity=10,
                                         unit="kg", unit_price=listing.price,
                                         valid_until=timezone.localdate() + timedelta(days=7))
        self.orders = []
        for b in self.buyers:
            for kind in ("solo", "coop"):
                self.add_order(kind, b, "delivered")
        self.add_order("solo", self.buyers[0], "out_for_delivery")
        self.add_order("coop", self.buyers[1], "accepted")
        self.add_order("solo", self.staff_buyer, "delivered")  # bought by a staff account
        Order.objects.create(buyer=self.buyers[0], seller=self.staff_seller, item_name="Maize", quantity=3, unit="kg",
                             price_per_unit=1000, status="delivered")
        self.orders.append(Order.objects.latest("pk"))
        # The model: stars given, kept apart from the code (T9), and every comment marker saved (T7).
        self.stars_for_buyer = {b.pk: [] for b in [*self.buyers, self.staff_buyer]}
        self.stars_for_seller = {"farmer": [], "coop": []}
        self.markers = []  # (marker, order)
        self.responses = []  # (viewer, body)
        self.n = 0

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)

    # ── helpers ──
    def add_order(self, kind, buyer, status):
        coop = kind == "coop"
        listing = self.coop_listing if coop else self.solo_listing
        o = Order.objects.create(buyer=buyer, seller=listing.seller, listing=listing, item_name=listing.name,
                                 quantity=5, unit="kg", price_per_unit=listing.price, status=status,
                                 seller_organization=self.coop if coop else None)
        self.orders.append(o)

    def call(self, user, method, url, data=None):
        r = getattr(self.clients[user.pk], method)(url, data if data is not None else {}, format="json")
        self.responses.append((user, r.content.decode() if r.content else ""))
        return r

    def snapshot(self):
        return (sorted(Rating.objects.values_list("order_id", "stars", "comment")),
                sorted(BuyerRating.objects.values_list("order_id", "stars", "comment")),
                sorted(Order.objects.filter(pk__in=[o.pk for o in self.orders]).values_list("pk", "status")),
                AuditEvent.objects.filter(action="order.buyer_rated").count())

    def refused_and_unchanged(self, r, before):
        assert r.status_code >= 400, f"should be refused, got {r.status_code}: {r.content[:300]}"
        assert self.snapshot() == before, "a refused rating changed something"

    def member_role(self, user):
        m = OrgMembership.objects.filter(organization=self.coop, user=user, is_active=True).first()
        return m.role if m else None

    def speaks_for_seller(self, user, order):
        """T2 and T6 for the selling side, written apart from the code."""
        if user.is_staff or user.is_superuser or user.role == "admin":
            return False
        if order.seller_organization_id:
            return self.member_role(user) in SELLER_ROLES
        return user.pk == order.seller_id

    def comment_for(self, order, style):
        self.n += 1
        marker = f"mk{self.n}x"
        other = [order.buyer, order.seller][self.n % 2]
        text = {"plain": f"{marker} good deal",
                "phone": f"{marker} call me on 0{re.sub(r'[^0-9]', '', other.phone)[-9:]}",
                "spaced": f"{marker} ring {' '.join(re.sub(r'[^0-9]', '', other.phone)[-9:])} tonight",
                "email": f"{marker} write to {other.email}",
                "empty": ""}[style]
        return marker, text

    def pick(self, i):
        return self.orders[i % len(self.orders)]

    # ── actions ──
    actor = st.sampled_from(["farmer", "owner", "clerk", "accountant", "comer", "buyer0", "buyer1", "admin",
                             "staff_buyer", "staff_seller", "stranger"])
    style = st.sampled_from(["plain", "phone", "spaced", "email", "empty"])
    # "party" is the person named on the order, so the right person turns up often enough.
    rater = st.sampled_from(["party", "party", "farmer", "owner", "clerk", "accountant", "comer", "buyer0", "buyer1",
                             "admin", "staff_buyer", "staff_seller", "stranger"])

    @rule(kind=st.sampled_from(["solo", "coop"]), b=st.integers(0, 1), status=st.sampled_from(STATUSES))
    def new_order(self, kind, b, status):
        if len(self.orders) < 14:
            self.add_order(kind, self.buyers[b], status)

    @rule(i=st.integers(0, 13), status=st.sampled_from(STATUSES))
    def order_moves(self, i, status):
        Order.objects.filter(pk=self.pick(i).pk).update(status=status)

    @rule(role=st.sampled_from(["clerk", "manager", "accountant", "field_officer"]), active=st.booleans())
    def comer_changes(self, role, active):
        OrgMembership.objects.filter(organization=self.coop, user=self.comer).update(role=role, is_active=active)

    @rule(actor=rater, i=st.integers(0, 13), stars=SOME_STARS, style=style)
    def buyer_rates_seller(self, actor, i, stars, style):
        order = self.pick(i)
        u = order.buyer if actor == "party" else self.people[actor]
        order.refresh_from_db()
        before = self.snapshot()
        marker, text = self.comment_for(order, style)
        admin = u.is_staff or u.is_superuser or u.role == "admin"
        allowed = (not admin and u.pk == order.buyer_id and order.status == "delivered"
                   and not Rating.objects.filter(order=order).exists() and stars_ok(stars))
        r = self.call(u, "post", f"/api/v1/orders/{order.pk}/rate/", payload(stars, text))
        if allowed:
            assert r.status_code == 201, r.content  # positive control: the right person gets through
            if order.seller_organization_id:
                self.stars_for_seller["coop"].append(int(stars))
            elif order.seller_id == self.farmer.pk:
                self.stars_for_seller["farmer"].append(int(stars))
            if text:
                self.markers.append((marker, order))
        else:
            self.refused_and_unchanged(r, before)  # T1, T2, T3, T4, T6

    def _rate_buyer(self, u, order, url, reachable, stars, style):
        order.refresh_from_db()
        before = self.snapshot()
        marker, text = self.comment_for(order, style)
        allowed = (reachable and self.speaks_for_seller(u, order) and order.status == "delivered"
                   and not BuyerRating.objects.filter(order=order).exists() and stars_ok(stars))
        r = self.call(u, "post", url, payload(stars, text))
        if allowed:
            assert r.status_code == 201, r.content  # positive control
            self.stars_for_buyer[order.buyer_id].append(int(stars))
            if text:
                self.markers.append((marker, order))
            br = BuyerRating.objects.get(order=order)
            assert br.rated_by_id == u.pk  # T8
        else:
            self.refused_and_unchanged(r, before)  # T1, T2, T3, T4, T6
        return r

    @rule(actor=rater, i=st.integers(0, 13), stars=SOME_STARS, style=style)
    def farmer_app_rates_buyer(self, actor, i, stars, style):
        order = self.pick(i)
        u = order.seller if actor == "party" else self.people[actor]
        admin = u.is_staff or u.is_superuser or u.role == "admin"
        # The farmer app lists a seller's own orders; the admin sees all of them.
        reachable = admin or (u.role == "seller" and order.seller_id == u.pk) or order.buyer_id == u.pk
        self._rate_buyer(u, order, f"/api/v1/orders/{order.pk}/rate-buyer/", reachable, stars, style)

    @rule(actor=rater, i=st.integers(0, 13), stars=SOME_STARS, style=style)
    def workspace_rates_buyer(self, actor, i, stars, style):
        order = self.pick(i)
        u = order.seller if actor == "party" else self.people[actor]
        before_audit = AuditEvent.objects.filter(organization=self.coop, action="order.buyer_rated").count()
        reachable = self.member_role(u) in SELLER_ROLES and order.seller_organization_id == self.coop.pk
        r = self._rate_buyer(u, order, f"/api/v1/org/{self.coop.slug}/sales-orders/{order.pk}/rate-buyer/",
                             reachable, stars, style)
        after_audit = AuditEvent.objects.filter(organization=self.coop, action="order.buyer_rated").count()
        assert after_audit == before_audit + (1 if r.status_code == 201 else 0)

    @rule(actor=actor)
    def look(self, actor):
        u = self.people[actor]
        for url in ["/api/v1/orders/", "/api/v1/orders/ratings/", f"/api/v1/orders/ratings/?seller={self.farmer.pk}",
                    f"/api/v1/orders/ratings/?seller={self.comer.pk}",
                    f"/api/v1/orders/ratings/summary/?seller={self.farmer.pk}",
                    "/api/v1/trade/quotation-requests/?box=received", "/api/v1/trade/quotation-requests/",
                    "/api/v1/trade/quotations/", "/api/v1/trade/quotations/?box=sent",
                    f"/api/v1/trade/products/{self.solo_listing.slug}/",
                    f"/api/v1/org/{self.coop.slug}/quotation-requests/",
                    f"/api/v1/org/{self.coop.slug}/sales-orders/"]:
            self.call(u, "get", url)

    # ── the rules, checked after every step ──
    @invariant()
    def t3_one_per_side(self):
        for o in self.orders:
            assert Rating.objects.filter(order=o).count() <= 1
            assert BuyerRating.objects.filter(order=o).count() <= 1

    @invariant()
    def t1_t4_t8_what_is_saved(self):
        for r in Rating.objects.filter(order__in=self.orders).select_related("order"):
            assert 1 <= r.stars <= 5
            assert (r.buyer_id, r.seller_id) == (r.order.buyer_id, r.order.seller_id)
        for r in BuyerRating.objects.filter(order__in=self.orders).select_related("order", "rated_by"):
            assert 1 <= r.stars <= 5
            assert (r.buyer_id, r.buyer_organization_id, r.seller_organization_id) == \
                   (r.order.buyer_id, r.order.organization_id, r.order.seller_organization_id)
            assert r.rated_by_id is not None and not r.rated_by.is_staff and r.rated_by.role == "seller"

    @invariant()
    def t5_no_contacts(self):
        everyone = list(self.people.values())
        for comment in [*Rating.objects.values_list("comment", flat=True),
                        *BuyerRating.objects.values_list("comment", flat=True)]:
            assert not has_contact(comment), comment
            for p in everyone:
                for c in contacts(p):
                    assert c not in comment, f"{c!r} saved in a comment"
        for viewer, body in self.responses:
            for other in everyone:
                if other.pk != viewer.pk:
                    for c in contacts(other):
                        assert c not in body, f"{viewer.name} received {other.name}'s contact {c!r}"

    @invariant()
    def t7_single_ratings_stay_inside_the_order(self):
        for viewer, body in self.responses:
            admin = viewer.is_staff or viewer.is_superuser or viewer.role == "admin"
            for marker, order in self.markers:
                sides = {order.buyer_id, order.seller_id}
                if order.seller_organization_id:
                    sides |= self.ever_members
                if not admin and viewer.pk not in sides:
                    assert marker not in body, f"{viewer.name} saw a rating on order {order.pk} they are not part of"
        self.responses.clear()

    @invariant()
    def t9_averages_match_the_stars_given(self):
        rows = self.clients[self.farmer.pk].get("/api/v1/trade/quotation-requests/?box=received").data["results"]
        for row in rows:
            buyer = next(b for b in self.buyers if b.name == row["buyer_name"])
            assert row["buyer_rating"] == expected(self.stars_for_buyer[buyer.pk]), row
        rows = self.clients[self.owner.pk].get(f"/api/v1/org/{self.coop.slug}/quotation-requests/").data["results"]
        for row in rows:
            buyer = next(b for b in self.buyers if b.name == row["buyer_name"])
            assert row["buyer_rating"] == expected(self.stars_for_buyer[buyer.pk]), row
        for b in self.buyers:
            for q in self.clients[b.pk].get("/api/v1/trade/quotations/").data["results"]:
                side = "coop" if q["seller_name"] == self.coop.name else "farmer"
                assert q["seller_rating"] == expected(self.stars_for_seller[side]), q
        page = self.clients[self.buyers[0].pk].get(f"/api/v1/trade/products/{self.solo_listing.slug}/").data
        assert page["seller"]["rating"] == expected(self.stars_for_seller["farmer"])


def quiet():
    return [mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True),
            mock.patch("notifications.sms.send_sms"), mock.patch("trade.views.notify")]


class RatingRulesTest(TestCase):
    def test_rating_rules_hold_for_random_action_sequences(self):
        a, b, c = quiet()
        with a, b, c:
            run_state_machine_as_test(RatingFlow, settings=settings(
                max_examples=int(os.environ.get("RATING_EXAMPLES", 20)), stateful_step_count=15, deadline=None,
                suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))


class StarsProperty(unittest.TestCase):
    """T4 on its own, over every kind of value (a pure function, so no database)."""

    @given(st.one_of(st.integers(), st.text(max_size=6), st.floats(allow_nan=True), st.booleans(), st.none(),
                     st.lists(st.integers(), max_size=2)))
    @settings(max_examples=50, deadline=None)
    def test_t4_only_whole_numbers_one_to_five(self, value):
        try:
            got = parse_stars(value)
        except ValidationError:  # anything else (a crash) fails the test
            got = None
        if stars_ok(value):
            self.assertEqual(got, int(value.strip()) if isinstance(value, str) else value)
        else:
            self.assertIsNone(got)


class RatingScenarios(TestCase):
    """Fixed attacks for what the random machine reaches too rarely (found by breaking the code on purpose)."""

    def setUp(self):
        for p in quiet():
            p.start()
            self.addCleanup(p.stop)
        self.farmer, self.buyer, self.owner = person("seller"), person("buyer"), person("seller")
        r = client(self.owner).post("/api/v1/org/", {"name": "Busoga Growers", "org_type": "cooperative",
                                                     "district": "Jinja"}, format="json")
        self.coop = Organization.objects.get(slug=r.data["slug"])
        self.order = Order.objects.create(buyer=self.buyer, seller=self.farmer, item_name="Beans", quantity=5,
                                          unit="kg", price_per_unit=3000, status="delivered")

    def rate_buyer(self, user, order=None, **data):
        return client(user).post(f"/api/v1/orders/{(order or self.order).pk}/rate-buyer/",
                                 {"stars": 4, "comment": "", **data}, format="json")

    def test_positive_control_and_t2_same_payload(self):
        """The same payload is refused for the buyer and accepted for the seller: the refusal is the rule."""
        self.assertEqual(self.rate_buyer(self.buyer).status_code, 403)
        self.assertEqual(self.rate_buyer(self.farmer).status_code, 201)

    def test_t1_only_delivered_orders_are_rated_on_any_path(self):
        coop_order = Order.objects.create(buyer=self.buyer, seller=self.owner, item_name="Coffee", quantity=5,
                                          unit="kg", price_per_unit=8000, status="placed",
                                          seller_organization=self.coop)
        workspace = f"/api/v1/org/{self.coop.slug}/sales-orders/{coop_order.pk}/rate-buyer/"
        for status in ("placed", "accepted", "out_for_delivery", "reserved", "cancelled"):
            Order.objects.filter(pk__in=[self.order.pk, coop_order.pk]).update(status=status)
            self.assertEqual(self.rate_buyer(self.farmer).status_code, 400, status)
            self.assertEqual(client(self.buyer).post(f"/api/v1/orders/{self.order.pk}/rate/", {"stars": 4},
                                                     format="json").status_code, 400, status)
            self.assertEqual(client(self.owner).post(workspace, {"stars": 4}, format="json").status_code, 400, status)
        self.assertFalse(Rating.objects.exists() or BuyerRating.objects.exists())
        # Positive control: once delivered, the same calls go through.
        Order.objects.filter(pk__in=[self.order.pk, coop_order.pk]).update(status="delivered")
        self.assertEqual(self.rate_buyer(self.farmer).status_code, 201)
        self.assertEqual(client(self.buyer).post(f"/api/v1/orders/{self.order.pk}/rate/", {"stars": 4},
                                                 format="json").status_code, 201)
        self.assertEqual(client(self.owner).post(workspace, {"stars": 4}, format="json").status_code, 201)

    def test_t3_second_rating_refused_first_unchanged(self):
        self.assertEqual(self.rate_buyer(self.farmer, stars=5).status_code, 201)
        self.assertEqual(self.rate_buyer(self.farmer, stars=1).status_code, 400)
        self.assertEqual(BuyerRating.objects.get(order=self.order).stars, 5)

    def test_t3_database_keeps_one_per_order(self):
        BuyerRating.objects.create(order=self.order, buyer=self.buyer, stars=3)
        with self.assertRaises(IntegrityError), transaction.atomic():
            BuyerRating.objects.create(order=self.order, buyer=self.buyer, stars=4)

    def test_t4_database_refuses_stars_outside_one_to_five(self):
        for bad in (0, 6):
            with self.assertRaises(IntegrityError), transaction.atomic():
                BuyerRating.objects.create(order=self.order, buyer=self.buyer, stars=bad)

    def test_t4_missing_stars_is_refused_not_guessed(self):
        r = client(self.buyer).post(f"/api/v1/orders/{self.order.pk}/rate/", {"comment": "ok"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Rating.objects.exists())

    def test_t5_comment_is_masked_on_both_sides(self):
        self.rate_buyer(self.farmer, comment=f"pay me on {self.farmer.phone} or {self.farmer.email}")
        client(self.buyer).post(f"/api/v1/orders/{self.order.pk}/rate/",
                                {"stars": 5, "comment": f"call 0{self.buyer.phone[-9:]}"}, format="json")
        for comment in (BuyerRating.objects.get().comment, Rating.objects.get().comment):
            self.assertFalse(has_contact(comment))
            self.assertIn("contact hidden", comment)

    def test_t6_admin_cannot_rate_although_it_sees_every_order(self):
        admin = person("admin", is_staff=True)
        self.assertEqual(self.rate_buyer(admin).status_code, 403)
        self.assertFalse(BuyerRating.objects.exists())

    def test_t6_staff_account_named_as_buyer_cannot_rate_the_seller(self):
        staff = person("buyer", is_staff=True)
        order = Order.objects.create(buyer=staff, seller=self.farmer, item_name="Beans", quantity=5, unit="kg",
                                     price_per_unit=3000, status="delivered")
        r = client(staff).post(f"/api/v1/orders/{order.pk}/rate/", {"stars": 4}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Rating.objects.exists())

    def test_t2_cooperative_listing_farmer_who_left_cannot_rate(self):
        member = person("seller")
        m = OrgMembership.objects.create(organization=self.coop, user=member, role="clerk", is_active=True)
        order = Order.objects.create(buyer=self.buyer, seller=member, item_name="Coffee", quantity=5, unit="kg",
                                     price_per_unit=8000, status="delivered", seller_organization=self.coop)
        m.is_active = False
        m.save()
        self.assertEqual(self.rate_buyer(member, order).status_code, 403)
        self.assertFalse(BuyerRating.objects.exists())
        m.is_active, m.role = True, "accountant"
        m.save()
        self.assertEqual(self.rate_buyer(member, order).status_code, 403)
        r = client(self.owner).post(f"/api/v1/org/{self.coop.slug}/sales-orders/{order.pk}/rate-buyer/",
                                    {"stars": 2}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(BuyerRating.objects.get().rated_by, self.owner)

    def test_t7_single_ratings_are_not_listed_for_others(self):
        Rating.objects.create(order=self.order, buyer=self.buyer, seller=self.farmer, stars=2, comment="secret words")
        other = person("seller")
        body = client(other).get(f"/api/v1/orders/ratings/?seller={self.farmer.pk}").content.decode()
        self.assertNotIn("secret words", body)
        anon = APIClient().get(f"/api/v1/orders/ratings/?seller={self.farmer.pk}").content.decode()
        self.assertNotIn("secret words", anon)
        summary = APIClient().get(f"/api/v1/orders/ratings/summary/?seller={self.farmer.pk}").data
        self.assertEqual((summary["avg_rating"], summary["total_reviews"]), (2, 1))

    def test_t9_buying_organization_is_judged_on_its_own_orders(self):
        hotel = Organization.objects.create(name="Lake Hotel", slug=f"lake-hotel-{next(_seq)}", org_type="cooperative",
                                            district="Jinja")
        listing = Listing.objects.create(seller=self.farmer, name="Beans", category="Legumes", quantity=50,
                                         unit="kg", price=3000, district="Jinja")
        for_hotel = Order.objects.create(buyer=self.buyer, seller=self.farmer, item_name="Beans", quantity=5,
                                         unit="kg", price_per_unit=3000, status="delivered", organization=hotel)
        self.assertEqual(self.rate_buyer(self.farmer, stars=5).status_code, 201)
        self.assertEqual(self.rate_buyer(self.farmer, for_hotel, stars=2).status_code, 201)
        self.assertEqual(BuyerRating.objects.get(order=for_hotel).buyer_organization, hotel)
        QuotationRequest.objects.create(listing=listing, product_name="Beans", quantity=5, unit="kg",
                                        buyer=self.buyer, buyer_org=hotel, seller=self.farmer)
        QuotationRequest.objects.create(listing=listing, product_name="Beans", quantity=5, unit="kg",
                                        buyer=self.buyer, seller=self.farmer)
        rows = client(self.farmer).get("/api/v1/trade/quotation-requests/?box=received").data["results"]
        got = sorted((row["buyer_name"], row["buyer_rating"]["avg"], row["buyer_rating"]["count"]) for row in rows)
        self.assertEqual(got, sorted([("Lake Hotel", 2, 1), (self.buyer.name, 5, 1)]))

    def test_t9_average_is_rounded_to_one_decimal(self):
        for stars in (5, 4, 4):
            o = Order.objects.create(buyer=self.buyer, seller=self.farmer, item_name="Beans", quantity=5, unit="kg",
                                     price_per_unit=3000, status="delivered")
            self.assertEqual(self.rate_buyer(self.farmer, o, stars=stars).status_code, 201)
        from orders.ratings import buyer_summary
        self.assertEqual(buyer_summary(self.buyer.pk), {"avg": 4.3, "count": 3})
        self.assertEqual(buyer_summary(person("buyer").pk), {"avg": None, "count": 0})
