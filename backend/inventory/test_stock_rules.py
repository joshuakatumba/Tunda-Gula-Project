"""
The stock rules (V1 to V12), checked by a machine that plays two farmers, two buyers, the admin,
a stranger and a cooperative's team (owner, clerk, field officer, viewer), and fires random
sequences of real API calls: harvests, losses, request -> quote -> accept, collections from
farmers, product-form edits, attempts to tamper with the stock book, and looks at it.
After every step every rule is checked.

For a product p, in(p) and out(p) are the sums of its stock lines in each direction, and
stock(p) = in(p) - out(p).

  V1  stock(p) >= 0 at all times, and stock(p) equals what the machine's own model expects
  V2  listing.quantity(p) = stock(p); any other way of saving a new quantity is refused
  V3  every line has quantity > 0, a reason that fits its direction (in: opening, harvest, collection,
      return, adjustment; out: sale, loss, adjustment), and balance_after = the running stock(p)
  V4  every accepted quote on a product writes exactly one sale line, linked to its order, with
      quantity = the quote's quantity; and there is no sale line without an accepted quote
  V5  lines are never edited or deleted: every line seen once is still there, unchanged
  V6  only the owner moves stock by hand: the farmer for their own product; for a cooperative's
      product an owner, manager or clerk. Everyone else (admin, buyers, other farmers, a field
      officer, a viewer) is refused
  V7  a refused action changes nothing; a loss or sale bigger than stock(p) is refused
  V8  concurrent accepts never oversell: sum of sales <= sum of stock in (StockConcurrencyTest)
  V9  a product starts its book with one 'opening' line equal to its starting quantity (none if 0);
      the migration gives every older product one opening line equal to its old quantity
  V10 a collection adds exactly one 'collection' line equal to its weight to the cooperative's
      product when exactly one active kg product has the same name (any case) and grade; otherwise
      it adds nothing. Its kilograms leave the batch's unlisted balance, so they can't be listed twice
  V11 only the owner (or, for a cooperative, its members) can read a product's stock book
  V12 a new quantity typed on the product form becomes one 'adjustment' line of the difference
"""

import importlib
import itertools
import threading
import time
from datetime import timedelta
from unittest import mock

from django.apps import apps as django_apps
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from hypothesis import HealthCheck, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from rest_framework.test import APIClient

from accounts.models import User
from listings.models import Listing
from organizations.models import CollectionCentre, CollectionRecord, OrgMembership, Organization, Outgrower, TraceableBatch
from trade.models import Quotation

from .models import StockMovement

_seq = itertools.count(1)
REASONS_IN = {"opening", "harvest", "collection", "return", "adjustment"}
REASONS_OUT = {"sale", "loss", "adjustment"}


def person(role, **extra):
    n = next(_seq)
    return User.objects.create_user(phone=f"+2567760{n:05d}", email=f"s{n}@stock.ug", name=f"{role.title()} {n}",
                                    role=role, is_verified=True, **extra)


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def soon(days=7):
    return (timezone.localdate() + timedelta(days=days)).isoformat()


def book(listing_id):
    return list(StockMovement.objects.filter(listing_id=listing_id).order_by("id"))


def ledger(listing_id):
    return sum(m.signed for m in book(listing_id))


def line_fields(m):
    return (m.listing_id, m.direction, m.reason, m.quantity, m.balance_after, m.order_id, m.collection_id,
            m.note, m.created_by_id, m.created_at)


