"""
The three-plan rules (L1 to L14): Starter, Premium and Enterprise. Growth and Prime are gone and
their organizations are on Premium. Checked with random property tests, a machine that changes
plans through the real API and the Django admin, and fixed scenarios.

  L1  the plan set is exactly {starter, premium, enterprise}: Plan choices = PLAN_ORDER = the keys of
      PLAN_FEATURES = the keys of PLAN_LIMITS, and every plan has the same limit names
  L2  PLAN_ORDER only goes up: for i < j, features(p_i) is a strict subset of features(p_j) and
      every limit(p_i) <= limit(p_j)
  L3  nobody loses: for every old plan o, features(new(o)) contains old_features(o) and every
      limit(new(o)) >= old_limit(o); Starter is unchanged and Premium is the larger of Growth and Prime
  L4  after the organization migration: plan = new(old plan), plan and requested_plan are in the
      three plans (or requested is empty), and a request is kept only if it is above the plan
  L5  after the migration: pending_payment <=> requested_plan is not empty (for organizations that
      were consistent before), and a cleared request leaves the organization active
  L6  after the migration: max_members = max(before, limit(plan).members), the same for farmers;
      caps are never lowered
  L7  for every organization and every metric: what it can use after >= what it could use before
  L8  the migrations are idempotent: running them again changes nothing
  L9  plan prices: no Growth or Prime row is left; Premium keeps an existing Premium price, else
      the Growth price, else Prime's, else the seeded Growth price when any prices exist;
      Starter and Enterprise rows are untouched
  L10 subscribe accepts only the three plans; anything else is refused and changes nothing
  L11 apply_plan_limits stores only one of the three plans: the old names map to Premium,
      unknown names raise and change nothing
  L12 through subscribe, upgrade and the admin "activate requested plan" action: the plan is always
      one of the three, pending <=> a request exists, a request is above the plan, and the stored
      caps match the plan
  L13 no "growth" or "prime" is left in user-facing text: translations, plan labels, API messages,
      the public plans list and the pages' code
  L14 en, lg and sw have identical keys, and every plan has a name and a description in each
"""

import itertools
import json
import re
from pathlib import Path
from unittest import mock

from django.db import transaction
from django.test import TestCase
from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.extra.django import TestCase as PropertyTestCase  # each example in its own transaction
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test
from rest_framework.test import APIClient

from accounts.models import User
from billing.limits import org_limit
from organizations.models import PLAN_FEATURES, PLAN_LIMITS, PLAN_ORDER, Organization, features_for
from organizations.plan_merge import (FALLBACK_PREMIUM_PRICE, MEMBER_FARMER_LIMITS, merge_org_plans,
                                      merge_plan_prices, new_plan)
from public_site.models import PlanPrice

THREE = ["starter", "premium", "enterprise"]
OLD_ORDER = ["starter", "growth", "prime", "enterprise"]

# The four plans exactly as they were before the merge (frozen here on purpose).
_OLD_STEPS = {
    "starter": ["supply_chain", "traceability", "financing", "projects_join"],
    "growth": ["marketplace_selling", "projects_create", "analytics", "exports"],
    "prime": ["featured_products"],
    "enterprise": ["trace_branding"],
}
OLD_FEATURES = {p: set(itertools.chain(*(_OLD_STEPS[q] for q in OLD_ORDER[: i + 1]))) for i, p in enumerate(OLD_ORDER)}
OLD_LIMITS = {
    "starter": {"members": 3, "farmers": 50, "centres": 2, "products": 0, "open_requests": 3,
                "ai_questions": 60, "voice": 60},
    "growth": {"members": 15, "farmers": 500, "centres": 10, "products": 50, "open_requests": 25,
               "ai_questions": 1500, "voice": 1500},
    "prime": {"members": 50, "farmers": 5000, "centres": 50, "products": 500, "open_requests": 200,
              "ai_questions": 10000, "voice": 10000},
    "enterprise": {"members": 500, "farmers": 100000, "centres": 1000, "products": 10000, "open_requests": 2000,
                   "ai_questions": 100000, "voice": 100000},
}

