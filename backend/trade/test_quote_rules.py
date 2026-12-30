"""
The Request-a-quote rules (Q1 to Q11), checked by a machine that plays buyers, a seller,
the admin and a stranger, and fires random sequences of real API calls. After every step
every rule is checked. The rules are stated in TUNDA_GULA_DISCUSSION.md, section 11.

  Q1  no response to anyone contains the other side's phone number or email
  Q2  every marketplace order has exactly one accepted quote behind it
  Q3  only allowed moves; closed requests and quotes never reopen
  Q4  only the right person acts (buyer accepts/cancels, seller quotes/withdraws, admin never trades)
  Q5  at most one accepted quote per request
  Q6  stock before = stock now + sum of accepted quantities, and stock never < 0
  Q7  the order equals its quote (buyer, seller, product, quantity, price) and total = quantity x price
  Q8  an expired quote is never accepted
  Q9  requested quantity >= minimum order; quoted quantity and price > 0
  Q10 the seller is shown what they receive: split_fee(total)[1]
  Q11 only the buyer and the seller can open a request or quote; others get "not found"
"""

import itertools
import re
from datetime import timedelta
from unittest import mock

from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from hypothesis import HealthCheck, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test
from rest_framework.test import APIClient

from accounts.models import User
from listings.models import Listing
from orders.models import Order
from payments.fees import split_fee
from payments.models import PlatformSettings
from trade.models import Quotation, QuotationRequest

_seq = itertools.count(1)
CLOSED_REQUEST = {"accepted", "declined", "cancelled"}
CLOSED_QUOTE = {"accepted", "declined", "withdrawn"}
# Allowed status changes; anything else breaks Q3.
REQUEST_MOVES = {("open", "quoted"), ("open", "declined"), ("open", "cancelled"), ("quoted", "accepted"),
                 ("quoted", "cancelled"), ("open", "accepted")}
QUOTE_MOVES = {("pending", "accepted"), ("pending", "declined"), ("pending", "withdrawn")}


def person(role, **extra):
    n = next(_seq)
    return User.objects.create_user(phone=f"+2567790{n:05d}", email=f"p{n}@rules.ug", name=f"{role.title()} {n}",
                                    role=role, is_verified=True, **extra)


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def contacts(user):
    """Things that must never reach the other side: the email and the phone digits."""
    return [user.email, re.sub(r"\D", "", user.phone)[-9:]]


