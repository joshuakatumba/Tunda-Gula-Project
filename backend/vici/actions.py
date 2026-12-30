"""
Work Vici can prepare: a purchase, a farmer, a buying target, a collection centre, a farm record.

Nothing here saves. Each function checks the details with the same serializer
the workspace uses and returns an action the app shows as a card. Only when the
person confirms does their own browser send it to the normal endpoint, so roles,
plan limits, the audit log and farmer SMS all work as if they had typed it.
"""

from datetime import date

from django.utils import timezone
from rest_framework.exceptions import APIException

from billing.limits import check_org
from config.features import financing_enabled
from organizations.models import CollectionRecord, Organization
from organizations.permissions import ADMIN_ROLES, ALL_ROLES, FIELD_ROLES
from organizations.serializers import (
    CollectionCentreSerializer, CollectionRecordSerializer, OutgrowerSerializer, ProcurementOrderSerializer,
)

PAGES = [
    "dashboard", "messages", "marketplace/products", "marketplace/orders", "marketplace/quotations",
    "marketplace/requests", "marketplace/analytics", "marketplace/insights", "scm/farmers", "scm/collections", "scm/procurement", "scm/payouts",
    "scm/centres", "scm/customers", "scm/transporters", "scm/inspections", "scm/inputs", "scm/input-credit", "scm/map",
    "trace/batches", "trace/shipments", "finance/applications", "finance/financiers", "projects", "services/mine",
    "services/directory", "reports", "settings/general", "settings/team", "settings/billing",
]
if not financing_enabled():
    PAGES = [p for p in PAGES if not p.startswith("finance/")]


class NotReady(Exception):
    """The details are incomplete or wrong. The message tells Vici what to ask."""


def _errors(serializer):
    return "; ".join(f"{field}: {' '.join(map(str, problems if isinstance(problems, list) else [problems]))}"
                     for field, problems in serializer.errors.items())


def _validated(serializer):
    if not serializer.is_valid():
        raise NotReady(f"These details were not accepted. {_errors(serializer)}")
    return serializer


def _room(org, metric):
    try:
        check_org(Organization.objects.get(pk=org.pk), metric)
    except APIException as exc:
        raise NotReady(str(exc.detail.get("detail", "The plan limit is reached."))) from exc


def _one(rows, label, what, wanted):
    """The single match, or a message listing the choices."""
    rows = list(rows[:6])
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise NotReady(f"No {what} matches '{wanted}'. Ask for the name again, or offer to register it.")
    exact = [r for r in rows if label(r).casefold() == wanted.casefold()]
    if len(exact) == 1:
        return exact[0]
    raise NotReady(f"Several match '{wanted}': {', '.join(label(r) for r in rows)}. Ask which one.")


def _farmer(org, wanted):
    wanted = " ".join(str(wanted).split())
    active = org.outgrowers.filter(is_active=True)
    digits = "".join(c for c in wanted if c.isdigit())
    if len(digits) >= 9:
        return _one(active.filter(phone__endswith=digits[-9:]), lambda f: f.full_name, "farmer", wanted)
    rows = active
    for word in wanted.split():
        rows = rows.filter(full_name__icontains=word)
    return _one(rows.order_by("full_name"), lambda f: f"{f.full_name} ({f.village or f.district})", "farmer", wanted)


def _centre(org, wanted):
    centres = org.centres.order_by("name")
    if wanted:
        return _one(centres.filter(name__icontains=str(wanted).strip()), lambda c: c.name, "collection centre", wanted)
    if centres.count() == 1:
        return centres.first()
    names = ", ".join(centres.values_list("name", flat=True)[:10])
    raise NotReady(f"Ask which collection centre: {names}." if names else "There is no collection centre yet. Offer to add one.")


def _category(org, crop):
    last = CollectionRecord.objects.filter(organization=org, crop_name__iexact=crop).values_list("category", flat=True).first()
    return last or "Cereals"


def open_page(org, role, args):
    if args.get("page") not in PAGES:
        raise NotReady("That page does not exist.")
    return {"kind": "open", "to": args["page"]}