BACKEND = Path(__file__).resolve().parents[1]
_seq = itertools.count(1)
HYP = settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def i18n_dir():
    for candidate in (BACKEND.parent / "frontend" / "src" / "i18n", Path("/frontend/src/i18n")):
        if candidate.is_dir():
            return candidate
    return None


def person(role="seller", **extra):
    n = next(_seq)
    return User.objects.create_user(phone=f"+2567790{n:05d}", email=f"p{n}@plans.ug", name=f"Plan {n}",
                                    role=role, is_verified=True, **extra)


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


class rolled_back:
    """Undo everything an example wrote, so each random example starts from the same database."""

    def __enter__(self):
        self.sp = transaction.savepoint()

    def __exit__(self, *exc):
        transaction.savepoint_rollback(self.sp)


def snapshot(org):
    org.refresh_from_db()
    return (org.plan, org.requested_plan, org.plan_status, org.max_members, org.max_farmers)


# ── random organizations as they could be stored before the merge ──

old_org = st.fixed_dictionaries({
    "plan": st.sampled_from(OLD_ORDER + ["premium"]),
    "requested_plan": st.sampled_from(OLD_ORDER + ["premium", ""]),
    "plan_status": st.sampled_from(["active", "pending_payment", "suspended"]),
    "max_members": st.integers(0, 700),
    "max_farmers": st.integers(0, 120_000),
})
price_row = st.fixed_dictionaries({
    "monthly_ugx": st.one_of(st.none(), st.integers(0, 10**8)),
    "yearly_ugx": st.one_of(st.none(), st.integers(0, 10**9)),
    "trial_days": st.integers(0, 60),
})
price_table = st.dictionaries(st.sampled_from(["starter", "growth", "prime", "premium", "enterprise"]), price_row)


def old_effective_limit(row, metric):
    """What an organization could use before the merge, the way billing.limits counted it."""
    if metric == "members":
        return row["max_members"]
    if metric == "farmers":
        return row["max_farmers"]
    return (OLD_LIMITS.get(row["plan"]) or PLAN_LIMITS[row["plan"]])[metric]


def old_features(plan):
    return OLD_FEATURES.get(plan) or set(features_for(plan))


class PlanTableRules(PropertyTestCase):
    def test_l1_the_plan_set_is_exactly_three(self):
        self.assertEqual(list(Organization.Plan.values), THREE)
        self.assertEqual(PLAN_ORDER, THREE)
        self.assertEqual(set(PLAN_FEATURES), set(THREE))
        self.assertEqual(set(PLAN_LIMITS), set(THREE))
        metrics = {frozenset(v) for v in PLAN_LIMITS.values()}
        self.assertEqual(len(metrics), 1, "every plan must have the same limit names")
        self.assertEqual(set(MEMBER_FARMER_LIMITS), set(THREE))

    @given(i=st.integers(0, 2), j=st.integers(0, 2))
    def test_l2_order_only_goes_up(self, i, j):
        if i >= j:
            return
        lo, hi = PLAN_ORDER[i], PLAN_ORDER[j]
        self.assertLess(set(features_for(lo)), set(features_for(hi)), f"{hi} must include all of {lo} and more")
        for metric, n in PLAN_LIMITS[lo].items():
            self.assertLessEqual(n, PLAN_LIMITS[hi][metric], f"{metric}: {lo} > {hi}")

    @given(old=st.sampled_from(OLD_ORDER))
    def test_l3_nobody_loses_a_feature_or_a_limit(self, old):
        new = new_plan(old)
        self.assertIn(new, THREE)
        self.assertLessEqual(OLD_FEATURES[old], set(features_for(new)), f"{old} -> {new} loses a feature")
        for metric, n in OLD_LIMITS[old].items():
            self.assertGreaterEqual(PLAN_LIMITS[new][metric], n, f"{old} -> {new}: {metric} goes down")

    def test_l3_starter_unchanged_and_premium_is_the_larger_of_growth_and_prime(self):
        self.assertEqual(set(features_for("starter")), OLD_FEATURES["starter"])
        self.assertEqual(PLAN_LIMITS["starter"], OLD_LIMITS["starter"])
        # Premium = everything Growth and Prime had, plus features added to Premium after the merge.
        added_later = {"voice_records", "market_insights"}
        self.assertEqual(set(features_for("premium")), OLD_FEATURES["growth"] | OLD_FEATURES["prime"] | added_later)
        for metric in OLD_LIMITS["growth"]:
            self.assertEqual(PLAN_LIMITS["premium"][metric], max(OLD_LIMITS["growth"][metric], OLD_LIMITS["prime"][metric]))
        # the migration's frozen member and farmer caps agree with the live table today
        for plan in THREE:
            self.assertEqual(MEMBER_FARMER_LIMITS[plan]["members"], PLAN_LIMITS[plan]["members"])
            self.assertEqual(MEMBER_FARMER_LIMITS[plan]["farmers"], PLAN_LIMITS[plan]["farmers"])

    @HYP
    @given(name=st.one_of(st.sampled_from(OLD_ORDER + THREE + ["", "Premium", "PRIME", "gold"]), st.text(max_size=12)))
    def test_l11_apply_plan_limits_stores_only_three_plans(self, name):
        org = Organization(name="Kasese Growers", plan="enterprise", max_members=7, max_farmers=9)
        expected = {"growth": "premium", "prime": "premium"}.get(name, name)
        if expected in THREE:
            org.apply_plan_limits(name)
            self.assertEqual(org.plan, expected)
            self.assertEqual(org.max_members, PLAN_LIMITS[expected]["members"])
            self.assertEqual(org.max_farmers, PLAN_LIMITS[expected]["farmers"])
        else:
            with self.assertRaises(ValueError):
                org.apply_plan_limits(name)
            self.assertEqual((org.plan, org.max_members, org.max_farmers), ("enterprise", 7, 9))


