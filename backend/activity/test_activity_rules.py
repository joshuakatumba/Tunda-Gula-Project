"""
The activity rules (A1 to A14), checked by a machine that plays the admin, buyers, a farmer and
anonymous visitors, fires random sequences of real API calls (sometimes with recording broken
on purpose) and checks every rule after every step.

  A1  every successful product search that has text or a filter, on its first page, by anyone but
      the admin, writes exactly one search event; any other request writes no search event
  A2  a search event is flagged "no results" if and only if its result count is 0, and the result
      count is the count the searcher was shown
  A3  every product view, cart add, quote request and accepted quote (purchase) by anyone but the
      admin writes exactly one event of that kind, naming the listing, its category and its district;
      a refused action writes none
  A4  a page/feature batch saves exactly its valid items among the first 30, and nothing else
  A5  no stored text (search text, page or feature name, filter value) matches a contact pattern
  A6  no address is stored: an event has no address field and no stored text holds the caller's address
  A7  when an account is deleted, none of its events remain; everyone else's events are untouched
  A8  the admin's own actions are never recorded
  A9  a signed-in person's events name them and carry no visitor id; a visitor's events name no one
      and carry the visitor id they sent if it is well formed, else none
  A10 hour and weekday are those of the event's time in Africa/Kampala
  A11 a failure while recording never changes the main response: the same status, the same search
      results, the same saved quote requests, cart items and orders; only the event is missing
  A12 only the admin can read the summaries; anyone else is refused
  A13 the summary for [start, end] equals a plain count over the events whose Kampala date is in the
      range: totals per kind, top searches, searches that found nothing, page and feature use,
      activity by hour and by weekday
  A14 a start after the end, a bad date or a range longer than 366 days is refused with 400
"""

import itertools
import os
from collections import Counter
from datetime import datetime, time, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.db import connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone
from hypothesis import HealthCheck, Phase, given, settings, strategies as st
from hypothesis.extra.django import TestCase as HypothesisTestCase
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test
from rest_framework.test import APIClient

from accounts.models import User
from accounts.permissions import is_platform_admin
from activity.models import Event
from activity.record import MAX_BATCH, NAME, VISITOR_ID
from listings.models import Listing
from orders.models import Order
from trade.models import CartItem, Quotation, QuotationRequest
from trade.privacy import has_contact

_seq = itertools.count(1)
KAMPALA = ZoneInfo("Africa/Kampala")
SEARCH_URLS = ["/api/v1/trade/products/", "/api/v1/listings/"]
ADMINS = ("admin", "staff")

words = st.sampled_from(["maize", "Beans", " beans ", "matooke", "coffee", "nothing-like-this", "", "   "])
contacts = st.sampled_from(["0772 123 456", "+256 772 123456", "call 0701234567", "me@gmail.com",
                            "wa.me/256772123456", "joe at yahoo dot com", "256-77-212-3456", "07 7 2 1 2 3 4 5 6"])
query = st.one_of(words, contacts, st.builds(lambda a, b: f"{a} {b}", words, contacts),
                  st.text(alphabet=" 0123456789+@.-abcmaize", max_size=40))
visitor = st.sampled_from([None, "visitor-1234abcd", "VISITOR-2222", "bad id!", "short", "x" * 70])
names = st.one_of(st.sampled_from(["/market", "/market/p/:slug", "app/browse", "vici.open", "lang.lg",
                                   "0772123456", "bad name!", "", "a" * 90, "/trace/:code"]),
                  st.text(alphabet="abc/.:_-0123456789 @", max_size=20))
item = st.one_of(st.fixed_dictionaries({"kind": st.sampled_from(["page", "feature", "search", "purchase", ""]),
                                        "name": names}),
                 st.sampled_from(["page", None, 3, {"kind": "page"}, {"name": "/market"}]))


def person(role, **extra):
    n = next(_seq)
    return User.objects.create_user(phone=f"+2567781{n:05d}", email=f"a{n}@activity.ug", name=f"{role.title()} {n}",
                                    role=role, is_verified=True, district=f"District{n % 3}", **extra)


def client(user=None, visitor_id=None):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    if visitor_id is not None:
        c.credentials(HTTP_X_VISITOR_ID=visitor_id)
    return c


def soon(days=7):
    return (timezone.localdate() + timedelta(days=days)).isoformat()


def poisoned_write(events):
    """A realistic recording failure: the database refuses the statement, which spoils the transaction."""
    with connection.cursor() as cur:
        cur.execute("SELECT * FROM activity_table_that_does_not_exist")