class World:
    """Two farmers, buyers, the admin, a stranger and a cooperative with a team and seven products."""

    def __init__(self):
        self.farmer, self.farmer2 = person("seller"), person("seller")
        self.buyers = [person("buyer"), person("buyer")]
        self.admin = person("admin", is_staff=True)
        self.stranger = person("buyer")
        self.owner, self.clerk, self.officer, self.viewer = (person("seller") for _ in range(4))
        r = client(self.owner).post("/api/v1/org/", {"name": f"Lira Growers {next(_seq)}", "org_type": "cooperative",
                                                     "district": "Lira"}, format="json")
        assert r.status_code == 201, r.content
        self.org = Organization.objects.get(slug=r.data["slug"])
        Organization.objects.filter(pk=self.org.pk).update(plan="premium")
        self.org.refresh_from_db()
        for u, role in ((self.clerk, "clerk"), (self.officer, "field_officer"), (self.viewer, "viewer")):
            OrgMembership.objects.create(organization=self.org, user=u, role=role)
        self.centre = CollectionCentre.objects.create(organization=self.org, name="Main store", district="Lira")
        self.outgrower = Outgrower.objects.create(organization=self.org, full_name="Akello Grace", phone="+256772000001")
        self.people = {"farmer": self.farmer, "farmer2": self.farmer2, "buyer0": self.buyers[0],
                       "buyer1": self.buyers[1], "admin": self.admin, "stranger": self.stranger,
                       "owner": self.owner, "clerk": self.clerk, "officer": self.officer, "viewer": self.viewer}
        self.clients = {name: client(u) for name, u in self.people.items()}

        def product(seller, name, qty, unit="kg", grade="A", org=None, category="Cereals"):
            return Listing.objects.create(seller=seller, organization=org, name=name, category=category, grade=grade,
                                          quantity=qty, unit=unit, price=2000, district="Lira")

        self.products = [
            product(self.farmer, "Tomatoes", 30, category="Vegetables"),
            product(self.farmer, "Matooke", 0, unit="bunch", category="Fruits"),
            product(self.owner, "Maize", 100, org=self.org),
            product(self.owner, "Beans", 0, org=self.org, category="Legumes"),
            product(self.owner, "Rice", 20, org=self.org),
            product(self.owner, "rice", 5, org=self.org),  # a second rice: a rice collection is not clear
            product(self.owner, "Coffee", 10, unit="bag", org=self.org),
        ]
        self.starting = {p.pk: p.quantity for p in self.products}

    def stock_url(self, p, tail=""):
        base = f"/api/v1/org/{self.org.slug}/stock/" if p.organization_id else "/api/v1/inventory/stock/"
        return f"{base}{p.pk}/{tail}"

    def form_url(self, p):
        return f"/api/v1/org/{self.org.slug}/products/{p.pk}/" if p.organization_id else f"/api/v1/listings/{p.pk}/"

    def may_move(self, user, p):
        """V6, stated on its own, not by asking the code."""
        if p.organization_id:
            return user in (self.owner, self.clerk)
        return user == p.seller

    def may_read(self, user, p):
        """V11."""
        if p.organization_id:
            return user in (self.owner, self.clerk, self.officer, self.viewer)
        return user == p.seller

    def seller_of(self, p):
        return self.owner if p.organization_id else p.seller