def prepare_purchase(org, role, args):
    farmer, centre = _farmer(org, args["farmer"]), _centre(org, args.get("centre"))
    crop = " ".join(str(args["crop"]).split())
    data = {
        "centre": centre.pk, "outgrower": farmer.pk, "crop_name": crop[:1].upper() + crop[1:],
        "category": _category(org, crop), "grade": args.get("grade") or "A",
        "weight_kg": args["weight_kg"], "price_per_kg": args["price_per_kg"], "advance_deducted": args.get("advance") or 0,
    }
    _validated(CollectionRecordSerializer(data=data, context={"org": org}))
    total = data["weight_kg"] * data["price_per_kg"] - data["advance_deducted"]
    return {
        "kind": "create", "what": "purchase", "endpoint": "collections/", "payload": data, "page": "scm/collections",
        "rows": [["farmer", farmer.full_name], ["crop", data["crop_name"]], ["grade", data["grade"]],
                 ["weight", f"{data['weight_kg']:,} kg"], ["price", f"UGX {data['price_per_kg']:,} / kg"],
                 *([["advance", f"UGX {data['advance_deducted']:,}"]] if data["advance_deducted"] else []),
                 ["centre", centre.name], ["to_pay", f"UGX {total:,}"]],
    }


def prepare_farmer(org, role, args):
    _room(org, "farmers")
    data = {
        "full_name": args["full_name"], "phone": args["phone"], "village": args.get("village") or "",
        "district": args.get("district") or org.district, "primary_crop": args.get("crop") or "",
        "gender": args.get("gender") or "", "acreage": args.get("acres") or 1, "consent_given": False,
    }
    data = {k: v for k, v in data.items() if v != ""}
    clean = _validated(OutgrowerSerializer(data=data, context={"org": org})).validated_data
    return {
        "kind": "create", "what": "farmer", "endpoint": "outgrowers/", "payload": data, "page": "scm/farmers",
        "rows": [["farmer", clean["full_name"]], ["phone", clean["phone"]],
                 *([["village", data["village"]]] if data.get("village") else []), ["district", data["district"]],
                 *([["crop", data["primary_crop"]]] if data.get("primary_crop") else []), ["acres", str(data["acreage"])]],
    }


def prepare_buying_target(org, role, args):
    try:
        deadline = date.fromisoformat(str(args["deadline"]))
    except ValueError:
        raise NotReady("Ask for the deadline as a date.") from None
    if deadline < timezone.localdate():
        raise NotReady("The deadline is in the past. Ask for a later date.")
    crop = " ".join(str(args["crop"]).split())
    data = {
        "crop_name": crop[:1].upper() + crop[1:], "category": _category(org, crop), "target_kg": args["target_kg"],
        "price_per_kg": args["price_per_kg"], "deadline": deadline.isoformat(),
    }
    rows = [["crop", data["crop_name"]], ["weight", f"{data['target_kg']:,} kg"],
            ["price", f"UGX {data['price_per_kg']:,} / kg"], ["deadline", data["deadline"]]]
    if args.get("centre"):
        centre = _centre(org, args["centre"])
        data["centre"] = centre.pk
        rows.append(["centre", centre.name])
    _validated(ProcurementOrderSerializer(data=data, context={"org": org}))
    return {"kind": "create", "what": "target", "endpoint": "procurement/", "payload": data, "page": "scm/procurement", "rows": rows}


def prepare_centre(org, role, args):
    _room(org, "centres")
    data = {"name": args["name"], "district": args.get("district") or org.district}
    _validated(CollectionCentreSerializer(data=data, context={"org": org}))
    return {"kind": "create", "what": "centre", "endpoint": "centres/", "payload": data, "page": "scm/centres",
            "rows": [["centre", data["name"]], ["district", data["district"]]]}


def prepare_record(org, role, args):
    from .record_tasks import prepare_record as prepare

    return prepare(org, role, args)


def _schema(props, required):
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TEXT, WHOLE = {"type": "string"}, {"type": "integer"}