class MigrationRules(PropertyTestCase):
    """The data migration, called directly as a function on real rows."""

    @HYP
    @given(rows=st.lists(old_org, min_size=1, max_size=6))
    def test_l4_to_l8_organizations(self, rows):
        with rolled_back():
            orgs = [Organization.objects.create(name=f"Coop {i}", **row) for i, row in enumerate(rows)]
            merge_org_plans(Organization)
            for org, before in zip(orgs, rows):
                org.refresh_from_db()
                # L4
                self.assertEqual(org.plan, new_plan(before["plan"]))
                self.assertIn(org.plan, THREE)
                self.assertIn(org.requested_plan, THREE + [""])
                if org.requested_plan:
                    self.assertEqual(org.requested_plan, new_plan(before["requested_plan"]))
                    self.assertGreater(THREE.index(org.requested_plan), THREE.index(org.plan))
                elif before["requested_plan"]:
                    old_req = new_plan(before["requested_plan"])
                    self.assertLessEqual(THREE.index(old_req), THREE.index(org.plan), "a real upgrade request was dropped")
                # L5
                was_consistent = (before["plan_status"] == "pending_payment") == bool(before["requested_plan"])
                if was_consistent:
                    self.assertEqual(org.plan_status == "pending_payment", bool(org.requested_plan))
                if before["plan_status"] != "pending_payment":
                    self.assertEqual(org.plan_status, before["plan_status"])
                # L6
                self.assertEqual(org.max_members, max(before["max_members"], PLAN_LIMITS[org.plan]["members"]))
                self.assertEqual(org.max_farmers, max(before["max_farmers"], PLAN_LIMITS[org.plan]["farmers"]))
                # L7
                self.assertLessEqual(old_features(before["plan"]), set(org.features))
                for metric in PLAN_LIMITS[org.plan]:
                    self.assertGreaterEqual(org_limit(org, metric), old_effective_limit(before, metric), metric)
            # L8
            state = sorted(Organization.objects.values_list("pk", "plan", "requested_plan", "plan_status",
                                                            "max_members", "max_farmers"))
            self.assertEqual(merge_org_plans(Organization), 0)
            self.assertEqual(state, sorted(Organization.objects.values_list(
                "pk", "plan", "requested_plan", "plan_status", "max_members", "max_farmers")))

    @HYP
    @given(table=price_table)
    def test_l8_l9_prices(self, table):
        with rolled_back():
            PlanPrice.objects.all().delete()
            for plan, row in table.items():
                PlanPrice.objects.create(plan=plan, **row)
            merge_plan_prices(PlanPrice)
            after = {p.plan: {"monthly_ugx": p.monthly_ugx, "yearly_ugx": p.yearly_ugx, "trial_days": p.trial_days}
                     for p in PlanPrice.objects.all()}
            self.assertLessEqual(set(after), set(THREE))
            for plan in ("starter", "enterprise"):
                self.assertEqual(after.get(plan), table.get(plan))
            source = table.get("premium") or table.get("growth") or table.get("prime")
            if source:
                self.assertEqual(after["premium"], source)
            elif table:
                self.assertEqual({k: after["premium"][k] for k in FALLBACK_PREMIUM_PRICE}, FALLBACK_PREMIUM_PRICE)
            else:
                self.assertNotIn("premium", after)
            merge_plan_prices(PlanPrice)  # L8
            self.assertEqual(after, {p.plan: {"monthly_ugx": p.monthly_ugx, "yearly_ugx": p.yearly_ugx,
                                              "trial_days": p.trial_days} for p in PlanPrice.objects.all()})


