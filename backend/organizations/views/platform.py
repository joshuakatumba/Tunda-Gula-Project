"""
The platform owners' read-only look at organizations — /api/v1/platform/orgs/…

Rule R6: these views only read. They accept GET alone, so any write method gets 405.
Rule R7: every look inside one organization writes exactly one line in that
organization's own audit log, which its owners and managers can read.
The list of organizations is a directory, not a look inside, so it writes nothing.
"""

from datetime import timedelta

from django.db.models import Count, F, Max, Q, Sum
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import IsPlatformAdmin
from listings.models import Listing
from orders.models import Order
from regions.filters import by_place
from ..models import AuditEvent, CollectionRecord, Organization
from ..permissions import record_audit

ADMIN_LOOK = "admin.viewed"


def _org_row(org):
    return {
        "slug": org.slug,
        "name": org.name,
        "org_type": org.org_type,
        "district": org.district,
        "region": org.region,
        "plan": org.plan,
        "plan_status": org.plan_status,
        "is_verified": org.is_verified,
        "members": org.n_members,
        "farmers": org.n_farmers,
        "created_at": org.created_at,
    }


def _with_counts(qs):
    return qs.annotate(
        n_members=Count("memberships", filter=Q(memberships__is_active=True), distinct=True),
        n_farmers=Count("outgrowers", filter=Q(outgrowers__is_active=True), distinct=True),
    )


BUSY = 10  # changes in the last 30 days for an organization to count as busy


def _glance(orgs):
    """Each organization at a glance, totals only: sales, payouts to farmers and how active it is."""
    ids = [o.pk for o in orgs]
    since = timezone.now() - timedelta(days=30)
    sales = dict(Order.objects.filter(seller_organization_id__in=ids).exclude(status=Order.Status.CANCELLED)
                 .values("seller_organization_id").annotate(v=Sum(F("quantity") * F("price_per_unit")))
                 .values_list("seller_organization_id", "v").order_by())
    paid = dict(CollectionRecord.objects.filter(organization_id__in=ids,
                                                payout_status=CollectionRecord.PayoutStatus.PAID)
                .values("organization_id").annotate(v=Sum("net_payable"))
                .values_list("organization_id", "v").order_by())
    recent = dict(AuditEvent.objects.filter(organization_id__in=ids, created_at__gte=since)
                  .exclude(action__startswith="admin.").values("organization_id").annotate(n=Count("id"))
                  .values_list("organization_id", "n").order_by())
    last = dict(AuditEvent.objects.filter(organization_id__in=ids).exclude(action__startswith="admin.")
                .values("organization_id").annotate(t=Max("created_at"))
                .values_list("organization_id", "t").order_by())
    rows = []
    for o in orgs:
        n = recent.get(o.pk, 0)
        rows.append({**_org_row(o), "sales": sales.get(o.pk) or 0, "payouts": paid.get(o.pk) or 0,
                     "changes_30d": n, "last_active": last.get(o.pk),
                     "activity": "busy" if n >= BUSY else "some" if n else "quiet"})
    return rows


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def org_list(request):
    qs = _with_counts(Organization.objects.all()).order_by("name")
    q = (request.query_params.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(district__icontains=q))
    qs = by_place(qs, request.query_params)
    return Response(_glance(list(qs[:500])))


def _order_summary(qs):
    agg = qs.aggregate(n=Count("id"), value=Sum(F("quantity") * F("price_per_unit")))
    return {"count": agg["n"] or 0, "value": agg["value"] or 0}


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def org_overview(request, org_slug):
    org = get_object_or_404(_with_counts(Organization.objects.all()), slug=org_slug)
    collections = CollectionRecord.objects.filter(organization=org).aggregate(
        n=Count("id"), kg=Sum("weight_kg"), value=Sum("gross_amount"))
    data = {
        **_org_row(org),
        "team": [
            {"name": m.user.name, "role": m.role}
            for m in org.memberships.filter(is_active=True).select_related("user").order_by("role", "user__name")
        ],
        "collections": {"count": collections["n"] or 0, "kg": collections["kg"] or 0,
                        "value": collections["value"] or 0},
        "sales": _order_summary(Order.objects.filter(seller_organization=org).exclude(status=Order.Status.CANCELLED)),
        "payouts": CollectionRecord.objects.filter(organization=org, payout_status=CollectionRecord.PayoutStatus.PAID)
        .aggregate(v=Sum("net_payable"))["v"] or 0,
        "purchases": _order_summary(Order.objects.filter(organization=org)),
        "products": Listing.objects.filter(organization=org, is_active=True).count(),
        "recent_activity": [
            {"action": e.action, "summary": e.summary, "at": e.created_at}
            for e in AuditEvent.objects.filter(organization=org).exclude(action=ADMIN_LOOK)[:20]
        ],
    }
    record_audit(request, org, ADMIN_LOOK, org, "TundaGula admin looked at the workspace overview")
    return Response(data)
