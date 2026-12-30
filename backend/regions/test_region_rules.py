"""
The region rules (G1 to G14). Pure rules are checked with Hypothesis over random names;
the database rules by a machine that creates and edits records across every model that has
a district, through the real API where there is one, and after every step checks that every
region filter returns exactly the right records.

  G1  every official district maps to exactly one of the four regions (Central, Eastern,
      Northern, Western); 136 names: 135 districts plus Kampala; no district in two regions
  G2  normalize is idempotent: normalize(normalize(x)) = normalize(x), for every string x
  G3  spellings of one district map to the same district and region: case, extra spaces,
      a trailing "District" or "City", hyphen or space, doubled letters, listed aliases
  G4  matching never mixes up two districts: distinct official districts have distinct keys,
      and an alias never takes over an official district's key
  G5  an unknown district gives no region (None), and so do empty and missing names
  G6  region_of is total: for every input it returns one of the four regions or None, never raises
  G7  saving any record that has a district stores region = region_of(district), on create,
      on change, and on a save limited to the district field
  G8  nobody sets the region directly: a region put on the record or sent to the API is
      replaced by region_of(district)
  G9  filtering by region R returns exactly the records whose district maps to R
  G10 filtering by district D returns exactly the records whose district is D, however
      either is spelled (normalize(district) = normalize(D))
  G11 region and district filters together return the intersection of the two
  G12 every API row that shows a district also shows region = region_of(district)
  G13 GET /regions/ lists exactly the backend table: the four regions in order, each with
      exactly its districts; this is the only list the frontend uses
  G14 the backfill used by the migrations sets region = region_of(district) on every row,
      and a region filter that is not one of the four regions is refused (400), "All" means no filter
"""

import itertools
import re
from datetime import timedelta
from unittest import mock

from django.db import transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from rest_framework.test import APIClient

from accounts.models import User
from listings.models import Listing, PreHarvestPlan
from market_data.models import PriceHistory
from organizations.models import CollectionCentre, Customer, Organization, Outgrower, ServiceListing
from regions import districts as D
from regions.districts import DISTRICTS, REGIONS, normalize, region_of
from regions.models import backfill
from trade.models import BuyerRequest

_seq = itertools.count(1)
OFFICIAL = sorted(DISTRICTS)
SAMPLES = ["Ssembabule District", "LUWERO", "  kassanda  ", "Madi Okollo", "Gulu City", "Kibale", "Kabong",
           "Kampala Capital City", "Fort Portal", "Atlantis", "Kira Town", "", "Mbale district", "luuka"]


# ── spelling variants (G3) ──────────────────────────────────────────────────

@st.composite
def variant(draw, name):
    """A way people might write the district `name`."""
    s = name
    if draw(st.booleans()):
        s = s.replace("-", " ") if "-" in s else s
    if draw(st.booleans()):  # double one letter, as in Ssembabule
        i = draw(st.integers(0, len(s) - 1))
        if s[i].isalpha():
            s = s[: i + 1] + s[i] + s[i + 1:]
    if draw(st.booleans()):  # drop one letter of a doubled pair, as in Luwero
        s = re.sub(r"([a-z])\1", r"\1", s, count=1, flags=re.I)
    s = "".join(c.upper() if draw(st.booleans()) else c.lower() for c in s)
    s += draw(st.sampled_from(["", " District", " district", " DISTRICT", " City"]))
    pad = st.sampled_from(["", " ", "  ", "\t"])
    s = draw(pad) + re.sub(" ", lambda _: " " + draw(pad), s) + draw(pad)
    return s


official = st.sampled_from(OFFICIAL)
any_name = st.one_of(official, official.flatmap(variant), st.sampled_from(SAMPLES), st.text(max_size=20))