class SubscribeOnlyThree(PropertyTestCase):
    def setUp(self):
        self.patches = [mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True),
                        mock.patch("notifications.sms.send_sms")]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.owner = person()
        r = client(self.owner).post("/api/v1/org/", {"name": "Masaka Growers", "org_type": "cooperative"}, format="json")
        assert r.status_code == 201, r.content
        self.org = Organization.objects.get(slug=r.data["slug"])

    @HYP
    @given(plan=st.one_of(st.sampled_from(["growth", "prime", "Growth", "Prime", "PREMIUM", "free", "pro", "", "gold"]),
                          st.text(max_size=10)))
    def test_l10_subscribe_refuses_anything_but_the_three(self, plan):
        if plan in THREE:
            return
        with rolled_back():
            before = snapshot(self.org)
            r = client(self.owner).post(f"/api/v1/org/{self.org.slug}/subscribe/", {"plan": plan}, format="json")
            self.assertEqual(r.status_code, 400, plan)
            self.assertEqual(snapshot(self.org), before)


# ── L12: the plan machine ──

class PlanFlow(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.savepoint = transaction.savepoint()
        self.owner = person()
        self.staff = User.objects.create_superuser(phone=f"+2567791{next(_seq):05d}", name="Staff", password="x-staff-pass")
        self.api = client(self.owner)
        self.admin = APIClient()
        self.admin.force_login(self.staff)
        r = self.api.post("/api/v1/org/", {"name": "Lira Growers", "org_type": "cooperative"}, format="json")
        assert r.status_code == 201, r.content
        self.org = Organization.objects.get(slug=r.data["slug"])
        self.model = {"plan": "starter", "requested": ""}

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)

    @rule(plan=st.sampled_from(THREE + ["growth", "prime"]))
    def subscribe(self, plan):
        before = snapshot(self.org)
        r = self.api.post(f"/api/v1/org/{self.org.slug}/subscribe/", {"plan": plan}, format="json")
        m = self.model
        if plan not in THREE or plan == m["plan"]:
            assert r.status_code == 400, (plan, r.status_code)
            assert snapshot(self.org) == before
        elif THREE.index(plan) > THREE.index(m["plan"]):
            assert r.status_code == 202, r.content
            m["requested"] = plan
        else:
            assert r.status_code == 200, r.content
            m["plan"], m["requested"] = plan, ""

    @precondition(lambda self: self.model["requested"])
    @rule()
    def staff_activates(self):
        r = self.admin.post("/admin/organizations/organization/",
                            {"action": "activate_requested_plan", "_selected_action": [self.org.pk]})
        assert r.status_code in (200, 302), r.status_code
        self.model["plan"], self.model["requested"] = self.model["requested"], ""

    @rule()
    def staff_activates_nothing_pending(self):
        """The action on an organization with no request leaves it alone."""
        if self.model["requested"]:
            return
        before = snapshot(self.org)
        self.admin.post("/admin/organizations/organization/",
                        {"action": "activate_requested_plan", "_selected_action": [self.org.pk]})
        assert snapshot(self.org) == before

    @invariant()
    def rules_hold(self):
        plan, requested, status, members, farmers = snapshot(self.org)
        assert (plan, requested) == (self.model["plan"], self.model["requested"]), (plan, requested, self.model)
        assert plan in THREE and requested in THREE + [""]
        assert (status == "pending_payment") == bool(requested)
        if requested:
            assert THREE.index(requested) > THREE.index(plan)
        assert (members, farmers) == (PLAN_LIMITS[plan]["members"], PLAN_LIMITS[plan]["farmers"])
        assert set(self.org.features) == set(features_for(plan))