class StockFlow(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.savepoint = transaction.savepoint()
        self.w = World()
        self.expected = dict(self.w.starting)  # the machine's own idea of stock(p)
        self.seen = {}  # line id -> fields, for V5
        self.collection_target = {}  # collection id -> product id or None, for V10
        self.quotes = []  # pending quotes the machine created

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)

    # ── helpers ──
    def snapshot(self):
        ids = [p.pk for p in self.w.products]
        return (sorted(Listing.objects.filter(pk__in=ids).values_list("pk", "quantity")),
                StockMovement.objects.count(), CollectionRecord.objects.count(),
                sorted(Quotation.objects.filter(listing_id__in=ids).values_list("pk", "status")))

    def refused_and_unchanged(self, r, before, what):
        assert r.status_code >= 400, f"{what}: should be refused, got {r.status_code}: {r.content[:200]}"
        assert self.snapshot() == before, f"{what}: a refused action changed something"  # V7

    def product(self, i):
        return self.w.products[i % len(self.w.products)]

    def matches(self, crop, grade):
        """V10's clear mapping, stated on its own."""
        return [p.pk for p in self.w.products if p.organization_id == self.w.org.pk and p.unit == "kg"
                and p.name.lower() == crop.strip().lower() and p.grade == grade
                and Listing.objects.get(pk=p.pk).is_active]

    actor = st.sampled_from(["farmer", "farmer2", "buyer0", "buyer1", "admin", "stranger", "owner", "clerk",
                             "officer", "viewer"])

    # ── hand moves: Add harvest, Record a loss ──
    @rule(actor=actor, pi=st.integers(0, 6), kind=st.sampled_from(["harvest", "loss"]), qty=st.integers(-3, 80))
    def hand_move(self, actor, pi, kind, qty):
        u, p = self.w.people[actor], self.product(pi)
        before = self.snapshot()
        r = self.w.clients[actor].post(self.w.stock_url(p, f"{kind}/"), {"quantity": qty, "note": "by hand"},
                                       format="json")
        fits = qty >= 1 and (kind == "harvest" or qty <= self.expected[p.pk])
        if self.w.may_move(u, p) and fits:
            assert r.status_code == 201, (actor, p.name, kind, qty, r.content)
            self.expected[p.pk] += qty if kind == "harvest" else -qty
            assert r.data["product"]["stock_left"] == self.expected[p.pk]
            line = r.data["movement"]
            assert (line["direction"], line["reason"], line["quantity"]) == \
                   ("in" if kind == "harvest" else "out", kind, qty)
        else:
            self.refused_and_unchanged(r, before, f"{actor} {kind} {qty} on {p.name}")  # V6, V7

    # ── request -> quote, then accept ──
    @rule(buyer=st.sampled_from(["buyer0", "buyer1"]), pi=st.integers(0, 6), qty=st.integers(1, 60))
    def request_and_quote(self, buyer, pi, qty):
        p = self.product(pi)
        if not Listing.objects.get(pk=p.pk).is_active:
            return
        r = self.w.clients[buyer].post("/api/v1/trade/quotation-requests/", {"listing": p.pk, "quantity": qty},
                                       format="json")
        assert r.status_code == 201, r.content
        r = client(self.w.seller_of(p)).post(f"/api/v1/trade/quotation-requests/{r.data['id']}/quote/",
                                             {"unit_price": 1500, "valid_until": soon()}, format="json")
        assert r.status_code == 201, r.content
        self.quotes.append(r.data["id"])

    @rule(actor=actor, pick=st.integers(0, 5))
    def accept(self, actor, pick):
        if not self.quotes:
            return
        q = Quotation.objects.get(pk=self.quotes[-1 - pick % len(self.quotes)])
        u = self.w.people[actor]
        before = self.snapshot()
        r = self.w.clients[actor].post(f"/api/v1/trade/quotations/{q.pk}/accept/", {"delivery_mode": "Motor truck"},
                                       format="json")
        if u == q.buyer and q.status == "pending" and q.quantity <= self.expected[q.listing_id]:
            assert r.status_code == 200, r.content
            self.expected[q.listing_id] -= q.quantity
        else:
            self.refused_and_unchanged(r, before, f"{actor} accepts quote {q.pk}")  # V6, V7

    # ── collections from farmers ──
    @rule(actor=actor, crop=st.sampled_from(["Maize", "maize ", "Rice", "Beans", "Coffee", "Sorghum"]),
          grade=st.sampled_from(["A", "A", "B"]), weight=st.integers(1, 200))
    def collect(self, actor, crop, grade, weight):
        u = self.w.people[actor]
        before = self.snapshot()
        target = self.matches(crop, grade)
        r = self.w.clients[actor].post(f"/api/v1/org/{self.w.org.slug}/collections/", {
            "centre": self.w.centre.pk, "outgrower": self.w.outgrower.pk, "crop_name": crop, "grade": grade,
            "category": "Cereals", "weight_kg": weight, "price_per_kg": 900}, format="json")
        if u in (self.w.owner, self.w.clerk, self.w.officer):  # who records purchases (FIELD_ROLES)
            assert r.status_code == 201, r.content
            hit = target[0] if len(target) == 1 else None
            self.collection_target[r.data["id"]] = (hit, weight)
            if hit:
                self.expected[hit] += weight
                batch = TraceableBatch.objects.get(pk=r.data["batch"])
                assert batch.remaining_kg >= 0
        else:
            self.refused_and_unchanged(r, before, f"{actor} records a collection")

    # ── the product form's quantity box ──
    @rule(actor=actor, pi=st.integers(0, 6), qty=st.integers(0, 150))
    def edit_form(self, actor, pi, qty):
        u, p = self.w.people[actor], self.product(pi)
        if not Listing.objects.get(pk=p.pk).is_active:
            return
        before = self.snapshot()
        lines = StockMovement.objects.filter(listing=p).count()
        r = self.w.clients[actor].patch(self.w.form_url(p), {"quantity": qty}, format="json")
        if self.w.may_move(u, p):
            assert r.status_code == 200, (actor, p.name, r.content)
            diff = qty - self.expected[p.pk]
            self.expected[p.pk] = qty
            assert StockMovement.objects.filter(listing=p).count() == lines + (1 if diff else 0)  # V12
            if diff:
                last = StockMovement.objects.filter(listing=p).order_by("-id").first()
                assert (last.reason, last.quantity, last.direction) == ("adjustment", abs(diff),
                                                                       "in" if diff > 0 else "out")
        else:
            self.refused_and_unchanged(r, before, f"{actor} edits {p.name}'s form")

    # ── attacks on the book ──
    @rule(pick=st.integers(0, 99), how=st.sampled_from(["save", "delete", "qs_update", "qs_delete"]))
    def tamper_with_a_line(self, pick, how):
        lines = list(StockMovement.objects.filter(listing__in=self.w.products).order_by("id"))
        if not lines:
            return
        m = lines[pick % len(lines)]
        try:
            with transaction.atomic():
                if how == "save":
                    m.quantity += 1
                    m.save()
                elif how == "delete":
                    m.delete()
                elif how == "qs_update":
                    StockMovement.objects.filter(pk=m.pk).update(quantity=m.quantity + 1)
                else:
                    StockMovement.objects.filter(pk=m.pk).delete()
        except Exception:
            pass
        else:
            raise AssertionError(f"a stock line was changed with {how}")

    @rule(pi=st.integers(0, 6), bump=st.integers(1, 9))
    def save_quantity_directly(self, pi, bump):
        """V2: code that writes Listing.quantity without the stock book is refused."""
        p = Listing.objects.get(pk=self.product(pi).pk)
        p.quantity += bump
        try:
            with transaction.atomic():
                p.save()
        except Exception:
            pass
        else:
            raise AssertionError("a quantity was saved outside the stock book")

    @rule(actor=actor, pi=st.integers(0, 6))
    def look(self, actor, pi):
        u, p = self.w.people[actor], self.product(pi)
        r = self.w.clients[actor].get(self.w.stock_url(p, "movements/"))
        assert (r.status_code == 200) == self.w.may_read(u, p), f"{actor} reading {p.name}: {r.status_code}"  # V11
        if r.status_code == 200:
            assert {row["listing"] for row in r.data["results"]} <= {p.pk}
            assert len(r.data["results"]) == min(StockMovement.objects.filter(listing=p).count(), 50)

    # ── the rules, checked after every step ──
    @invariant()
    def v1_v2_stock_adds_up(self):
        for p in self.w.products:
            s = ledger(p.pk)
            assert s >= 0, f"{p.name}: stock {s} < 0"
            assert s == self.expected[p.pk], f"{p.name}: book says {s}, expected {self.expected[p.pk]}"
            assert Listing.objects.get(pk=p.pk).quantity == s, f"{p.name}: quantity differs from the book"

    @invariant()
    def v3_lines_are_well_formed(self):
        for p in self.w.products:
            running = 0
            for m in book(p.pk):
                assert m.quantity > 0
                assert m.reason in (REASONS_IN if m.direction == "in" else REASONS_OUT), (m.direction, m.reason)
                running += m.signed
                assert m.balance_after == running, f"{p.name}: line {m.pk} says {m.balance_after}, book {running}"
                owner = (m.organization_id, m.seller_id)
                assert owner == (p.organization_id, p.seller_id)

    @invariant()
    def v4_one_sale_line_per_accepted_quote(self):
        accepted = list(Quotation.objects.filter(listing__in=self.w.products, status="accepted"))
        sales = StockMovement.objects.filter(listing__in=self.w.products, reason="sale")
        assert sales.count() == len(accepted), f"{sales.count()} sale lines for {len(accepted)} accepted quotes"
        for q in accepted:
            mine = list(sales.filter(order_id=q.order_id))
            assert len(mine) == 1 and mine[0].quantity == q.quantity and mine[0].listing_id == q.listing_id

    @invariant()
    def v5_lines_never_change(self):
        now = {m.pk: line_fields(m) for m in StockMovement.objects.filter(listing__in=self.w.products)}
        for pk, fields in self.seen.items():
            assert now.get(pk) == fields, f"line {pk} changed or vanished"
        self.seen = now

    @invariant()
    def v9_every_book_opens_with_the_starting_quantity(self):
        for p in self.w.products:
            openings = [m for m in book(p.pk) if m.reason == "opening"]
            if self.w.starting[p.pk]:
                assert len(openings) == 1 and openings[0].quantity == self.w.starting[p.pk]
                assert book(p.pk)[0].pk == openings[0].pk
            else:
                assert not openings

    @invariant()
    def v10_collections_land_where_clear(self):
        for rec_id, (target, weight) in self.collection_target.items():
            lines = list(StockMovement.objects.filter(collection_id=rec_id))
            if target is None:
                assert not lines, f"collection {rec_id} moved stock with no clear product"
            else:
                assert len(lines) == 1 and (lines[0].listing_id, lines[0].quantity, lines[0].reason,
                                            lines[0].direction) == (target, weight, "collection", "in")