class RegionTableRules(SimpleTestCase):
    def test_g1_every_district_in_exactly_one_of_four_regions(self):
        listed = [d for r in REGIONS for d in D._BY_REGION[r]]
        self.assertEqual(len(listed), len(set(listed)), "a district is listed twice")
        self.assertEqual(len(DISTRICTS), 136)
        self.assertEqual(set(D._BY_REGION), set(REGIONS))
        self.assertEqual(REGIONS, ("central", "eastern", "northern", "western"))
        self.assertTrue(set(DISTRICTS.values()) <= set(REGIONS))
        counts = {r: sum(1 for v in DISTRICTS.values() if v == r) for r in REGIONS}
        self.assertEqual(counts, {"central": 26, "eastern": 37, "northern": 38, "western": 35})
        self.assertEqual(region_of("Kampala"), "central")

    def test_g1_known_places(self):
        for d, r in [("Wakiso", "central"), ("Mbale", "eastern"), ("Gulu", "northern"), ("Mbarara", "western"),
                     ("Jinja", "eastern"), ("Arua", "northern"), ("Kasese", "western"), ("Masaka", "central"),
                     ("Soroti", "eastern"), ("Hoima", "western"), ("Lira", "northern"), ("Kalangala", "central")]:
            self.assertEqual(region_of(d), r, d)

    @given(st.text())
    @settings(max_examples=50)
    def test_g2_normalize_is_idempotent(self, x):
        self.assertEqual(normalize(normalize(x)), normalize(x))

    def test_g2_idempotent_on_names_that_join_into_a_suffix(self):
        """Random text rarely hits these: words that only become "district" or "city" once joined."""
        for x in ["dis trict", "ci ty", "Gulu dis-trict", "ccity", "mu nicipality", "Dis Trict District", "c-i-t-y"]:
            self.assertEqual(normalize(normalize(x)), normalize(x), repr(x))

    @given(official.flatmap(lambda d: st.tuples(st.just(d), variant(d))))
    @settings(max_examples=50)
    def test_g3_spellings_of_a_district_map_to_it(self, pair):
        d, v = pair
        self.assertEqual(D.canonical_district(v), d, repr(v))
        self.assertEqual(region_of(v), DISTRICTS[d])

    def test_g3_listed_spellings(self):
        for a, b in [("Sembabule", "Ssembabule"), ("Luweero", "Luwero"), ("Kasanda", "Kassanda"),
                     ("Kibaale", "Kibale"), ("Kaabong", "Kabong"), ("Madi-Okollo", "Madi Okollo"),
                     ("Kampala", "Kampala Capital City"), ("Kampala", "KCCA"), ("Gulu", "Gulu City"),
                     ("Luuka", "Luka"), ("Buliisa", "Bulisa"), ("Kabarole", "Fort Portal"),
                     ("Kapelebyong", "Kapelabyong"), ("Bunyangabu", "Bunyangabo")]:
            self.assertEqual(D.canonical_district(b), a, b)
            self.assertEqual(region_of(b), region_of(a))

    def test_g4_no_two_districts_share_a_key(self):
        keys = [normalize(d) for d in OFFICIAL]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertNotIn("", keys)
        for alias, target in D.ALIASES.items():
            self.assertIn(target, DISTRICTS)
            self.assertEqual(D.canonical_district(alias), target)
        for d in OFFICIAL:
            self.assertEqual(D.canonical_district(d), d)

    @given(st.text(max_size=30))
    @settings(max_examples=50)
    def test_g5_unknown_gives_none(self, x):
        known = {normalize(d) for d in OFFICIAL} | {normalize(a) for a in D.ALIASES}
        if normalize(x) not in known:
            self.assertIsNone(region_of(x))

    def test_g5_unknown_examples(self):
        for x in [None, "", "   ", "District", "City", "Atlantis", "Kira Town", "Nairobi", "Kampal", "Western"]:
            self.assertIsNone(region_of(x), repr(x))

    @given(st.one_of(st.none(), st.integers(), any_name))
    @settings(max_examples=50)
    def test_g6_region_of_is_total(self, x):
        self.assertIn(region_of(x), (*REGIONS, None))

    def test_g13_districts_in(self):
        for r in REGIONS:
            self.assertEqual(D.districts_in(r), sorted(d for d, v in DISTRICTS.items() if v == r))
        self.assertEqual(D.districts_in("north"), [])


