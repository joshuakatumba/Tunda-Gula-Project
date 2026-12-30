"""
The platform owners' read-only look at organizations — /api/v1/platform/orgs/…

Rule R6: these views only read. They accept GET alone, so any write method gets 405.
Rule R7: every look inside one organization writes exactly one line in that
organization's own audit log, which its owners and managers can read.
The list of organizations is a directory, not a look inside, so it writes nothing.
"""

from django.db.models import Count, F, Q, Sum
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


@api_view(["GET"])
@permission_classes([IsPlatformAdmin])
def org_list(request):
    qs = _with_counts(Organization.objects.all()).order_by("name")
    q = (request.query_params.get("q") or "").strip()[:80]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(district__icontains=q))
    qs = by_place(qs, request.query_params)
    return Response([_org_row(o) for o in qs[:500]])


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
        "sales": _order_summary(Order.objects.filter(seller_organization=org)),
        "purchases": _order_summary(Order.objects.filter(organization=org)),
        "products": Listing.objects.filter(organization=org, is_active=True).count(),
        "recent_activity": [
            {"action": e.action, "summary": e.summary, "at": e.created_at}
            for e in AuditEvent.objects.filter(organization=org).exclude(action=ADMIN_LOOK)[:20]
        ],
    }
    record_audit(request, org, ADMIN_LOOK, org, "TundaGula admin looked at the workspace overview")
    return Response(data)