PATCHES = ("rest_framework.throttling.SimpleRateThrottle.allow_request", "notifications.sms.send_sms",
           "trade.views.notify")


def patched():
    ps = [mock.patch(PATCHES[0], return_value=True), mock.patch(PATCHES[1]), mock.patch(PATCHES[2])]
    for p in ps:
        p.start()
    return ps


class StockRulesTest(TestCase):
    def test_stock_rules_hold_for_random_action_sequences(self):
        ps = patched()
        try:
            run_state_machine_as_test(StockFlow, settings=settings(
                max_examples=40, stateful_step_count=30, deadline=None,
                suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))
        finally:
            for p in ps:
                p.stop()


class StockRuleScenarios(TestCase):
    """Fixed checks: a positive control, and attacks the random machine reaches too rarely."""

    def setUp(self):
        for p in patched():
            self.addCleanup(p.stop)
        self.w = World()
        self.tom, self.mat, self.maize, self.beans, self.rice, self.rice2, self.coffee = self.w.products

    def post(self, who, url, data=None):
        return self.w.clients[who].post(url, data or {}, format="json")

    def test_positive_control_the_right_people_can_do_everything(self):
        """The machine's refusals are about who and how much, not about a broken payload."""
        self.assertEqual(self.post("farmer", self.w.stock_url(self.tom, "harvest/"), {"quantity": 5}).status_code, 201)
        self.assertEqual(self.post("farmer", self.w.stock_url(self.tom, "loss/"), {"quantity": 35}).status_code, 201)
        for who in ("owner", "clerk"):
            self.assertEqual(self.post(who, self.w.stock_url(self.maize, "harvest/"), {"quantity": 1}).status_code, 201)
            self.assertEqual(self.post(who, self.w.stock_url(self.maize, "loss/"), {"quantity": 1}).status_code, 201)
        r = self.w.clients["farmer"].get("/api/v1/inventory/stock/")
        self.assertEqual([row["name"] for row in r.data["results"]], ["Matooke", "Tomatoes"])
        self.assertEqual(r.data["results"][1]["stock_left"], 0)
        r = self.w.clients["viewer"].get(f"/api/v1/org/{self.w.org.slug}/stock/movements/?product={self.maize.pk}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([row["reason"] for row in r.data["results"]], ["loss", "harvest", "loss", "harvest", "opening"])

    def test_v6_the_same_moves_are_refused_for_everyone_else(self):
        for who in ("farmer2", "buyer0", "admin", "stranger", "owner", "clerk"):
            self.assertGreaterEqual(self.post(who, self.w.stock_url(self.tom, "harvest/"), {"quantity": 5}).status_code,
                                    400, who)
        for who in ("farmer", "admin", "officer", "viewer", "stranger"):
            self.assertGreaterEqual(self.post(who, self.w.stock_url(self.maize, "harvest/"), {"quantity": 5}).status_code,
                                    400, who)
        self.assertEqual(ledger(self.tom.pk), 30)
        self.assertEqual(ledger(self.maize.pk), 100)

    def test_v4_v7_accept_takes_stock_once_and_refuses_what_is_gone(self):
        def quote(qty):
            r = self.post("buyer0", "/api/v1/trade/quotation-requests/", {"listing": self.maize.pk, "quantity": qty})
            r = self.post("owner", f"/api/v1/trade/quotation-requests/{r.data['id']}/quote/",
                          {"unit_price": 900, "valid_until": soon()})
            return r.data["id"]
        first, second = quote(70), quote(40)
        self.assertEqual(self.post("buyer0", f"/api/v1/trade/quotations/{first}/accept/").status_code, 200)
        r = self.post("buyer0", f"/api/v1/trade/quotations/{second}/accept/")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Listing.objects.get(pk=self.maize.pk).quantity, 30)
        sale = StockMovement.objects.get(listing=self.maize, reason="sale")
        self.assertEqual((sale.quantity, sale.order_id), (70, Quotation.objects.get(pk=first).order_id))
        self.assertGreaterEqual(self.post("buyer0", f"/api/v1/trade/quotations/{first}/accept/").status_code, 400)
        self.assertEqual(StockMovement.objects.filter(listing=self.maize, reason="sale").count(), 1)

    def test_v10_collection_goes_to_the_one_matching_product_and_leaves_the_batch(self):
        def collect(crop, grade="A", kg=50):
            r = self.post("clerk", f"/api/v1/org/{self.w.org.slug}/collections/", {
                "centre": self.w.centre.pk, "outgrower": self.w.outgrower.pk, "crop_name": crop, "grade": grade,
                "weight_kg": kg, "price_per_kg": 900})
            self.assertEqual(r.status_code, 201, r.content)
            return r.data
        rec = collect("  MAIZE ")
        self.assertEqual(ledger(self.maize.pk), 150)
        self.assertEqual(TraceableBatch.objects.get(pk=rec["batch"]).remaining_kg, 0)
        self.assertEqual(TraceableBatch.objects.get(pk=rec["batch"]).total_kg, 50)
        rec = collect("Rice")  # two rice products: not clear
        self.assertEqual((ledger(self.rice.pk), ledger(self.rice2.pk)), (20, 5))
        self.assertEqual(TraceableBatch.objects.get(pk=rec["batch"]).remaining_kg, 50)
        collect("Maize", grade="B")  # no grade B maize product
        collect("Coffee")  # sold in bags, not kg
        self.assertEqual((ledger(self.maize.pk), ledger(self.coffee.pk)), (150, 10))
        Listing.objects.filter(pk=self.beans.pk).update(is_active=False)
        collect("Beans")  # hidden product: not a target
        self.assertEqual(ledger(self.beans.pk), 0)
        other = Organization.objects.create(name="Other Coop", slug=f"other-{next(_seq)}", org_type="cooperative")
        stranger_maize = Listing.objects.create(seller=self.w.farmer2, organization=other, name="Maize", category="Cereals",
                                                quantity=7, unit="kg", price=1, district="Gulu")
        collect("Maize")
        self.assertEqual((ledger(self.maize.pk), ledger(stranger_maize.pk)), (200, 7))

    def test_v12_form_edit_while_a_sale_happens_never_writes_an_old_number(self):
        """The product form loaded 30; a sale took 10; saving the form with a new price must keep 20."""
        r = self.post("buyer0", "/api/v1/trade/quotation-requests/", {"listing": self.tom.pk, "quantity": 10})
        r = self.post("farmer", f"/api/v1/trade/quotation-requests/{r.data['id']}/quote/",
                      {"unit_price": 900, "valid_until": soon()})
        qid = r.data["id"]
        from listings.serializers import ListingCreateSerializer
        from inventory.services import save_product_form
        stale = Listing.objects.get(pk=self.tom.pk)
        self.assertEqual(self.post("buyer0", f"/api/v1/trade/quotations/{qid}/accept/").status_code, 200)
        ser = ListingCreateSerializer(stale, data={"price": 2500}, partial=True)
        ser.is_valid(raise_exception=True)
        save_product_form(ser, self.w.farmer)
        fresh = Listing.objects.get(pk=self.tom.pk)
        self.assertEqual((fresh.quantity, fresh.price, ledger(self.tom.pk)), (20, 2500, 20))

    def test_v6_a_farmer_who_left_the_cooperative_cannot_change_its_stock_through_the_old_form(self):
        product = Listing.objects.create(seller=self.w.clerk, organization=self.w.org, name="Sorghum",
                                         category="Cereals", quantity=40, unit="kg", price=1, district="Lira")
        OrgMembership.objects.filter(organization=self.w.org, user=self.w.clerk).update(is_active=False)
        r = self.w.clients["clerk"].patch(f"/api/v1/listings/{product.pk}/", {"quantity": 400}, format="json")
        self.assertGreaterEqual(r.status_code, 400)
        self.assertEqual(ledger(product.pk), 40)

    def test_v9_new_product_through_the_api_opens_its_book(self):
        r = self.w.clients["farmer"].post("/api/v1/listings/", {"name": "Cassava", "category": "Tubers", "quantity": 12,
                                                               "unit": "kg", "price": 800}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        lines = book(r.data["id"])
        self.assertEqual([(m.reason, m.quantity, m.balance_after) for m in lines], [("opening", 12, 12)])

    def test_listing_with_a_book_is_hidden_not_deleted(self):
        r = self.w.clients["farmer"].delete(f"/api/v1/listings/{self.tom.pk}/")
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Listing.objects.get(pk=self.tom.pk).is_active)
        self.assertEqual(len(book(self.tom.pk)), 1)


