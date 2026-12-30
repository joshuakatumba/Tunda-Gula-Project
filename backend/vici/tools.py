"""
Read-only lookups Vici can run inside one organization.

Every tool is scoped to the caller's organization and carries the roles allowed
to use it, mirroring the workspace endpoints (payouts are finance-only, farmer
phone numbers only for field staff). Vici never writes data.
"""

from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone

from organizations.models import CollectionRecord, Outgrower, Shipment
from organizations.permissions import ADMIN_ROLES, ALL_ROLES, FIELD_ROLES, FINANCE_ROLES

MONEY_ROLES = FINANCE_ROLES | ADMIN_ROLES


def _lim(value, default=10, cap=25):
    try:
        return max(1, min(int(value or default), cap))
    except (TypeError, ValueError):
        return default


def _farmer_filter(qs, text, field="outgrower__"):
    text = (text or "").strip()
    if not text:
        return qs
    return qs.filter(Q(**{f"{field}full_name__icontains": text}) | Q(**{f"{field}phone__icontains": text}))


# ── tool implementations ────────────────────────────────────────────────────

def workspace_overview(org, role, _args):
    since = timezone.now() - timedelta(days=30)
    farmers = org.outgrowers.filter(is_active=True)
    pending = org.collections.filter(payout_status=CollectionRecord.PayoutStatus.PENDING)
    recent = org.collections.filter(collected_at__gte=since)
    data = {
        "organization": org.name,
        "district": org.district,
        "plan": org.plan,
        "farmers": farmers.count(),
        "women_farmers": farmers.filter(gender=Outgrower.Gender.FEMALE).count(),
        "collection_centres": org.centres.count(),
        "open_batches": org.batches.filter(is_closed=False).count(),
        "kg_collected_last_30_days": recent.aggregate(t=Sum("weight_kg"))["t"] or 0,
        "purchases_last_30_days": recent.count(),
        "unpaid_purchases": pending.count(),
        "open_procurement_orders": org.procurement_orders.filter(status="open").count(),
        "shipments_in_transit": org.shipments.filter(status=Shipment.Status.IN_TRANSIT).count(),
        "active_projects": org.projects.filter(status="active").count(),
    }
    if role in MONEY_ROLES:
        data["unpaid_amount_ugx"] = pending.aggregate(t=Sum("net_payable"))["t"] or 0
        data["paid_last_30_days_ugx"] = (
            org.collections.filter(paid_at__gte=since).aggregate(t=Sum("net_payable"))["t"] or 0
        )
    return data


def find_farmers(org, role, args):
    qs = org.outgrowers.filter(is_active=True)
    q = (args.get("query") or "").strip()
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(village__icontains=q))
    if args.get("district"):
        qs = qs.filter(district__icontains=args["district"])
    if args.get("crop"):
        qs = qs.filter(primary_crop__icontains=args["crop"])
    total = qs.count()
    qs = qs.annotate(kg=Sum("collections__weight_kg"), deliveries=Count("collections")).order_by("full_name")
    rows = []
    for f in qs[: _lim(args.get("limit"))]:
        row = {
            "id": f.id, "name": f.full_name, "district": f.district, "village": f.village,
            "crop": f.primary_crop, "acres": float(f.acreage), "gender": f.gender,
            "kg_delivered": f.kg or 0, "deliveries": f.deliveries,
        }
        if role in FIELD_ROLES:
            row["phone"] = f.phone
        rows.append(row)
    return {"total_matches": total, "farmers": rows, "open_in_app": "scm/farmers"}


def list_purchases(org, role, args):
    qs = org.collections.select_related("outgrower", "centre", "batch")
    qs = _farmer_filter(qs, args.get("farmer"))
    if args.get("crop"):
        qs = qs.filter(crop_name__icontains=args["crop"])
    if args.get("payout_status") in {"pending", "paid"}:
        qs = qs.filter(payout_status=args["payout_status"])
    days = args.get("days")
    if days:
        qs = qs.filter(collected_at__gte=timezone.now() - timedelta(days=_lim(days, 30, 366)))
    totals = qs.aggregate(kg=Sum("weight_kg"), net=Sum("net_payable"), n=Count("id"))
    show_money = role in MONEY_ROLES
    rows = []
    for c in qs.order_by("-collected_at")[: _lim(args.get("limit"))]:
        row = {
            "date": c.collected_at.date().isoformat(), "farmer": c.outgrower.full_name,
            "crop": c.crop_name, "grade": c.grade, "kg": c.weight_kg, "centre": c.centre.name,
            "batch": c.batch.batch_code if c.batch_id else None, "payout_status": c.payout_status,
        }
        if show_money:
            row.update(price_per_kg=c.price_per_kg, net_payable_ugx=c.net_payable)
        rows.append(row)
    summary = {"count": totals["n"], "total_kg": totals["kg"] or 0}
    if show_money:
        summary["total_net_payable_ugx"] = totals["net"] or 0
    return {"summary": summary, "purchases": rows, "open_in_app": "scm/collections"}


