"""
Moving from four plans (Starter, Growth, Prime, Enterprise) to three (Starter, Premium, Enterprise).

Growth and Prime both become Premium, which has every feature and the larger limit of each, so
nobody loses anything. The functions take model classes as arguments so the data migrations can
pass their historical models and the tests can pass the real ones. Running them twice changes
nothing the second time.

Limits are passed in, not read from PLAN_LIMITS, so the migration keeps doing the same thing
if the limits are changed later.
"""

OLD_TO_NEW = {"starter": "starter", "growth": "premium", "prime": "premium", "enterprise": "enterprise"}

# Members and farmers each plan allowed when this migration was written.
MEMBER_FARMER_LIMITS = {
    "starter": {"members": 3, "farmers": 50},
    "premium": {"members": 50, "farmers": 5000},
    "enterprise": {"members": 500, "farmers": 100000},
}

OLD_PLANS = ("growth", "prime")

# Used when no Growth price row exists: the Growth price seeded in public_site 0002.
FALLBACK_PREMIUM_PRICE = {"monthly_ugx": 350_000, "yearly_ugx": 3_500_000}


def new_plan(name):
    return OLD_TO_NEW.get(name, name)


def merge_org_plans(Organization, limits=MEMBER_FARMER_LIMITS, order=("starter", "premium", "enterprise")):
    """Move every organization off Growth and Prime, and make sure its member and farmer caps are
    at least what its plan allows. Caps staff raised by hand are never lowered."""
    changed = 0
    for org in Organization.objects.all().order_by("pk"):
        before = (org.plan, org.requested_plan, org.plan_status, org.max_members, org.max_farmers)
        org.plan = new_plan(org.plan)
        if org.requested_plan:
            org.requested_plan = new_plan(org.requested_plan)
            # A Growth organization that asked for Prime already has it now: nothing left to pay for.
            if org.requested_plan in order and org.plan in order and \
                    order.index(org.requested_plan) <= order.index(org.plan):
                org.requested_plan = ""
                if org.plan_status == "pending_payment":
                    org.plan_status = "active"
        cap = limits.get(org.plan)
        if cap:
            org.max_members = max(org.max_members, cap["members"])
            org.max_farmers = max(org.max_farmers, cap["farmers"])
        if (org.plan, org.requested_plan, org.plan_status, org.max_members, org.max_farmers) != before:
            org.save(update_fields=["plan", "requested_plan", "plan_status", "max_members", "max_farmers"])
            changed += 1
    return changed


def merge_plan_prices(PlanPrice):
    """Leave one price row per plan. Premium keeps the Growth row's price (or Prime's, when Growth
    has none); an existing Premium row is never overwritten."""
    rows = {p.plan: p for p in PlanPrice.objects.filter(plan__in=("premium",) + OLD_PLANS)}
    if "premium" not in rows:
        source = rows.get("growth") or rows.get("prime")
        if source:
            PlanPrice.objects.create(plan="premium", monthly_ugx=source.monthly_ugx,
                                     yearly_ugx=source.yearly_ugx, trial_days=source.trial_days)
        elif PlanPrice.objects.exists():  # prices are in use but Premium has none: show the Growth seed price
            PlanPrice.objects.create(plan="premium", **FALLBACK_PREMIUM_PRICE)
    PlanPrice.objects.filter(plan__in=OLD_PLANS).delete()