class PlanFlowTest(TestCase):
    def test_l12_plan_rules_hold_for_random_sequences(self):
        throttle = mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True)
        sms = mock.patch("notifications.sms.send_sms")
        with throttle, sms:
            run_state_machine_as_test(PlanFlow, settings=settings(
                max_examples=20, stateful_step_count=15, deadline=None,
                suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))


# ── L13, L14: words people see ──

OLD_WORD = re.compile(r"\b(growth|prime)\b", re.IGNORECASE)


class UserFacingText(TestCase):
    def test_l13_plan_labels_and_public_list(self):
        for label in Organization.Plan.labels:
            self.assertIsNone(OLD_WORD.search(label), label)
        plans = self.client.get("/api/v1/public/plans/").json()
        self.assertEqual([p["plan"] for p in plans], THREE)
        self.assertIsNone(OLD_WORD.search(json.dumps(plans)))

    def test_l13_backend_messages(self):
        """Every string in the app code, except the merge module and the map of old names."""
        backend = BACKEND
        found = []
        for path in backend.rglob("*.py"):
            rel = path.relative_to(backend).as_posix()
            if rel.startswith(".") or "/site-packages/" in rel:  # a local virtualenv is not app code
                continue
            if "/migrations/" in rel or "/test" in rel or rel.startswith("test") or rel.endswith("tests.py") \
                    or rel == "organizations/plan_merge.py":
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if OLD_WORD.search(line) and "LEGACY_PLANS = " not in line:
                    found.append(f"{rel}:{n}: {line.strip()}")
        self.assertEqual(found, [])

    def test_l13_l14_translations_and_pages(self):
        folder = i18n_dir()
        if folder is None:
            self.skipTest("frontend is not next to the backend here")
        langs = {lang: json.loads((folder / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("en", "lg", "sw")}
        self.assertEqual(set(langs["en"]), set(langs["lg"]))
        self.assertEqual(set(langs["en"]), set(langs["sw"]))
        for lang, table in langs.items():
            for key, value in table.items():
                self.assertIsNone(OLD_WORD.search(key), f"{lang}: {key}")
                self.assertIsNone(OLD_WORD.search(value), f"{lang}: {key} = {value}")
            for plan in THREE:
                self.assertTrue(table.get(f"org.plan_{plan}"), f"{lang}: no name for {plan}")
                self.assertTrue(table.get(f"ws.plan_d.{plan}"), f"{lang}: no description for {plan}")
        src = folder.parent
        for path in itertools.chain(src.rglob("*.jsx"), src.rglob("*.js")):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"[\"'`](growth|prime)[\"'`]", text, re.IGNORECASE), path.name)