class QuoteFlow(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.savepoint = transaction.savepoint()
        self.seller = person("seller")
        self.buyers = [person("buyer"), person("buyer")]
        self.admin = person("admin", is_staff=True)
        self.stranger = person("buyer")
        self.clients = {u.pk: client(u) for u in [self.seller, *self.buyers, self.admin, self.stranger]}
        self.listings = [Listing.objects.create(seller=self.seller, name=f"Beans {i}", category="Legumes",
                                                quantity=stock, unit="kg", price=3000, min_order_qty=moq,
                                                district="Mbale")
                         for i, (stock, moq) in enumerate([(100, 1), (40, 10)])]
        self.start_stock = {l.pk: l.quantity for l in self.listings}
        self.seen_requests, self.seen_quotes = {}, {}  # id -> last status seen
        self.responses = []  # (viewer, body) for Q1

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)

    # ── helpers ──
    def call(self, user, method, url, data=None):
        r = getattr(self.clients[user.pk], method)(url, data or {}, format="json")
        body = r.content.decode() if r.content else ""
        self.responses.append((user, body))
        return r

    def requests(self):
        return list(QuotationRequest.objects.filter(listing__in=self.listings).order_by("pk"))

    def quotes(self):
        return list(Quotation.objects.filter(listing__in=self.listings).select_related("request").order_by("pk"))

    def snapshot(self):
        return ({r.pk: r.status for r in self.requests()}, {q.pk: q.status for q in self.quotes()},
                {l.pk: Listing.objects.get(pk=l.pk).quantity for l in self.listings},
                Order.objects.filter(listing__in=self.listings).count())

    def assert_refused_and_unchanged(self, r, before):
        assert r.status_code >= 400, f"should be refused, got {r.status_code}: {r.content[:200]}"
        assert self.snapshot() == before, "a refused action changed something"

    # ── actions ──
    actor = st.sampled_from(["buyer0", "buyer1", "seller", "admin", "stranger"])

    def who(self, name):
        return {"buyer0": self.buyers[0], "buyer1": self.buyers[1], "seller": self.seller,
                "admin": self.admin, "stranger": self.stranger}[name]

    @rule(actor=actor, li=st.integers(0, 1), qty=st.integers(-2, 60))
    def request_quote(self, actor, li, qty):
        u, listing = self.who(actor), self.listings[li]
        before = self.snapshot()
        r = self.call(u, "post", "/api/v1/trade/quotation-requests/", {"listing": listing.pk, "quantity": qty})
        allowed = u.role == "buyer" and qty >= listing.min_order_qty
        if allowed:
            assert r.status_code == 201, r.content
        else:
            self.assert_refused_and_unchanged(r, before)  # Q4, Q9

    @rule(actor=actor, pick=st.integers(0, 2), price=st.integers(-5, 9000), qty=st.integers(-1, 60),
          days=st.integers(-2, 10))
    def send_quote(self, actor, pick, price, qty, days):
        reqs = self.requests()
        if not reqs:
            return
        qr, u = reqs[-1 - pick % len(reqs)], self.who(actor)
        before = self.snapshot()
        valid = (timezone.localdate() + timedelta(days=days)).isoformat()
        r = self.call(u, "post", f"/api/v1/trade/quotation-requests/{qr.pk}/quote/",
                      {"unit_price": price, "quantity": qty, "valid_until": valid})
        allowed = (u == self.seller and qr.status in ("open", "quoted") and price > 0 and qty > 0 and days >= 0)
        if allowed:
            assert r.status_code == 201, r.content
            expected = split_fee(r.data["total"], PlatformSettings.load().commission_rate)[1]
            assert r.data["seller_receives"] == expected  # Q10
        else:
            self.assert_refused_and_unchanged(r, before)  # Q3, Q4, Q9

    @rule(actor=actor, pick=st.integers(0, 2))
    def accept_quote(self, actor, pick):
        qs = self.quotes()
        if not qs:
            return
        q, u = qs[-1 - pick % len(qs)], self.who(actor)
        listing = Listing.objects.get(pk=q.listing_id)
        before = self.snapshot()
        r = self.call(u, "post", f"/api/v1/trade/quotations/{q.pk}/accept/", {"delivery_mode": "Motor truck"})
        request_open = q.request is None or q.request.status in ("open", "quoted")
        allowed = (u == q.buyer and q.status == "pending" and q.valid_until >= timezone.localdate()
                   and listing.quantity >= q.quantity and request_open)
        if allowed:
            assert r.status_code == 200, r.content
        else:
            self.assert_refused_and_unchanged(r, before)  # Q3, Q4, Q6, Q8

    @rule(actor=actor, pick=st.integers(0, 2), what=st.sampled_from(["decline", "withdraw"]))
    def close_quote(self, actor, pick, what):
        qs = self.quotes()
        if not qs:
            return
        q, u = qs[-1 - pick % len(qs)], self.who(actor)
        before = self.snapshot()
        r = self.call(u, "post", f"/api/v1/trade/quotations/{q.pk}/{what}/")
        right_person = (u == q.buyer) if what == "decline" else (u == self.seller)
        if right_person and q.status == "pending":
            assert r.status_code == 200, r.content
        else:
            self.assert_refused_and_unchanged(r, before)  # Q3, Q4

    @rule(actor=actor, pick=st.integers(0, 2), what=st.sampled_from(["decline", "cancel"]))
    def close_request(self, actor, pick, what):
        reqs = self.requests()
        if not reqs:
            return
        qr, u = reqs[-1 - pick % len(reqs)], self.who(actor)
        before = self.snapshot()
        r = self.call(u, "post", f"/api/v1/trade/quotation-requests/{qr.pk}/{what}/")
        if what == "decline":
            ok = u == self.seller and qr.status == "open"
        else:
            ok = u == qr.buyer and qr.status in ("open", "quoted")
        if ok:
            assert r.status_code == 200, r.content
        else:
            self.assert_refused_and_unchanged(r, before)  # Q3, Q4

    @rule(actor=actor, li=st.integers(0, 1), qty=st.integers(1, 50))
    def cart_then_checkout(self, actor, li, qty):
        u, listing = self.who(actor), self.listings[li]
        listing.refresh_from_db()
        self.call(u, "post", "/api/v1/trade/cart/", {"listing": listing.pk, "quantity": qty})
        orders_before = Order.objects.filter(listing__in=self.listings).count()
        r = self.call(u, "post", "/api/v1/trade/cart/checkout/")
        if u in (self.admin, self.seller):
            assert r.status_code >= 400
        assert Order.objects.filter(listing__in=self.listings).count() == orders_before  # Q2: the cart never buys

    @rule(actor=actor, li=st.integers(0, 1))
    def try_to_buy_directly(self, actor, li):
        u = self.who(actor)
        before = self.snapshot()
        for url, data in [("/api/v1/orders/", {"listing": self.listings[li].pk, "quantity": 10}),
                          ("/api/v1/orders/batch-checkout/", {"items": [{"listing": self.listings[li].pk, "quantity": 10}]})]:
            self.assert_refused_and_unchanged(self.call(u, "post", url, data), before)  # Q2

    @rule(pick=st.integers(0, 2))
    def time_passes(self, pick):
        """A quote's date runs out."""
        qs = [q for q in self.quotes() if q.status == "pending"]
        if qs:
            Quotation.objects.filter(pk=qs[-1 - pick % len(qs)].pk).update(valid_until=timezone.localdate() - timedelta(days=1))

    @rule(actor=actor, pick=st.integers(0, 2))
    def look(self, actor, pick):
        """Q11: only the two sides can open a request or quote."""
        u = self.who(actor)
        for kind, items in (("quotation-requests", self.requests()), ("quotations", self.quotes())):
            if not items:
                continue
            obj = items[-1 - pick % len(items)]
            r = self.call(u, "get", f"/api/v1/trade/{kind}/{obj.pk}/")
            party = u in (obj.buyer, obj.seller)
            assert (r.status_code == 200) == party, f"{u.name} opening {kind} {obj.pk}: {r.status_code}"
        for box in ("sent", "received"):
            self.call(u, "get", f"/api/v1/trade/quotation-requests/?box={box}")
            self.call(u, "get", f"/api/v1/trade/quotations/?box={box}")

    # ── the rules, checked after every step ──
    @invariant()
    def q1_no_contacts_reach_the_other_side(self):
        for viewer, body in self.responses:
            others = [p for p in [self.seller, *self.buyers] if p != viewer]
            for other in others:
                for c in contacts(other):
                    assert c not in body, f"{viewer.name} received {other.name}'s contact {c!r}"
        self.responses.clear()

    @invariant()
    def q2_q7_every_order_has_its_quote(self):
        for o in Order.objects.filter(listing__in=self.listings, order_type="order"):
            qs = list(Quotation.objects.filter(order=o, status="accepted"))
            assert len(qs) == 1, f"order {o.pk} has {len(qs)} accepted quotes"
            q = qs[0]
            assert (o.buyer_id, o.seller_id, o.item_name, o.quantity, o.price_per_unit) == \
                   (q.buyer_id, q.seller_id, q.product_name, q.quantity, q.unit_price)
            assert o.total == o.quantity * o.price_per_unit

    @invariant()
    def q3_only_allowed_moves(self):
        for r in self.requests():
            last = self.seen_requests.get(r.pk)
            if last is not None and last != r.status:
                assert (last, r.status) in REQUEST_MOVES, f"request {r.pk}: {last} -> {r.status}"
            self.seen_requests[r.pk] = r.status
        for q in self.quotes():
            last = self.seen_quotes.get(q.pk)
            if last is not None and last != q.status:
                assert (last, q.status) in QUOTE_MOVES, f"quote {q.pk}: {last} -> {q.status}"
            self.seen_quotes[q.pk] = q.status

    @invariant()
    def q5_one_winner(self):
        for r in self.requests():
            assert r.quotations.filter(status="accepted").count() <= 1

    @invariant()
    def q6_stock_adds_up(self):
        for l in self.listings:
            now = Listing.objects.get(pk=l.pk).quantity
            sold = sum(q.quantity for q in Quotation.objects.filter(listing=l, status="accepted"))
            assert now >= 0
            assert self.start_stock[l.pk] == now + sold, f"{l.name}: {self.start_stock[l.pk]} != {now} + {sold}"

    @invariant()
    def q8_q9_amounts_and_dates(self):
        for q in self.quotes():
            assert q.quantity > 0 and q.unit_price > 0
            if q.status == "accepted" and q.order_id:
                assert q.valid_until >= q.order.placed_at.date()
        for r in self.requests():
            assert r.quantity >= r.listing.min_order_qty