# ── records that carry a district ───────────────────────────────────────────

def person(role, **extra):
    n = next(_seq)
    return User.objects.create_user(phone=f"+2567760{n:05d}", email=f"g{n}@regions.ug", name=f"{role.title()} {n}",
                                    role=role, is_verified=True, **extra)


def client(user=None):
    c = APIClient()
    if user:
        c.force_authenticate(user)
    return c


def soon(days=10):
    return timezone.localdate() + timedelta(days=days)


def make(kind, district, ctx):
    """Create one record of `kind` with `district`. ctx holds a seller, a buyer and an organization."""
    seller, buyer, org = ctx["seller"], ctx["buyer"], ctx["org"]
    n = next(_seq)
    if kind == "listing":
        return Listing.objects.create(seller=seller, name=f"Beans {n}", category="Legumes", quantity=50, unit="kg",
                                      price=3000, district=district)
    if kind == "plan":
        return PreHarvestPlan.objects.create(seller=seller, name=f"Maize {n}", category="Cereals", district=district,
                                             date_planted=timezone.localdate(), expected_harvest=soon(60),
                                             quantity=100, unit="kg", price=1000)
    if kind == "user":
        return person("seller", district=district)
    if kind == "org":
        return Organization.objects.create(name=f"Coop {n}", district=district)
    if kind == "outgrower":
        return Outgrower.objects.create(organization=org, full_name=f"Farmer {n}", phone=f"07{n:08d}", district=district)
    if kind == "centre":
        return CollectionCentre.objects.create(organization=org, name=f"Centre {n}", district=district)
    if kind == "service":
        return ServiceListing.objects.create(organization=org, category="transport", title=f"Truck {n}", district=district)
    if kind == "customer":
        return Customer.objects.create(organization=org, name=f"Shop {n}", district=district)
    if kind == "request":
        return BuyerRequest.objects.create(buyer=buyer, product_name=f"Maize {n}", category="Cereals", quantity=10,
                                           unit="kg", district=district, deadline=soon())
    if kind == "price":
        return PriceHistory.objects.create(crop_name=f"Maize {n}", price=1000, district=district)
    raise ValueError(kind)


KINDS = ["listing", "plan", "user", "org", "outgrower", "centre", "service", "customer", "request", "price"]
district_value = st.one_of(official, official.flatmap(variant), st.sampled_from(SAMPLES))


def rows(c, url):
    """Every row of a list endpoint, following pages."""
    out = []
    while url:
        r = c.get(url)
        assert r.status_code == 200, (url, r.status_code, r.content[:300])
        body = r.json()
        if isinstance(body, list):
            return body
        out += body["results"]
        url = body.get("next")
    return out