ACTIONS = [
    {
        "name": "open_page",
        "description": "Open a page of the workspace on the user's screen. Use it when they ask to see, open or go to something.",
        "input_schema": _schema({"page": {"type": "string", "enum": PAGES}}, ["page"]),
        "roles": ALL_ROLES, "run": open_page,
    },
    {
        "name": "prepare_purchase",
        "description": "Prepare a purchase of produce from a registered farmer, for the user to confirm. Call it as soon as farmer, crop, weight and price are known; ask only for what is missing. Never guess a weight or price.",
        "input_schema": _schema({
            "farmer": {"type": "string", "description": "Name or phone number as the user gave it."}, "crop": TEXT,
            "weight_kg": WHOLE, "price_per_kg": {"type": "integer", "description": "Uganda shillings per kilogram."},
            "grade": {"type": "string", "enum": ["A", "B", "C"]},
            "centre": {"type": "string", "description": "Collection centre, if the user named one."},
            "advance": {"type": "integer", "description": "Shillings to deduct for an advance, if the user said so."},
        }, ["farmer", "crop", "weight_kg", "price_per_kg"]),
        "roles": FIELD_ROLES, "run": prepare_purchase,
    },
    {
        "name": "prepare_farmer",
        "description": "Prepare the registration of a new farmer, for the user to confirm. Needs the full name and phone number.",
        "input_schema": _schema({
            "full_name": TEXT, "phone": TEXT, "village": TEXT, "district": TEXT, "crop": TEXT,
            "acres": {"type": "number"}, "gender": {"type": "string", "enum": ["female", "male"]},
        }, ["full_name", "phone"]),
        "roles": FIELD_ROLES, "run": prepare_farmer,
    },
    {
        "name": "prepare_buying_target",
        "description": "Prepare a buying target: buy so many kilograms of a crop at a price before a date, for the user to confirm.",
        "input_schema": _schema({
            "crop": TEXT, "target_kg": WHOLE, "price_per_kg": WHOLE,
            "deadline": {"type": "string", "description": "YYYY-MM-DD"}, "centre": TEXT,
        }, ["crop", "target_kg", "price_per_kg", "deadline"]),
        "roles": ADMIN_ROLES, "run": prepare_buying_target,
    },
    {
        "name": "prepare_centre",
        "description": "Prepare a new collection centre, for the user to confirm.",
        "input_schema": _schema({"name": TEXT, "district": TEXT}, ["name"]),
        "roles": ADMIN_ROLES, "run": prepare_centre,
    },
    {
        "name": "prepare_record",
        "description": "Prepare a farm record for the user to save with one tap: a sale, an expense, a harvest, a loss, or stock added to a product. Use it when the user says what happened, in any language, e.g. 'Leero nkungudde ennyaanya 20' (harvest, Tomatoes, 20). Not for buying from a registered farmer (prepare_purchase). Give only what was said; never guess a number or a date in the future.",
        "input_schema": _schema({
            "kind": {"type": "string", "enum": ["sale", "expense", "harvest", "loss", "stock"]},
            "product": {"type": "string", "description": "The product or crop in English, e.g. Tomatoes."},
            "quantity": {"type": "integer", "description": "How many, in the product's unit."},
            "amount": {"type": "integer", "description": "Uganda shillings, for a sale or an expense."},
            "date": {"type": "string", "description": "YYYY-MM-DD; leave out for today."},
            "category": {"type": "string", "enum": ["seeds", "fertilizer", "labor", "transport", "other"]},
        }, ["kind"]),
        "roles": frozenset({"owner", "manager", "clerk", "accountant"}), "run": prepare_record,
    },
]

BY_NAME = {a["name"]: a for a in ACTIONS}


def prepare(name, args, org, role):
    """The action for the app to show. Raises NotReady with what to ask the user."""
    action = BY_NAME[name]
    if role not in action["roles"]:
        raise PermissionError("Your role in this organization cannot do this.")
    missing = [f for f in action["input_schema"]["required"] if args.get(f) in (None, "")]
    if missing:
        raise NotReady(f"Ask for: {', '.join(missing)}.")
    try:
        return action["run"](org, role, args)
    except (TypeError, ValueError) as exc:  # a small model may send "200 kg" for a number
        raise NotReady("Weights and prices must be whole numbers.") from exc