def broken_recording():
    return mock.patch("activity.record._write", side_effect=poisoned_write)


def owner(ev):
    return ("u", ev.user_id) if ev.user_id else ("v", ev.visitor_id)


def texts(ev):
    return [ev.query, ev.name, ev.category, ev.district, ev.visitor_id, *map(str, (ev.filters or {}).values())]


def summary_oracle(start, end):
    """A13 written the slow, obvious way, in Python, from the rows."""
    rows = [e for e in Event.objects.all() if start <= e.created_at.astimezone(KAMPALA).date() <= end]
    searches = [e for e in rows if e.kind == "search"]
    top = Counter(e.query for e in searches if e.query)
    empty = Counter((e.query, e.category) for e in searches if e.no_results)
    pages = Counter((e.kind, e.name) for e in rows if e.kind in ("page", "feature"))
    avg = {q: sum(e.result_count for e in searches if e.query == q) / n for q, n in top.items()}
    return {
        "totals": {k: sum(1 for e in rows if e.kind == k) for k in Event.Kind.values},
        "top_searches": [{"query": q, "count": n, "avg_results": round(avg[q], 1)}
                         for q, n in sorted(top.items(), key=lambda x: (-x[1], x[0]))[:20]],
        "no_result_searches": [{"query": q, "category": c, "count": n}
                               for (q, c), n in sorted(empty.items(), key=lambda x: (-x[1], x[0]))[:20]],
        "no_result_count": sum(empty.values()),
        "pages": [{"kind": k, "name": nm, "count": n}
                  for (k, nm), n in sorted(pages.items(), key=lambda x: (-x[1], x[0]))[:40]],
        "by_hour": [{"hour": h, "count": sum(1 for e in rows if e.hour == h)} for h in range(24)],
        "by_weekday": [{"weekday": d, "count": sum(1 for e in rows if e.weekday == d)} for d in range(7)],
    }


class World:
    def __init__(self):
        self.admin = person("admin", is_staff=True)
        self.staff = person("seller", is_staff=True)  # a staff account is the admin, whatever its role
        self.farmer = person("seller")
        self.people = {"admin": self.admin, "staff": self.staff, "farmer": self.farmer,
                       "buyer1": person("buyer"), "buyer2": person("buyer")}
        self.listings = [
            Listing.objects.create(seller=self.farmer, name=name, category=cat, quantity=10 ** 6, unit="kg",
                                   price=3000, district=district)
            for name, cat, district in [("Beans", "Legumes", "Mbale"), ("Maize grain", "Cereals", "Gulu"),
                                        ("Matooke", "Fruits", "Mbarara")]]


