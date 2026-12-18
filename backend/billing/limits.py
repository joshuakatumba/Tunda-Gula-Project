"""
Every cap on the platform, and the one place that enforces them.

Organizations are capped by their plan (PLAN_LIMITS in organizations.models),
individual sellers and buyers by ACCOUNT_LIMITS below. Platform staff have no
plan, but their use of AI counts toward PLATFORM_DAILY like everyone's. A refused request always carries code "plan_limit", so the app can show
the upgrade screen instead of a bare error.
"""

import logging

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied

from .models import AccountPlan, UsageCounter

log = logging.getLogger(__name__)

# Things a person can have at one time.
ACCOUNT_LIMITS = {
    "seller": {
        "free": {"listings": 5, "harvest_plans": 2, "open_requests": 2},
        "pro": {"listings": 100, "harvest_plans": 50, "open_requests": 20},
    },
    "buyer": {
        "free": {"open_requests": 3},
        "pro": {"open_requests": 50},
    },
}

# Characters sent to a translation engine per day. Cached translations are free.
TRANSLATE_DAILY = {"free": 40_000, "pro": 400_000}
TRANSLATE_DAILY_ANONYMOUS = 300_000  # shared by every visitor who is not signed in
VOICE_DAILY = {"free": 20, "pro": 300}  # voice requests made outside an organization


class PlanLimitReached(PermissionDenied):
    def __init__(self, **detail):
        self.detail = detail  # set directly: DRF would turn the numbers into text


class PlatformLimitReached(APIException):
    """The whole platform has used today's AI allowance (PLATFORM_DAILY). Upgrading does not help."""

    status_code = 503

    def __init__(self):
        self.detail = {"detail": "Vici has reached today's limit. Try again tomorrow.", "code": "platform_limit"}


def plan_limit(metric, limit, plan, scope="account"):
    return PlanLimitReached(
        detail=f"You have reached your plan's limit ({limit:,}). Upgrade to continue.",
        code="plan_limit", metric=metric, limit=limit, plan=plan, scope=scope,
    )


def account_plan(user):
    row = AccountPlan.objects.filter(user=user).first()
    if not row or row.plan != AccountPlan.Plan.PRO:
        return "free"
    return "pro" if row.paid_until is None or row.paid_until >= timezone.localdate() else "free"


def account_limits(user):
    return ACCOUNT_LIMITS.get(user.role, {}).get(account_plan(user), {})


def _count(user, metric):
    from listings.models import Listing, PreHarvestPlan
    from trade.models import BuyerRequest

    if metric == "listings":
        return Listing.objects.filter(seller=user, organization__isnull=True, is_active=True).count()
    if metric == "harvest_plans":
        return PreHarvestPlan.objects.filter(seller=user, is_active=True).count()
    return BuyerRequest.objects.filter(buyer=user, buyer_org__isnull=True, status=BuyerRequest.Status.OPEN,
                                       deadline__gte=timezone.localdate()).count()


def account_usage(user):
    return {m: {"used": _count(user, m), "limit": limit} for m, limit in account_limits(user).items()}


def check_account(user, metric):
    """Refuse when this person already has as many as their plan allows. Call inside a transaction."""
    if user.is_staff_member:
        return
    limit = account_limits(user).get(metric)
    if limit is None:
        return
    type(user).objects.select_for_update().get(pk=user.pk)  # two requests at once cannot both take the last slot
    if _count(user, metric) >= limit:
        raise plan_limit(metric, limit, account_plan(user))


ORG_METERED = ("ai_questions", "voice")


def org_count(org, metric):
    from listings.models import Listing
    from trade.models import BuyerRequest

    if metric == "members":
        return org.memberships.filter(is_active=True).count()
    if metric == "farmers":
        return org.outgrowers.filter(is_active=True).count()
    if metric == "centres":
        return org.centres.count()
    if metric == "products":
        return Listing.objects.filter(organization=org, is_active=True).count()
    if metric == "open_requests":
        return BuyerRequest.objects.filter(buyer_org=org, status=BuyerRequest.Status.OPEN,
                                           deadline__gte=timezone.localdate()).count()
    return used(f"org:{org.pk}", metric, month())


def org_limit(org, metric):
    from organizations.models import PLAN_LIMITS

    # Staff can raise these two for one organization in the admin.
    if metric == "members":
        return org.max_members
    if metric == "farmers":
        return org.max_farmers
    return PLAN_LIMITS[org.plan][metric]


def org_usage(org):
    from organizations.models import PLAN_LIMITS

    return {m: {"used": org_count(org, m), "limit": org_limit(org, m)} for m in PLAN_LIMITS[org.plan]}


def check_org(org, metric):
    limit = org_limit(org, metric)
    if transaction.get_connection().in_atomic_block:
        type(org).objects.select_for_update().get(pk=org.pk)
    if org_count(org, metric) >= limit:
        raise plan_limit(metric, limit, org.plan, "organization")


# ── metered use ─────────────────────────────────────────────────────────────

def month():
    return timezone.localdate().strftime("%Y-%m")


def today():
    return timezone.localdate().isoformat()


def used(owner, metric, period):
    return UsageCounter.objects.filter(owner=owner, metric=metric, period=period).values_list("count", flat=True).first() or 0


def take(owner, metric, period, limit, amount=1):
    """Count `amount` of use, or return False and count nothing when it would pass the limit."""
    UsageCounter.objects.get_or_create(owner=owner, metric=metric, period=period)
    return bool(UsageCounter.objects.filter(owner=owner, metric=metric, period=period, count__lte=limit - amount)
                .update(count=F("count") + amount))


def give_back(owner, metric, period, amount=1):
    """Undo take() when the work failed, so nobody pays for an error."""
    UsageCounter.objects.filter(owner=owner, metric=metric, period=period, count__gte=amount).update(count=F("count") - amount)


def take_platform(metric, amount=1):
    """Count toward the platform's daily ceiling, or return False when it is used up."""
    if take("platform", metric, today(), settings.PLATFORM_DAILY[metric], amount):
        return True
    log.error("Daily platform ceiling reached for %s", metric)
    return False


def take_org(org, metric):
    limit = org_limit(org, metric)
    if not take(f"org:{org.pk}", metric, month(), limit):
        raise plan_limit(metric, limit, org.plan, "organization")
    if not take_platform(metric):
        give_back(f"org:{org.pk}", metric, month())
        raise PlatformLimitReached()


def give_back_org(org, metric):
    give_back(f"org:{org.pk}", metric, month())
    give_back("platform", metric, today())


def take_voice(user):
    plan = account_plan(user)
    if not user.is_staff_member and not take(f"user:{user.pk}", "voice", today(), VOICE_DAILY[plan]):
        raise plan_limit("voice", VOICE_DAILY[plan], plan)
    if not take_platform("voice"):
        give_back(f"user:{user.pk}", "voice", today())
        raise PlatformLimitReached()


def give_back_voice(user):
    give_back(f"user:{user.pk}", "voice", today())
    give_back("platform", "voice", today())


def take_translation(user, characters):
    """False when today's translation allowance is used up; the page then stays in its original language."""
    owner, limit = "anon", TRANSLATE_DAILY_ANONYMOUS  # shared by every visitor
    if user and user.is_authenticated:
        owner, limit = f"user:{user.pk}", None if user.is_staff_member else TRANSLATE_DAILY[account_plan(user)]
    if limit is not None and not take(owner, "translate", today(), limit, characters):
        return False
    if take_platform("translate", characters):
        return True
    if limit is not None:
        give_back(owner, "translate", today(), characters)
    return False