class OpeningBalanceMigrationTest(TestCase):
    """V9 for products that existed before the stock book."""

    def test_old_products_get_one_opening_line_equal_to_their_quantity(self):
        seller = person("seller")
        # bulk_create skips signals, so these look like products from before the stock book.
        old = Listing.objects.bulk_create([
            Listing(seller=seller, name=f"Old {i}", category="Cereals", quantity=q, unit="kg", price=1, district="Mbale",
                    slug=f"old-{next(_seq)}") for i, q in enumerate([0, 1, 250])])
        migration = importlib.import_module("inventory.migrations.0002_opening_balances_for_existing_listings")
        for _ in range(2):  # running it twice must not open a book twice
            migration.open_books(django_apps, None)
        for listing in old:
            lines = book(listing.pk)
            if listing.quantity:
                self.assertEqual([(m.reason, m.direction, m.quantity, m.balance_after) for m in lines],
                                 [("opening", "in", listing.quantity, listing.quantity)])
            else:
                self.assertEqual(lines, [])
            self.assertEqual(ledger(listing.pk), Listing.objects.get(pk=listing.pk).quantity)


class StockConcurrencyTest(TransactionTestCase):
    """V8: two buyers accept at the same moment; together they want more than there is."""

    def test_concurrent_accepts_never_oversell(self):
        ps = patched()
        self.addCleanup(lambda: [p.stop() for p in ps])
        seller, buyers = person("seller"), [person("buyer"), person("buyer")]
        listing = Listing.objects.create(seller=seller, name="Groundnuts", category="Legumes", quantity=10, unit="kg",
                                         price=5000, district="Soroti")
        quotes = []
        for b in buyers:
            r = client(b).post("/api/v1/trade/quotation-requests/", {"listing": listing.pk, "quantity": 7}, format="json")
            r = client(seller).post(f"/api/v1/trade/quotation-requests/{r.data['id']}/quote/",
                                    {"unit_price": 4800, "valid_until": soon()}, format="json")
            quotes.append(r.data["id"])

        barrier, results = threading.Barrier(2), {}

        def accept(i):
            try:
                barrier.wait()
                r = client(buyers[i]).post(f"/api/v1/trade/quotations/{quotes[i]}/accept/",
                                           {"delivery_mode": "Pickup"}, format="json")
                results[i] = r.status_code
            finally:
                connection.close()

        # Widen the window between reading stock and writing it, so a missing lock would show.
        with mock.patch("inventory.services._pause", side_effect=lambda: time.sleep(0.4)):
            threads = [threading.Thread(target=accept, args=(i,)) for i in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(sorted(results.values()), [200, 400], results)
        self.assertEqual(Listing.objects.get(pk=listing.pk).quantity, 3)
        self.assertEqual(ledger(listing.pk), 3)
        self.assertEqual(StockMovement.objects.filter(listing=listing, reason="sale").count(), 1)