class ActivityFlow(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.savepoint = transaction.savepoint()
        self.w = World()
        self.expected = Counter()  # (owner, kind) -> events that must exist
        self.deleted = set()
        self.admin_ids = [self.w.admin.pk, self.w.staff.pk]

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)

    # ── helpers ──
    def actors(self):
        return sorted(self.w.people) + ["anon"]

    def pick_actor(self, i):
        names = self.actors()
        return names[i % len(names)]

    def caller(self, name, visitor_id):
        u = self.w.people.get(name)
        return u, client(u, visitor_id)

    def who(self, u, visitor_id):
        if u is not None:
            return ("u", u.pk)
        return ("v", visitor_id if visitor_id and VISITOR_ID.match(visitor_id) else "")

    def counted(self, u):
        return not (u is not None and is_platform_admin(u))

    def run(self, broken, fn):
        if broken:
            with broken_recording(), mock.patch("activity.record.log"):  # quiet: the failure is on purpose
                return fn()
        return fn()

    def expect(self, u, visitor_id, kind, n, broken):
        if n and self.counted(u) and not broken:
            self.expected[(self.who(u, visitor_id), kind)] += n

    def check_last(self, kind, listing):
        ev = Event.objects.filter(kind=kind).order_by("-id").first()
        assert ev.listing_id == (listing.pk if listing else None)
        if listing is not None:
            assert ev.category == listing.category and ev.district == listing.district, "A3"

    # ── A1, A2, A11 ──
    @rule(a=st.integers(0, 20), url=st.sampled_from(SEARCH_URLS), q=st.one_of(st.none(), query),
          category=st.sampled_from([None, "", "Legumes", "Cereals", "Tubers", "All"]),
          district=st.sampled_from([None, "", "Mbale", "Gulu", "Kasese", "All"]),
          page=st.sampled_from([None, "1", "2"]), vid=visitor, broken=st.booleans())
    def search(self, a, url, q, category, district, page, vid, broken):
        name = self.pick_actor(a)
        u, c = self.caller(name, vid)
        params = {k: v for k, v in {"q": q, "category": category, "district": district, "page": page}.items()
                  if v is not None}
        before = Event.objects.filter(kind="search").count()
        r = self.run(broken, lambda: c.get(url, params))
        is_search = r.status_code == 200 and page in (None, "1") and bool(
            (q or "").strip() or category not in (None, "", "All") or district not in (None, "", "All"))
        n = 1 if is_search and self.counted(u) and not broken else 0
        assert Event.objects.filter(kind="search").count() == before + n, f"A1: {params} by {name}"
        if n:
            ev = Event.objects.filter(kind="search").order_by("-id").first()
            assert ev.result_count == r.data["count"] and ev.no_results == (r.data["count"] == 0), "A2"
        self.expect(u, vid, "search", n, broken)
        if broken:  # A11: the same request with recording working gives the same answer
            again = c.get(url, params)
            assert (again.status_code, again.json()) == (r.status_code, r.json()), "A11: search answer changed"
            self.expect(u, vid, "search", 1 if is_search else 0, False)

    # ── A3, A11 ──
    @rule(a=st.integers(0, 20), pick=st.integers(0, 2), vid=visitor, broken=st.booleans())
    def view(self, a, pick, vid, broken):
        u, c = self.caller(self.pick_actor(a), vid)
        listing = self.w.listings[pick]
        r = self.run(broken, lambda: c.get(f"/api/v1/trade/products/{listing.slug}/"))
        assert r.status_code == 200, "A11"
        self.expect(u, vid, "view", 1, broken)
        if self.counted(u) and not broken:
            self.check_last("view", listing)

    @rule(a=st.integers(0, 20), pick=st.integers(0, 2), broken=st.booleans())
    def cart_add(self, a, pick, broken):
        name = self.pick_actor(a)
        u, c = self.caller(name, None)
        listing = self.w.listings[pick]
        before = CartItem.objects.filter(listing=listing).count(), Event.objects.count()
        r = self.run(broken, lambda: c.post("/api/v1/trade/cart/", {"listing": listing.pk, "quantity": 1},
                                            format="json"))
        ok = u is not None and u.role == "buyer" and not is_platform_admin(u)
        assert (r.status_code == 201) == ok, f"A11: {name} got {r.status_code}"
        if ok:
            assert CartItem.objects.filter(user=u, listing=listing).exists(), "A11: the cart item was not saved"
            self.expect(u, None, "cart_add", 1, broken)
            if not broken:
                self.check_last("cart_add", listing)
        else:
            assert Event.objects.count() == before[1], "A3: a refused cart add was recorded"

    @rule(a=st.integers(0, 20), pick=st.integers(0, 2), broken=st.booleans())
    def request_quote(self, a, pick, broken):
        name = self.pick_actor(a)
        u, c = self.caller(name, None)
        listing = self.w.listings[pick]
        n_qr, n_ev = QuotationRequest.objects.count(), Event.objects.count()
        r = self.run(broken, lambda: c.post("/api/v1/trade/quotation-requests/",
                                            {"listing": listing.pk, "quantity": 5}, format="json"))
        ok = u is not None and u.role == "buyer" and not is_platform_admin(u)
        assert (r.status_code == 201) == ok, f"A11: {name} got {r.status_code} {r.content[:200]}"
        assert QuotationRequest.objects.count() == n_qr + ok, "A11: the quote request was not saved"
        if ok:
            self.expect(u, None, "quote_request", 1, broken)
            if not broken:
                self.check_last("quote_request", listing)
        else:
            assert Event.objects.count() == n_ev, "A3: a refused quote request was recorded"

    @rule(a=st.integers(0, 20), broken=st.booleans())
    def checkout(self, a, broken):
        u, c = self.caller(self.pick_actor(a), None)
        if u is None or not CartItem.objects.filter(user=u).exists():
            return
        n_items, n_qr = CartItem.objects.filter(user=u).count(), QuotationRequest.objects.count()
        r = self.run(broken, lambda: c.post("/api/v1/trade/cart/checkout/", {}, format="json"))
        assert r.status_code == 201, f"A11: checkout got {r.status_code}"
        assert QuotationRequest.objects.count() == n_qr + n_items
        self.expect(u, None, "quote_request", n_items, broken)

    @rule(pick=st.integers(0, 50), broken=st.booleans())
    def seller_quotes_and_buyer_accepts(self, pick, broken):
        open_requests = list(QuotationRequest.objects.filter(status="open").order_by("pk"))
        if not open_requests:
            return
        qr = open_requests[pick % len(open_requests)]
        r = client(self.w.farmer).post(f"/api/v1/trade/quotation-requests/{qr.pk}/quote/",
                                       {"unit_price": 2900, "valid_until": soon()}, format="json")
        assert r.status_code == 201, r.content
        n_orders = Order.objects.count()
        buyer = qr.buyer
        r = self.run(broken, lambda: client(buyer).post(f"/api/v1/trade/quotations/{r.data['id']}/accept/",
                                                        {"delivery_mode": "Motor truck"}, format="json"))
        assert r.status_code == 200, f"A11: accept got {r.status_code} {r.content[:200]}"
        assert Order.objects.count() == n_orders + 1, "A11: the order was not made"
        self.expect(buyer, None, "purchase", 1, broken)
        if not broken:
            self.check_last("purchase", qr.listing)

    # ── A4, A11 ──
    @rule(a=st.integers(0, 20), items=st.lists(item, max_size=MAX_BATCH + 10), vid=visitor, broken=st.booleans())
    def send_batch(self, a, items, vid, broken):
        u, c = self.caller(self.pick_actor(a), vid)
        valid = Counter(i["kind"] for i in items[:MAX_BATCH]
                        if isinstance(i, dict) and i.get("kind") in ("page", "feature")
                        and isinstance(i.get("name"), str) and NAME.match(i["name"]) and not has_contact(i["name"]))
        r = self.run(broken, lambda: c.post("/api/v1/activity/events/", {"events": items}, format="json"))
        assert r.status_code == 202, "A11"
        saved = sum(valid.values()) if self.counted(u) and not broken else 0
        assert r.data["saved"] == saved, f"A4: saved {r.data['saved']}, expected {saved}"
        for kind, n in valid.items():
            self.expect(u, vid, kind, n, broken)

    # ── A7 ──
    @rule()
    def newcomer(self):
        self.w.people[f"buyer{next(_seq)}"] = person("buyer")

    @rule(a=st.integers(0, 20))
    def delete_account(self, a):
        name = self.pick_actor(a)
        u = self.w.people.get(name)
        if u is None or u in (self.w.admin, self.w.farmer):
            return
        pk = u.pk
        try:
            with transaction.atomic():
                u.delete()
        except ProtectedError:  # someone with orders keeps their account; that is the orders app's rule
            return
        del self.w.people[name]
        self.deleted.add(pk)
        for key in [k for k in self.expected if k[0] == ("u", pk)]:
            del self.expected[key]

    # ── A10, A13 (old events, so date ranges and hours matter) ──
    @rule(hours=st.integers(1, 24 * 9))
    def time_passes(self, hours):
        for ev in Event.objects.all():
            ev.created_at -= timedelta(hours=hours)
            local = ev.created_at.astimezone(KAMPALA)
            ev.hour, ev.weekday = local.hour, local.weekday()
            ev.save(update_fields=["created_at", "hour", "weekday"])

    # ── A12, A13, A14 ──
    @rule(a=st.integers(0, 20), start=st.integers(-12, 1), length=st.integers(-2, 12))
    def read_summary(self, a, start, length):
        name = self.pick_actor(a)
        u, c = self.caller(name, "visitor-1234abcd")
        today = timezone.localtime(timezone.now(), KAMPALA).date()
        first, last = today + timedelta(days=start), today + timedelta(days=start + length)
        n = Event.objects.count()
        r = c.get("/api/v1/activity/summary/", {"start": first.isoformat(), "end": last.isoformat()})
        assert Event.objects.count() == n, "reading the summary was recorded"
        if not (u is not None and is_platform_admin(u)):
            assert r.status_code in (401, 403), f"A12: {name} read the summary"
            return
        if first > last:
            assert r.status_code == 400, "A14"
            return
        assert r.status_code == 200, r.content
        want = summary_oracle(first, last)
        for key, value in want.items():
            assert r.data[key] == value, f"A13: {key}: {r.data[key]} != {value}"

    # ── invariants ──
    @invariant()
    def a1_a3_a4_a7_a9_exactly_the_expected_events(self):
        got = Counter((owner(e), e.kind) for e in Event.objects.all())
        want = +self.expected
        assert got == want, f"extra: {got - want}, missing: {want - got}"

    @invariant()
    def a2_flag_matches_count(self):
        for e in Event.objects.all():
            assert e.no_results == (e.kind == "search" and e.result_count == 0), "A2"

    @invariant()
    def a5_a6_no_contacts_and_no_address(self):
        for e in Event.objects.all():
            for text in texts(e):
                assert not has_contact(text), f"A5: {text!r}"
                assert "127.0.0.1" not in text, "A6"

    @invariant()
    def a7_a8_none_for_admin_or_deleted(self):
        assert not Event.objects.filter(user_id__in=self.admin_ids).exists(), "A8"
        assert not Event.objects.filter(user_id__in=self.deleted).exists(), "A7"

    @invariant()
    def a9_user_or_visitor(self):
        assert not Event.objects.filter(user__isnull=False).exclude(visitor_id="").exists(), "A9"

    @invariant()
    def a10_kampala_time(self):
        for e in Event.objects.all():
            local = e.created_at.astimezone(KAMPALA)
            assert (e.hour, e.weekday) == (local.hour, local.weekday()), "A10"