class QuoteRulesTest(TestCase):
    def test_quote_rules_hold_for_random_action_sequences(self):
        throttle = mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True)
        sms = mock.patch("notifications.sms.send_sms")
        notify = mock.patch("trade.views.notify")
        with throttle, sms, notify:
            run_state_machine_as_test(QuoteFlow, settings=settings(
                max_examples=80, stateful_step_count=40, deadline=None,
                suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))


class QuoteRuleScenarios(TestCase):
    """Fixed attacks for sequences the random machine reaches too rarely (found by breaking the code on purpose)."""

    def setUp(self):
        patcher = mock.patch("trade.views.notify")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.seller, self.buyer = person("seller"), person("buyer")
        self.s, self.b = client(self.seller), client(self.buyer)
        self.listing = Listing.objects.create(seller=self.seller, name="Maize", category="Cereals", quantity=100,
                                              unit="kg", price=1000, district="Lira")
        r = self.b.post("/api/v1/trade/quotation-requests/", {"listing": self.listing.pk, "quantity": 10}, format="json")
        self.request_id = r.data["id"]

    def quote(self, price, days=7):
        r = self.s.post(f"/api/v1/trade/quotation-requests/{self.request_id}/quote/",
                        {"unit_price": price, "valid_until": (timezone.localdate() + timedelta(days=days)).isoformat()},
                        format="json")
        assert r.status_code == 201, r.content
        return r.data["id"]

    def accept(self, qid):
        return self.b.post(f"/api/v1/trade/quotations/{qid}/accept/", {"delivery_mode": "Motor truck"}, format="json")

    def test_q5_two_quotes_on_one_request_only_one_wins(self):
        first, second = self.quote(1000), self.quote(900)
        self.assertEqual(self.accept(first).status_code, 200)
        self.assertGreaterEqual(self.accept(second).status_code, 400)
        self.assertEqual(Quotation.objects.filter(request_id=self.request_id, status="accepted").count(), 1)
        self.assertEqual(Order.objects.filter(listing=self.listing).count(), 1)
        self.assertEqual(Listing.objects.get(pk=self.listing.pk).quantity, 90)  # Q6

    def test_q8_expired_quote_is_refused(self):
        qid = self.quote(1000)
        Quotation.objects.filter(pk=qid).update(valid_until=timezone.localdate() - timedelta(days=1))
        self.assertGreaterEqual(self.accept(qid).status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_q3_closed_request_cannot_be_quoted_again(self):
        self.assertEqual(self.accept(self.quote(1000)).status_code, 200)
        r = self.s.post(f"/api/v1/trade/quotation-requests/{self.request_id}/quote/",
                        {"unit_price": 500, "valid_until": (timezone.localdate() + timedelta(days=3)).isoformat()},
                        format="json")
        self.assertGreaterEqual(r.status_code, 400)

    def test_q2_cart_never_creates_an_order(self):
        self.b.post("/api/v1/trade/cart/", {"listing": self.listing.pk, "quantity": 5}, format="json")
        r = self.b.post("/api/v1/trade/cart/checkout/", {}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertFalse(Order.objects.exists())