class PlanScenarios(TestCase):
    """Fixed checks that keep the random tests honest."""

    def test_growth_and_prime_orgs_land_on_premium_with_bigger_caps(self):
        g = Organization.objects.create(name="G", plan="growth", max_members=15, max_farmers=500)
        p = Organization.objects.create(name="P", plan="prime", max_members=50, max_farmers=5000)
        raised = Organization.objects.create(name="R", plan="growth", max_members=80, max_farmers=9000)
        merge_org_plans(Organization)
        for org in (g, p):
            self.assertEqual(snapshot(org), ("premium", "", "active", 50, 5000))
        self.assertEqual(snapshot(raised), ("premium", "", "active", 80, 9000))

    def test_growth_asking_for_prime_is_done_but_starter_asking_for_growth_still_waits(self):
        done = Organization.objects.create(name="D", plan="growth", requested_plan="prime", plan_status="pending_payment")
        waits = Organization.objects.create(name="W", plan="starter", requested_plan="growth", plan_status="pending_payment")
        big = Organization.objects.create(name="B", plan="prime", requested_plan="enterprise", plan_status="pending_payment")
        merge_org_plans(Organization)
        self.assertEqual(snapshot(done)[:3], ("premium", "", "active"))
        self.assertEqual(snapshot(waits)[:3], ("starter", "premium", "pending_payment"))
        self.assertEqual(snapshot(big)[:3], ("premium", "enterprise", "pending_payment"))

    def test_premium_takes_the_growth_price(self):
        PlanPrice.objects.all().delete()
        PlanPrice.objects.create(plan="growth", monthly_ugx=350_000, yearly_ugx=3_500_000, trial_days=14)
        PlanPrice.objects.create(plan="prime", monthly_ugx=3_500_000, yearly_ugx=35_000_000)
        merge_plan_prices(PlanPrice)
        row = PlanPrice.objects.get(plan="premium")
        self.assertEqual((row.monthly_ugx, row.yearly_ugx, row.trial_days), (350_000, 3_500_000, 14))
        self.assertFalse(PlanPrice.objects.filter(plan__in=["growth", "prime"]).exists())

    def test_migrated_database_shows_premium_at_the_growth_price(self):
        """The migrations really ran on the test database: seeded prices were merged."""
        self.assertEqual(sorted(PlanPrice.objects.values_list("plan", flat=True)), sorted(THREE))
        row = PlanPrice.objects.get(plan="premium")
        self.assertEqual((row.monthly_ugx, row.yearly_ugx), (350_000, 3_500_000))

    def test_premium_unlocks_selling_and_featuring(self):
        org = Organization(name="X")
        org.apply_plan_limits("premium")
        for feature in ("marketplace_selling", "projects_create", "analytics", "exports", "featured_products"):
            self.assertTrue(org.has_feature(feature), feature)
        self.assertFalse(org.has_feature("trace_branding"))

    def test_downgrade_from_pending_clears_the_request(self):
        owner = person()
        c = client(owner)
        with mock.patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True), \
                mock.patch("notifications.sms.send_sms"):
            slug = c.post("/api/v1/org/", {"name": "Gulu Growers", "org_type": "cooperative"}, format="json").data["slug"]
            org = Organization.objects.get(slug=slug)
            org.apply_plan_limits("premium")
            org.save()
            self.assertEqual(c.post(f"/api/v1/org/{slug}/subscribe/", {"plan": "enterprise"}, format="json").status_code, 202)
            self.assertEqual(c.post(f"/api/v1/org/{slug}/subscribe/", {"plan": "starter"}, format="json").status_code, 200)
        self.assertEqual(snapshot(org), ("starter", "", "active", 3, 50))

    def test_the_migration_files_run_the_merge(self):
        """The test database starts with no organizations, so run each migration's own data step on real rows."""
        from importlib import import_module

        from django.apps import apps as live_apps
        from django.db import connection, migrations

        g = Organization.objects.create(name="Old Growth Coop", plan="growth", max_members=15, max_farmers=500)
        PlanPrice.objects.update_or_create(plan="growth", defaults={"monthly_ugx": 111, "yearly_ugx": 222})
        PlanPrice.objects.filter(plan="premium").delete()
        for name in ("organizations.migrations.0005_three_plans", "public_site.migrations.0003_three_plan_prices"):
            steps = [op for op in import_module(name).Migration.operations if isinstance(op, migrations.RunPython)]
            self.assertEqual(len(steps), 1, f"{name} has no data step")
            steps[0].code(live_apps, connection.schema_editor())
        self.assertEqual(snapshot(g), ("premium", "", "active", 50, 5000))
        row = PlanPrice.objects.get(plan="premium")
        self.assertEqual((row.monthly_ugx, row.yearly_ugx), (111, 222))
        self.assertFalse(PlanPrice.objects.filter(plan="growth").exists())