def patches():
    return [mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True),
            mock.patch("notifications.sms.send_sms"), mock.patch("trade.views.notify")]


class ActivityRulesTest(TestCase):
    def test_activity_rules_hold_for_random_action_sequences(self):
        ps = patches()
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        # BREAK_CHECK=1 skips shrinking, so a deliberate-break run reports quickly.
        quick = {"phases": [Phase.explicit, Phase.reuse, Phase.generate]} if os.environ.get("BREAK_CHECK") else {}
        run_state_machine_as_test(ActivityFlow, settings=settings(
            max_examples=20, stateful_step_count=15, deadline=None, **quick,
            suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))


class ActivityPropertyTests(HypothesisTestCase):
    def setUp(self):
        for p in patches():
            p.start()
            self.addCleanup(p.stop)
        self.w = World()

    @settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(q=query)
    def test_a5_search_text_never_keeps_a_contact(self, q):
        client(self.w.people["buyer1"]).get("/api/v1/trade/products/", {"q": q})
        for e in Event.objects.all():
            assert not has_contact(e.query), (q, e.query)

    @settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(start=st.dates(), end=st.dates())
    def test_a14_bad_ranges_refused(self, start, end):
        r = client(self.w.admin).get("/api/v1/activity/summary/", {"start": start.isoformat(), "end": end.isoformat()})
        ok = start <= end and (end - start).days + 1 <= 366
        self.assertEqual(r.status_code, 200 if ok else 400)