def get_batch(org, role, args):
    code = (args.get("batch_code") or "").strip()
    qs = org.batches.select_related("centre")
    batch = qs.filter(batch_code__iexact=code).first() or qs.filter(batch_code__icontains=code).first() if code else None
    if not batch:
        recent = [{"code": b.batch_code, "crop": b.crop_name, "kg": b.total_kg} for b in qs.order_by("-created_at")[:5]]
        return {"found": False, "recent_batches": recent}
    return {
        "found": True, "code": batch.batch_code, "crop": batch.crop_name, "grade": batch.grade,
        "total_kg": batch.total_kg, "remaining_kg": batch.remaining_kg, "closed": batch.is_closed,
        "centre": batch.centre.name if batch.centre_id else None,
        "created": batch.created_at.date().isoformat(),
        "farmers": batch.collections.values("outgrower").distinct().count(),
        "timeline": [
            {"date": e.created_at.date().isoformat(), "kind": e.kind, "summary": e.summary}
            for e in batch.events.order_by("created_at")[:20]
        ],
        "shipments": [
            {"to": s.destination, "status": s.status, "transporter": s.transporter.company_or_driver}
            for s in batch.shipments.select_related("transporter")[:5]
        ],
        "public_trace_page": f"/trace/{batch.batch_code}",
        "open_in_app": f"trace/batches?open={batch.id}",
    }


def list_shipments(org, role, args):
    qs = org.shipments.select_related("transporter", "batch").order_by("-created_at")
    if args.get("status"):
        qs = qs.filter(status=args["status"])
    stalled_before = timezone.now() - timedelta(days=3)
    rows = [
        {
            "from": s.origin, "to": s.destination, "status": s.status,
            "transporter": s.transporter.company_or_driver, "plate": s.transporter.plate_number,
            "batch": s.batch.batch_code if s.batch_id else None,
            "dispatched": s.dispatched_at.date().isoformat() if s.dispatched_at else None,
            "delivered": s.delivered_at.date().isoformat() if s.delivered_at else None,
            "stalled": s.status == Shipment.Status.IN_TRANSIT and bool(s.dispatched_at) and s.dispatched_at < stalled_before,
        }
        for s in qs[: _lim(args.get("limit"))]
    ]
    return {"shipments": rows, "open_in_app": "trace/shipments"}


def list_procurement_orders(org, role, args):
    qs = org.procurement_orders.select_related("centre")
    status = args.get("status") or "open"
    if status != "all":
        qs = qs.filter(status=status)
    qs = qs.annotate(done_kg=Sum("collections__weight_kg"))
    rows = [
        {
            "crop": p.crop_name, "target_kg": p.target_kg, "fulfilled_kg": p.done_kg or 0,
            "price_per_kg": p.price_per_kg, "deadline": p.deadline.isoformat(), "status": p.status,
            "centre": p.centre.name if p.centre_id else None,
        }
        for p in qs[: _lim(args.get("limit"))]
    ]
    return {"orders": rows, "open_in_app": "scm/procurement"}


def payout_summary(org, role, args):
    pending = org.collections.filter(payout_status=CollectionRecord.PayoutStatus.PENDING)
    by_farmer = (
        pending.values("outgrower__full_name")
        .annotate(owed=Sum("net_payable"), kg=Sum("weight_kg"))
        .order_by("-owed")[: _lim(args.get("limit"))]
    )
    return {
        "unpaid_total_ugx": pending.aggregate(t=Sum("net_payable"))["t"] or 0,
        "unpaid_purchases": pending.count(),
        "largest_unpaid_balances": [
            {"farmer": r["outgrower__full_name"], "owed_ugx": r["owed"], "kg": r["kg"]} for r in by_farmer
        ],
        "recent_payout_runs": [
            {"date": r.created_at.date().isoformat(), "method": r.payment_method,
             "farmers_paid": r.record_count, "total_ugx": r.total_amount}
            for r in org.payout_runs.all()[:5]
        ],
        "open_in_app": "scm/payouts",
    }