class PlaceMachine(RuleBasedStateMachine):
    """Creates and edits records anywhere in Uganda (and some nowhere), then checks the filters."""

    def __init__(self):
        super().__init__()
        self.savepoint = transaction.savepoint()
        self.seller, self.buyer, self.viewer = person("seller"), person("buyer"), person("buyer")
        self.admin = person("admin", is_staff=True)
        self.org = Organization.objects.create(name=f"Home coop {next(_seq)}", district="Wakiso")
        self.ctx = {"seller": self.seller, "buyer": self.buyer, "org": self.org}
        self.items = []  # (kind, pk)
        self.c_public, self.c_viewer, self.c_admin = client(), client(self.viewer), client(self.admin)

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)

    def obj(self, kind, pk):
        return {"listing": Listing, "plan": PreHarvestPlan, "user": User, "org": Organization, "outgrower": Outgrower,
                "centre": CollectionCentre, "service": ServiceListing, "customer": Customer,
                "request": BuyerRequest, "price": PriceHistory}[kind].objects.get(pk=pk)

    @rule(kind=st.sampled_from(KINDS), district=district_value)
    def create(self, kind, district):
        self.items.append((kind, make(kind, district, self.ctx).pk))

    @rule(i=st.integers(0, 50), district=district_value, limited=st.booleans())
    def change_district(self, i, district, limited):
        if not self.items:
            return
        o = self.obj(*self.items[i % len(self.items)])
        o.district = district
        o.save(update_fields=["district"]) if limited else o.save()

    @rule(i=st.integers(0, 50), region=st.sampled_from([*REGIONS, "", None, "nowhere"]))
    def force_region(self, i, region):
        """G8 by the back door: put a region on the record and save it."""
        if not self.items:
            return
        o = self.obj(*self.items[i % len(self.items)])
        o.region = region
        o.save()

    @rule(district=district_value, region=st.sampled_from(REGIONS))
    def api_listing_with_region(self, district, region):
        """G8 through the API: a seller sends a region with a new listing, then with an edit."""
        seller = client(person("seller"))  # a fresh seller each time stays inside the free plan's limit
        r = seller.post("/api/v1/listings/", {"name": "Cassava", "category": "Tubers", "quantity": 20,
                                                     "unit": "kg", "price": 900, "district": district,
                                                     "region": region}, format="json")
        assert r.status_code == 201, r.content[:300]
        pk = r.json()["id"]
        self.items.append(("listing", pk))
        assert r.json()["region"] == region_of(r.json()["district"]), r.json()  # empty district -> the seller's
        r = seller.patch(f"/api/v1/listings/{pk}/", {"region": region, "district": district}, format="json")
        assert r.status_code == 200, r.content[:300]

    # ── invariants ──
    @invariant()
    def g7_g8_stored_region_follows_district(self):
        for kind, pk in self.items:
            o = self.obj(kind, pk)
            assert o.region == region_of(o.district), (kind, o.district, o.region)

    def expected(self, kinds, region=None, district=None):
        out = set()
        for kind, pk in self.items:
            if kind not in kinds:
                continue
            o = self.obj(kind, pk)
            if region and region_of(o.district) != region:
                continue
            if district and normalize(o.district) != normalize(district):
                continue
            out.add(o.pk)
        return out

    ENDPOINTS = {
        "products": ("public", "/api/v1/trade/products/?page_size=100&", "listing"),
        "listings": ("public", "/api/v1/listings/?", "listing"),
        "requests": ("viewer", "/api/v1/trade/buyer-requests/?page_size=100&", "request"),
        "services": ("public", "/api/v1/org/services/?page_size=200&", "service"),
        "orgs": ("admin", "/api/v1/platform/orgs/?", "org"),
    }

    @rule(endpoint=st.sampled_from(sorted(ENDPOINTS)), region=st.sampled_from([*REGIONS, None]),
          district=st.sampled_from([None, "Luweero", "Ssembabule District", "gulu", "Mbale", "Kabarole", "Atlantis"]))
    def filter_list(self, endpoint, region, district):
        """G9, G10, G11, G12: the list filtered by place is exactly the records in that place."""
        who, base, kind = self.ENDPOINTS[endpoint]
        c = {"public": self.c_public, "viewer": self.c_viewer, "admin": self.c_admin}[who]
        q = "&".join(f"{k}={v}" for k, v in [("region", region), ("district", district)] if v)
        got = rows(c, base + q)
        mine = {pk for k, pk in self.items if k == kind}
        if kind == "org":
            slugs = dict(Organization.objects.filter(pk__in=mine).values_list("slug", "pk"))
            ids = {slugs[r["slug"]] for r in got if r["slug"] in slugs}
        else:
            ids = {r["id"] for r in got} & mine
        assert ids == self.expected({kind}, region, district), (endpoint, region, district, ids)
        for r in got:
            assert r["region"] == region_of(r["district"]), r  # G12
            if region:
                assert r["region"] == region, r


def patched():
    return [mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True),
            mock.patch("notifications.sms.send_sms")]


class RegionMachineTest(TestCase):
    def test_region_rules_hold_for_random_records(self):
        ps = patched()
        for p in ps:
            p.start()
        try:
            run_state_machine_as_test(PlaceMachine, settings=settings(
                max_examples=20, stateful_step_count=15, deadline=None,
                suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))
        finally:
            for p in ps:
                p.stop()