class ActivityScenarios(TestCase):
    """Fixed checks that keep the machine honest."""

    def setUp(self):
        for p in patches():
            p.start()
            self.addCleanup(p.stop)
        self.w = World()
        self.buyer = self.w.people["buyer1"]

    def test_positive_control_each_kind_is_recorded(self):
        """The rules above would pass on an empty table; this shows events really are written."""
        b = client(self.buyer)
        listing = self.w.listings[0]
        b.get("/api/v1/trade/products/", {"q": "beans"})
        b.get(f"/api/v1/trade/products/{listing.slug}/")
        b.post("/api/v1/trade/cart/", {"listing": listing.pk, "quantity": 1}, format="json")
        r = b.post("/api/v1/trade/quotation-requests/", {"listing": listing.pk, "quantity": 5}, format="json")
        q = client(self.w.farmer).post(f"/api/v1/trade/quotation-requests/{r.data['id']}/quote/",
                                       {"unit_price": 2900, "valid_until": soon()}, format="json")
        b.post(f"/api/v1/trade/quotations/{q.data['id']}/accept/", {"delivery_mode": "Motor truck"}, format="json")
        b.post("/api/v1/activity/events/", {"events": [{"kind": "page", "name": "/market"}]}, format="json")
        kinds = Counter(Event.objects.filter(user=self.buyer).values_list("kind", flat=True))
        self.assertEqual(kinds, Counter(["search", "view", "cart_add", "quote_request", "purchase", "page"]))
        ev = Event.objects.get(kind="search")
        self.assertEqual((ev.query, ev.result_count, ev.no_results), ("beans", 1, False))
        self.assertEqual(ev.district, self.buyer.district)

    def test_a2_nothing_found_is_flagged(self):
        client(self.buyer).get("/api/v1/listings/", {"q": "cassava"})
        ev = Event.objects.get(kind="search")
        self.assertEqual((ev.query, ev.result_count, ev.no_results), ("cassava", 0, True))

    def test_a1_later_pages_and_plain_browsing_are_not_searches(self):
        for _ in range(30):
            Listing.objects.create(seller=self.w.farmer, name="Beans", category="Legumes", quantity=9, unit="kg",
                                   price=1, district="Mbale")
        c = client(self.buyer)
        self.assertEqual(c.get("/api/v1/trade/products/", {"q": "beans", "page": "2"}).status_code, 200)
        c.get("/api/v1/trade/products/")
        c.get("/api/v1/trade/products/", {"sort": "price"})
        self.assertFalse(Event.objects.exists())

    def test_a6_no_address_field(self):
        fields = {f.name for f in Event._meta.get_fields()}
        self.assertFalse({"ip", "ip_address", "address", "remote_addr", "user_agent"} & fields)
        client(None, "visitor-1234abcd").get("/api/v1/trade/products/", {"q": "maize"},
                                             REMOTE_ADDR="41.210.5.9", HTTP_X_FORWARDED_FOR="41.210.5.9")
        ev = Event.objects.get()
        self.assertNotIn("41.210.5.9", str([getattr(ev, f.attname) for f in Event._meta.concrete_fields]))

    def test_a7_deleting_an_account_deletes_its_events_only(self):
        other = self.w.people["buyer2"]
        client(self.buyer).get("/api/v1/trade/products/", {"q": "beans"})
        client(other).get("/api/v1/trade/products/", {"q": "maize"})
        self.buyer.delete()
        self.assertEqual(list(Event.objects.values_list("user_id", flat=True)), [other.pk])

    def test_a11_failure_inside_a_transaction_keeps_the_quote_request(self):
        """The quote request runs in a transaction; a broken insert must not spoil it."""
        listing = self.w.listings[1]
        with broken_recording(), self.assertLogs("activity.record", "ERROR"):
            r = client(self.buyer).post("/api/v1/trade/quotation-requests/", {"listing": listing.pk, "quantity": 5},
                                        format="json")
        self.assertEqual(r.status_code, 201)
        self.assertTrue(QuotationRequest.objects.filter(pk=r.data["id"]).exists())
        self.assertFalse(Event.objects.exists())

    def test_a11_failure_while_building_is_swallowed(self):
        with mock.patch("activity.record._build", side_effect=RuntimeError("clock")), \
                self.assertLogs("activity.record", "ERROR"):
            r = client(self.buyer).get(f"/api/v1/trade/products/{self.w.listings[0].slug}/")
        self.assertEqual(r.status_code, 200)

    def test_a8_admin_is_not_recorded_but_others_are(self):
        for name in ("admin", "staff", "buyer1"):
            client(self.w.people[name]).get("/api/v1/trade/products/", {"q": "beans"})
            client(self.w.people[name]).post("/api/v1/activity/events/",
                                            {"events": [{"kind": "page", "name": "/market"}]}, format="json")
        self.assertEqual(set(Event.objects.values_list("user_id", flat=True)), {self.buyer.pk})

    def test_a12_non_admins_refused(self):
        for c in (client(), client(self.buyer), client(self.w.farmer)):
            self.assertIn(c.get("/api/v1/activity/summary/").status_code, (401, 403))
        self.assertEqual(client(self.w.admin).get("/api/v1/activity/summary/").status_code, 200)

    def test_a13_date_range_edges_in_kampala_time(self):
        """An event at 00:30 Kampala on a day belongs to that day, though it is 21:30 UTC the day before."""
        client(self.buyer).get("/api/v1/trade/products/", {"q": "beans"})
        ev = Event.objects.get()
        day = timezone.localdate() - timedelta(days=3)
        ev.created_at = datetime.combine(day, time(0, 30), tzinfo=KAMPALA)
        ev.hour, ev.weekday = 0, day.weekday()
        ev.save()
        admin = client(self.w.admin)
        on = admin.get("/api/v1/activity/summary/", {"start": day.isoformat(), "end": day.isoformat()}).data
        before = (day - timedelta(days=1)).isoformat()
        off = admin.get("/api/v1/activity/summary/", {"start": before, "end": before}).data
        self.assertEqual((on["totals"]["search"], off["totals"]["search"]), (1, 0))
        self.assertEqual(on["by_hour"][0], {"hour": 0, "count": 1})
        self.assertEqual(on["top_searches"], [{"query": "beans", "count": 1, "avg_results": 1.0}])

    def test_a14_bad_date_refused(self):
        self.assertEqual(client(self.w.admin).get("/api/v1/activity/summary/", {"start": "yesterday"}).status_code,
                         400)