def input_credit(org, role, args):
    qs = org.input_distributions.filter(on_credit=True, credit_balance__gt=0)
    qs = _farmer_filter(qs, args.get("farmer"))
    rows = (
        qs.values("outgrower__full_name")
        .annotate(balance=Sum("credit_balance"), items=Count("id"))
        .order_by("-balance")[: _lim(args.get("limit"))]
    )
    return {
        "outstanding_total_ugx": qs.aggregate(t=Sum("credit_balance"))["t"] or 0,
        "farmers": [{"farmer": r["outgrower__full_name"], "balance_ugx": r["balance"], "items": r["items"]} for r in rows],
        "open_in_app": "scm/input-credit",
    }


def list_projects(org, role, args):
    rows = [
        {
            "title": p.title, "partner": p.donor_or_partner, "status": p.status,
            "start": p.start_date.isoformat(), "end": p.end_date.isoformat() if p.end_date else None,
            "target_farmers": p.target_farmers, "enrolled_farmers": p.participants.count(),
            "trained": p.participants.filter(trained=True).count(),
            "open_in_app": f"projects/{p.id}",
        }
        for p in org.projects.all()[: _lim(args.get("limit"))]
    ]
    return {"projects": rows}


def my_stock(org, role, args):
    """What the organization offers on the marketplace and how much is left."""
    from listings.models import Listing

    qs = Listing.objects.filter(organization=org, is_active=True)
    rows = [
        {"product": l.name, "quantity": l.quantity, "unit": l.unit, "price_per_unit_ugx": l.price,
         "out_of_stock": l.quantity == 0}
        for l in qs.order_by("quantity", "name")[: _lim(args.get("limit"), 15)]
    ]
    return {"products": qs.count(), "out_of_stock": qs.filter(quantity=0).count(), "rows": rows,
            "open_in_app": "marketplace/products"}


def quote_requests(org, role, args):
    """Buyers asking this organization for a price. Never the buyer's contacts."""
    from trade.models import QuotationRequest

    qs = QuotationRequest.objects.filter(seller_org=org)
    open_qs = qs.filter(status=QuotationRequest.Status.OPEN)
    rows = [
        {"product": q.product_name, "quantity": q.quantity, "unit": q.unit, "asked_on": q.created_at.date().isoformat(),
         "status": q.status}
        for q in (qs if args.get("all") else open_qs).order_by("-created_at")[: _lim(args.get("limit"))]
    ]
    return {"waiting_for_a_price": open_qs.count(), "rows": rows, "open_in_app": "marketplace/quotations"}


def market_orders(org, role, args):
    """Marketplace orders for this organization's products, newest first."""
    from orders.models import Order

    qs = Order.objects.filter(listing__organization=org)
    if args.get("status"):
        qs = qs.filter(status=args["status"])
    counts = {r["status"]: r["n"] for r in qs.order_by().values("status").annotate(n=Count("id"))}
    rows = []
    for o in qs.order_by("-id")[: _lim(args.get("limit"))]:
        row = {"product": o.item_name, "quantity": o.quantity, "unit": o.unit, "status": o.status}
        if role in MONEY_ROLES:
            row["price_per_unit_ugx"] = o.price_per_unit
        rows.append(row)
    return {"by_status": counts, "rows": rows, "open_in_app": "marketplace/orders"}


# ── definitions sent to the model ───────────────────────────────────────────

def _schema(props=None, required=()):
    return {"type": "object", "properties": props or {}, "required": list(required), "additionalProperties": False}


LIMIT = {"type": "integer", "description": "Maximum rows to return (1-25)."}

