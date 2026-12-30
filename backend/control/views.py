"""
The admin's control room — /api/v1/control/…  (the platform owners' one admin account only)

  GET  business/?months=12          sign-ups, active users, transactions, money moved, fees: by month and region
  GET  product/?start=&end=         features used most and least, where people give up, searches that found nothing
  GET  sections/                    each section as a platform-wide overview: totals only
  GET  audit/?action=&q=            the platform audit log, newest first
  POST accounts/<id>/action/        {"action": "warn|suspend|reactivate|ban|unban", "reason": "…"}
  POST orgs/<slug>/verify/          {"verified": true|false, "reason": "…"}

Totals only: nothing here names a farmer or shows one organization's records.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import IsPlatformAdmin
from activity.models import Event
from activity.views import events_between, parse_range, summarize
from listings.models import Listing
from orders.models import Order
from organizations.models import (
    CollectionRecord, FinancingApplication, Organization, Project, ProjectParticipation, TraceableBatch,
)
from organizations.models.extra import BatchEvent, ProjectActivity
from payments.models import Payment, Payout
from regions.districts import REGIONS
from trade.models import CartItem, QuotationRequest

from .models import AdminAction
from .services import act_on_account, set_org_verified

KAMPALA = ZoneInfo("Africa/Kampala")
NO_REGION = "none"
FEATURES_SHOWN = 10
STALE_CART_DAYS = 3


def _today():
    return timezone.localtime(timezone.now(), KAMPALA).date()


def _month_start(d, back=0):
    y, m = d.year, d.month - back
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def _at(d):
    return datetime.combine(d, time.min, tzinfo=KAMPALA)


def _real_people():
    return User.objects.exclude(role="admin").exclude(is_staff=True).exclude(is_superuser=True)


def _series(qs, field, value=None, region_field="region"):
    """{"total": {"YYYY-MM": n}, "by_region": {region: {"YYYY-MM": n}}} for a queryset."""
    region = F(region_field) if isinstance(region_field, str) else region_field
    rows = (qs.annotate(m=TruncMonth(field, tzinfo=KAMPALA), r=region)
            .values("m", "r").annotate(v=value if value is not None else Count("id")).order_by())
    total, by_region = defaultdict(int), defaultdict(lambda: defaultdict(int))
    for row in rows:
        key = row["m"].astimezone(KAMPALA).strftime("%Y-%m") if row["m"] else ""
        if not key:
            continue
        v = row["v"] or 0
        total[key] += v
        by_region[row["r"] or NO_REGION][key] += v
    return {"total": dict(total), "by_region": {r: dict(v) for r, v in by_region.items()}}


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def business(request):
    try:
        n = max(1, min(int(request.query_params.get("months") or 12), 36))
    except ValueError:
        n = 12
    today = _today()
    since = _at(_month_start(today, n - 1))
    months = [_month_start(today, i).strftime("%Y-%m") for i in range(n - 1, -1, -1)]

    orders = Order.objects.filter(placed_at__gte=since).exclude(status=Order.Status.CANCELLED)
    order_region = Coalesce("listing__region", "seller__region")
    paid = Payment.objects.filter(created_at__gte=since, status__in=[Payment.Status.HELD, Payment.Status.RELEASED])
    fees = Payout.objects.filter(created_at__gte=since).exclude(status=Payout.Status.FAILED)

    metrics = {
        "signups": _series(_real_people().filter(date_joined__gte=since), "date_joined"),
        "active_users": _series(
            Event.objects.filter(created_at__gte=since, user__isnull=False), "created_at",
            value=Count("user", distinct=True), region_field="user__region"),
        "transactions": _series(orders, "placed_at", region_field=order_region),
        "money_moved": _series(paid, "created_at", value=Sum("amount"),
                               region_field=Coalesce("order__listing__region", "order__seller__region")),
        "fees_earned": _series(fees, "created_at", value=Sum("commission_amount"),
                               region_field=Coalesce("order__listing__region", "order__seller__region")),
    }
    return Response({
        "months": months,
        "regions": [*REGIONS, NO_REGION],
        "metrics": metrics,
        "totals": {k: sum(v["total"].values()) for k, v in metrics.items() if k != "active_users"},
        "fee_rate_note": "5%",
    })


def _people(rows):
    return {f"u{u}" if u else f"v{v}" for u, v in rows if u or v}


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def product(request):
    start, end = parse_range(request.query_params)
    since, until = _at(start), _at(end + timedelta(days=1))
    events = events_between(start, end).order_by()

    used = list(events.filter(kind__in=[Event.Kind.PAGE, Event.Kind.FEATURE]).values("kind", "name")
                .annotate(count=Count("id")).order_by("-count", "name"))

    def who(kind):
        return _people(events.filter(kind=kind).values_list("user_id", "visitor_id").distinct())

    viewed, carted = who(Event.Kind.VIEW), who(Event.Kind.CART_ADD)
    asked, bought = who(Event.Kind.QUOTE_REQUEST), who(Event.Kind.PURCHASE)

    requests = QuotationRequest.objects.filter(created_at__gte=since, created_at__lt=until)
    n_requests = requests.count()
    answered = requests.filter(quotations__isnull=False).distinct().count()
    accepted = requests.filter(status=QuotationRequest.Status.ACCEPTED).count()
    stale = CartItem.objects.filter(added_at__lt=timezone.now() - timedelta(days=STALE_CART_DAYS))

    shown = events.filter(kind=Event.Kind.REC_SHOWN).count()
    tapped = events.filter(kind=Event.Kind.REC_TAP).count()
    summary = summarize(start, end)
    return Response({
        "start": start.isoformat(),
        "end": end.isoformat(),
        "most_used": used[:FEATURES_SHOWN],
        "least_used": list(reversed(used[-FEATURES_SHOWN:])) if len(used) > FEATURES_SHOWN else [],
        "funnel": {
            "viewed": len(viewed),
            "added_to_cart": len(carted),
            "asked_for_quote": len(asked),
            "bought": len(bought),
            "cart_never_asked": len(carted - asked),
            "asked_never_bought": len(asked - bought),
        },
        "quotes": {
            "requests": n_requests,
            "answered": answered,
            "accepted": accepted,
            "never_answered": n_requests - answered,
            "answered_not_accepted": max(0, answered - accepted),
        },
        "stale_carts": {"items": stale.count(), "people": stale.values("user").distinct().count(),
                        "days": STALE_CART_DAYS},
        "recommendations": {"shown": shown, "tapped": tapped,
                            "tap_share": round(tapped / shown, 3) if shown else 0},
        "searches": summary["totals"]["search"],
        "no_result_count": summary["no_result_count"],
        "no_result_share": summary["no_result_share"],
        "no_result_searches": summary["no_result_searches"][:10],
    })


def _compare(now_qs, before_qs, region_field):
    """This month and last month, in all and per region, with the change in percent."""
    def per_region(qs):
        return {r or NO_REGION: n for r, n in qs.values_list(region_field).annotate(n=Count("id")).order_by()}
    a, b = per_region(now_qs), per_region(before_qs)
    rows = []
    for region in REGIONS:
        now_n, before_n = a.get(region, 0), b.get(region, 0)
        rows.append({"region": region, "now": now_n, "before": before_n,
                     "change": round((now_n - before_n) * 100 / before_n) if before_n else None})
    movers = [r for r in rows if r["change"] is not None and r["change"] != 0]
    mover = max(movers, key=lambda r: (abs(r["change"]), r["before"])) if movers else None
    return {"now": sum(a.values()), "before": sum(b.values()), "by_region": rows, "mover": mover}


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def sections(request):
    today = _today()
    this_m, last_m = _at(_month_start(today)), _at(_month_start(today, 1))
    month_ago = timezone.now() - timedelta(days=30)

    def months(qs, field):
        return (qs.filter(**{f"{field}__gte": this_m}),
                qs.filter(**{f"{field}__gte": last_m, f"{field}__lt": this_m}))

    col_now, col_before = months(CollectionRecord.objects.all(), "collected_at")
    supply = _compare(col_now, col_before, "organization__region")
    supply.update({
        "active_chains": CollectionRecord.objects.filter(collected_at__gte=month_ago)
        .values("organization").distinct().count(),
        "kg_now": col_now.aggregate(t=Sum("weight_kg"))["t"] or 0,
        "paid_to_farmers_now": col_now.filter(payout_status=CollectionRecord.PayoutStatus.PAID)
        .aggregate(t=Sum("net_payable"))["t"] or 0,
    })

    b_now, b_before = months(TraceableBatch.objects.all(), "created_at")
    trace = _compare(b_now, b_before, "organization__region")
    trace_pages = Event.objects.filter(kind=Event.Kind.PAGE, name__startswith="/trace")
    trace.update({
        "batch_events_now": BatchEvent.objects.filter(created_at__gte=this_m).count(),
        "lookups_now": trace_pages.filter(created_at__gte=this_m).count(),
        "lookups_before": trace_pages.filter(created_at__gte=last_m, created_at__lt=this_m).count(),
    })

    q_now, q_before = months(QuotationRequest.objects.all(), "created_at")
    market = _compare(q_now, q_before, "listing__region")
    o_now, o_before = months(Order.objects.exclude(status=Order.Status.CANCELLED), "placed_at")
    market.update({
        "listings_on_sale": Listing.objects.filter(is_active=True, quantity__gt=0).count(),
        "orders_now": o_now.count(),
        "orders_before": o_before.count(),
        "order_value_now": o_now.aggregate(t=Sum(F("quantity") * F("price_per_unit")))["t"] or 0,
    })

    f_now, f_before = months(FinancingApplication.objects.all(), "created_at")
    finance = _compare(f_now, f_before, "organization__region")
    open_apps = FinancingApplication.objects.filter(status__in=[FinancingApplication.Status.SUBMITTED,
                                                                FinancingApplication.Status.UNDER_REVIEW])
    approved = FinancingApplication.objects.filter(status=FinancingApplication.Status.APPROVED)
    finance.update({
        "open": open_apps.count(),
        "open_amount": open_apps.aggregate(t=Sum("requested_amount"))["t"] or 0,
        "approved_now": approved.filter(decided_at__gte=this_m).count(),
        "approved_amount_now": approved.filter(decided_at__gte=this_m).aggregate(t=Sum("requested_amount"))["t"] or 0,
    })

    a_now, a_before = months(ProjectActivity.objects.all(), "created_at")
    projects = _compare(a_now, a_before, "project__organization__region")
    active = Project.objects.filter(status="active")
    projects.update({
        "active": active.count(),
        "farmers": ProjectParticipation.objects.filter(project__in=active).values("outgrower").distinct().count(),
        "new_now": Project.objects.filter(created_at__gte=this_m).count(),
    })

    return Response({"month": this_m.strftime("%Y-%m"), "supply": supply, "traceability": trace,
                     "marketplace": market, "financing": finance, "projects": projects})


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def audit(request):
    qs = AdminAction.objects.all()
    action = request.query_params.get("action")
    if action in AdminAction.Action.values:
        qs = qs.filter(action=action)
    q = (request.query_params.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(target_label__icontains=q) | Q(reason__icontains=q) | Q(actor_name__icontains=q))
    return Response([{
        "id": a.pk, "at": a.created_at, "who": a.actor_name, "action": a.action,
        "target": a.target_label, "kind": "org" if a.target_org_id else "dispute" if a.dispute_id else "account",
        "reason": a.reason,
    } for a in qs[:200]])


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def account_action(request, pk):
    user = get_object_or_404(User, pk=pk)
    standing = act_on_account(request.user, user, request.data.get("action"), request.data.get("reason"))
    return Response({"id": user.pk, "is_active": user.is_active, "standing": standing.status,
                     "warnings": standing.warnings})


@api_view(["POST"])
@permission_classes([IsPlatformAdmin])
def org_verify(request, org_slug):
    org = get_object_or_404(Organization, slug=org_slug)
    raw = request.data.get("verified")
    verified = raw is True or str(raw).lower() in ("1", "true", "yes")
    set_org_verified(request, org, verified, request.data.get("reason"))
    return Response({"slug": org.slug, "is_verified": org.is_verified})