class RegionScenarios(TestCase):
    def setUp(self):
        self.ps = patched()
        for p in self.ps:
            p.start()
        self.seller, self.buyer = person("seller"), person("buyer")
        self.org = Organization.objects.create(name="Gulu growers", district="Gulu")
        self.ctx = {"seller": self.seller, "buyer": self.buyer, "org": self.org}

    def tearDown(self):
        for p in self.ps:
            p.stop()

    def test_g7_every_model_with_a_district(self):
        for kind in KINDS:
            for district, region in [("Ssembabule District", "central"), ("Atlantis", None), ("gulu", "northern")]:
                o = make(kind, district, self.ctx)
                o.refresh_from_db()
                self.assertEqual(o.region, region, (kind, district))
            o.district = "Mbarara"
            o.save(update_fields=["district"])
            o.refresh_from_db()
            self.assertEqual(o.region, "western", kind)

    def test_g8_region_is_read_only_on_signup(self):
        r = client().post("/api/v1/accounts/register/", {"name": "Okello", "email": "okello@regions.ug",
                                                          "role": "buyer", "district": "Lira", "region": "central",
                                                          "password": "secret123"}, format="json")
        self.assertEqual(r.status_code, 201, r.content[:300])
        self.assertEqual(r.json()["user"]["region"], "northern")
        self.assertEqual(User.objects.get(email="okello@regions.ug").region, "northern")

    def test_g12_detail_and_org_show_region(self):
        listing = make("listing", "Luwero", self.ctx)
        body = client().get(f"/api/v1/trade/products/{listing.slug}/").json()
        self.assertEqual(body["region"], "central")
        self.assertEqual(body["seller"]["region"], self.seller.region)
        self.assertEqual(self.org.region, "northern")

    def test_g10_outgrowers_filter_by_region_and_district(self):
        from organizations.models import OrgMembership
        OrgMembership.objects.create(organization=self.org, user=self.seller, role="owner")
        a = make("outgrower", "Gulu", self.ctx)
        b = make("outgrower", "Luweero District", self.ctx)
        c = client(self.seller)
        base = f"/api/v1/org/{self.org.slug}/outgrowers/"
        self.assertEqual({r["id"] for r in rows(c, base + "?region=northern")}, {a.pk})
        self.assertEqual({r["id"] for r in rows(c, base + "?district=luwero")}, {b.pk})
        self.assertEqual({r["id"] for r in rows(c, base + "?region=All")}, {a.pk, b.pk})

    def test_g13_regions_endpoint_is_the_backend_table(self):
        r = client().get("/api/v1/regions/")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual([x["slug"] for x in body], list(REGIONS))
        self.assertEqual([x["name"] for x in body], ["Central", "Eastern", "Northern", "Western"])
        seen = [d for x in body for d in x["districts"]]
        self.assertEqual(sorted(seen), OFFICIAL)
        self.assertEqual(len(seen), len(set(seen)))
        for x in body:
            for d in x["districts"]:
                self.assertEqual(DISTRICTS[d], x["slug"])

    def test_g14_backfill_fixes_every_row(self):
        objs = [(kind, make(kind, d, self.ctx)) for kind in KINDS for d in ["Ssembabule", "Atlantis", "Kasese"]]
        for kind, o in objs:  # spoil the stored regions behind save()'s back
            type(o).objects.filter(pk=o.pk).update(region="eastern")
        for model in {type(o) for _, o in objs}:
            backfill(model)
        for kind, o in objs:
            o.refresh_from_db()
            self.assertEqual(o.region, region_of(o.district), (kind, o.district))

    def test_g14_unknown_region_filter_is_refused(self):
        for url in ["/api/v1/trade/products/?region=north", "/api/v1/listings/?region=mars",
                    "/api/v1/org/services/?region=1"]:
            self.assertEqual(client().get(url).status_code, 400, url)
        self.assertEqual(client().get("/api/v1/listings/?region=All").status_code, 200)
        self.assertEqual(client().get("/api/v1/trade/products/?region=Central").status_code, 200)