TOOLS = [
    {
        "name": "workspace_overview",
        "description": "Headline figures for the user's organization: farmers, collection centres, open batches, kg bought in the last 30 days, unpaid purchases, open procurement orders, shipments in transit and active projects. Use it first for general questions about how the organization is doing.",
        "input_schema": _schema(),
        "roles": ALL_ROLES, "run": workspace_overview,
    },
    {
        "name": "find_farmers",
        "description": "Search the organization's registered farmers (outgrowers) by name, phone or village, optionally filtered by district or crop. Returns each farmer's crop, acreage and total kg delivered.",
        "input_schema": _schema({
            "query": {"type": "string", "description": "Part of a name, phone number or village."},
            "district": {"type": "string"}, "crop": {"type": "string"}, "limit": LIMIT,
        }),
        "roles": ALL_ROLES, "run": find_farmers,
    },
    {
        "name": "list_purchases",
        "description": "Produce bought from farmers (collection records), newest first, with totals. Filter by farmer name or phone, crop, payout status and number of past days.",
        "input_schema": _schema({
            "farmer": {"type": "string"}, "crop": {"type": "string"},
            "payout_status": {"type": "string", "enum": ["pending", "paid"]},
            "days": {"type": "integer", "description": "Only purchases from the last N days."},
            "limit": LIMIT,
        }),
        "roles": ALL_ROLES, "run": list_purchases,
    },
    {
        "name": "get_batch",
        "description": "Trace one batch by its code (for example TG-AB12CD): crop, weights, contributing farmers, its timeline and shipments. Without a match it lists recent batches.",
        "input_schema": _schema({"batch_code": {"type": "string"}}, ["batch_code"]),
        "roles": ALL_ROLES, "run": get_batch,
    },
    {
        "name": "list_shipments",
        "description": "Shipments of produce with transporter, route, dates and whether a shipment has been in transit more than three days.",
        "input_schema": _schema({
            "status": {"type": "string", "enum": [s.value for s in Shipment.Status]}, "limit": LIMIT,
        }),
        "roles": ALL_ROLES, "run": list_shipments,
    },
    {
        "name": "list_procurement_orders",
        "description": "Procurement targets (buy N kg of a crop at a set price before a deadline) and how much has been fulfilled.",
        "input_schema": _schema({
            "status": {"type": "string", "enum": ["open", "closed", "cancelled", "all"]}, "limit": LIMIT,
        }),
        "roles": ALL_ROLES, "run": list_procurement_orders,
    },
    {
        "name": "payout_summary",
        "description": "Money owed to farmers: total unpaid, the largest unpaid balances by farmer, and recent payout runs.",
        "input_schema": _schema({"limit": LIMIT}),
        "roles": MONEY_ROLES, "run": payout_summary,
    },
    {
        "name": "input_credit",
        "description": "Farm inputs given to farmers on credit that are not yet recovered, by farmer.",
        "input_schema": _schema({"farmer": {"type": "string"}, "limit": LIMIT}),
        "roles": FIELD_ROLES | FINANCE_ROLES, "run": input_credit,
    },
    {
        "name": "list_projects",
        "description": "The organization's programmes and donor projects with enrolment and training progress.",
        "input_schema": _schema({"limit": LIMIT}),
        "roles": ALL_ROLES, "run": list_projects,
    },
]

from .insight_tools import TOOLS as INSIGHT_TOOLS  # noqa: E402  where and when to sell (3.4)

TOOLS += [
    {
        "name": "my_stock",
        "description": "The organization's products on the marketplace: quantity left, unit, price, and which are out of stock.",
        "input_schema": _schema({"limit": LIMIT}),
        "roles": ALL_ROLES, "run": my_stock,
    },
    {
        "name": "quote_requests",
        "description": "Buyers' requests for a price (quotation requests) sent to the organization. By default only those still waiting for a price.",
        "input_schema": _schema({"all": {"type": "boolean", "description": "Include answered and closed requests."},
                                 "limit": LIMIT}),
        "roles": ALL_ROLES, "run": quote_requests,
    },
    {
        "name": "market_orders",
        "description": "Marketplace orders for the organization's products, with counts by status.",
        "input_schema": _schema({"status": {"type": "string", "enum": ["placed", "accepted", "out_for_delivery",
                                                                         "delivered", "reserved", "cancelled"]},
                                 "limit": LIMIT}),
        "roles": ALL_ROLES, "run": market_orders,
    },
]
TOOLS += INSIGHT_TOOLS

BY_NAME = {t["name"]: t for t in TOOLS}


def tools_for(role):
    """Tool definitions this role may use, in a fixed order (keeps the prompt cache stable)."""
    return [
        {"name": t["name"], "description": t["description"], "input_schema": t["input_schema"], "strict": True}
        for t in TOOLS if role in t["roles"]
    ]


def run_tool(name, args, org, role):
    tool = BY_NAME.get(name)
    if tool is None:
        raise LookupError(f"Unknown tool {name}.")
    if role not in tool["roles"]:
        raise PermissionError("Your role in this organization cannot see this information.")
    return tool["run"](org, role, args or {})
