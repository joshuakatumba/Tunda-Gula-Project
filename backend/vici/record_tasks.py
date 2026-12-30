"""
Say it, and Vici does it: a record spoken or typed to Vici becomes a card with one Save button.

    "Leero nkungudde ennyaanya 20"  ->  card "Harvest: 20 kg of Tomatoes, today."  ->  Save  ->  stock +20

The path, in order:
  1. record_parser.task() reads the words (any of English, Luganda, Runyankore, Kiswahili; numbers in
     words; today / yesterday / the day before). No model is asked and no AI question is counted.
  2. When the words are not a plain record, Claude (or the small brain) may still call prepare_record
     (actions.py), which builds the same card from the fields it read.
  3. Only the person's tap on Save writes, through spoken_records.save(): stock through move_stock, money
     to FarmIncome / FarmExpense. Undo is offered for 10 seconds (spoken_records.undo).
  4. After saving, one next step from real data: buyers asking for that crop, else the usual next step.

Rules
  R1  Nothing is written while a card is prepared. Only POST /vici/records/save/ (the Save tap) writes.
  R2  Plan and role gate exactly as spoken records: the organization needs "voice_records" (Premium or
      Enterprise) and the member a money role (owner, manager, clerk, accountant); stock changes also need a
      stock role (owner, manager, clerk) for that product.
  R3  Stock only changes through inventory.services.move_stock, so it never goes below zero.
  R4  A record is never dated in the future, nor more than a year back.
  R5  Undo reverses exactly: the same quantity in the other direction as a "count corrected" line, and the
      money line deleted; only by the person who saved it, within a minute, and only once.
  R6  A question ("how much did we sell?"), a purchase from a farmer ("200 kg from Sarah") and a plan
      ("buy 500 kg by March") never become a record card.
  R7  The next step after saving counts real rows (open buyer requests for that crop); nothing is estimated.
"""

import logging
from datetime import date, timedelta
from types import SimpleNamespace

from django.utils import timezone

from . import nudges, record_parser, spoken_records

log = logging.getLogger(__name__)

KINDS = ("sale", "expense", "harvest", "loss", "stock")
CATEGORIES = ("seeds", "fertilizer", "labor", "transport", "other")
FIELDS = ("kind", "amount", "quantity", "unit", "unit_differs", "product", "listing", "category", "date", "future",
          "missing", "summary")


def _tuples(rows):
    return [(p["id"], p["name"], p["unit"]) for p in rows]


def card(record, rows):
    """The action the app shows: one line, Save and Change. `rows` are the products to choose from."""
    return {"kind": "record", "what": "record", "record": {k: record.get(k) for k in FIELDS},
            "products": rows[:100], "rows": [["record", record["summary"]]]}


def from_chat(messages, org, membership, user):
    """
    The answer for a message that is a record, or None to let the model answer.
    {"reply": "", "code": "record", "action": card} or, when the plan or role does not allow it,
    {"reply": "", "code": "record_plan" | "record_role"}. The app words the code in the person's language.
    """
    last = messages[-1]
    why = spoken_records.refusal(org, membership)
    rows = [] if why else spoken_records.product_rows(user, org)
    today = timezone.localdate()
    for text in dict.fromkeys(t for t in (last.get("content"), last.get("english")) if t):
        record = record_parser.task(text, today, _tuples(rows))
        if record:
            break
    else:
        return None
    if why:
        code = "record_plan" if why.get("code") == "plan_feature_required" else "record_role"
        return {"reply": "", "code": code, "tools_used": [], "action": None}
    return {"reply": "", "code": "record", "tools_used": [], "action": card(record, rows)}


def prepare_record(org, role, args):
    """Claude's way to the same card, from the fields it read. Raises actions.NotReady with what to ask."""
    from .actions import NotReady

    why = spoken_records.refusal(org, SimpleNamespace(role=role))
    if why:
        raise NotReady(why["detail"])
    kind = args.get("kind")
    if kind not in KINDS:
        raise NotReady("Ask what happened: a sale, an expense, a harvest, a loss or stock added.")
    numbers = {}
    for key, most in (("quantity", spoken_records.MAX_QUANTITY), ("amount", spoken_records.MAX_INCOME)):
        value = args.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= most:
            raise NotReady(f"{key} must be a whole number bigger than zero.")
        numbers[key] = value
    today = timezone.localdate()
    day = today
    if args.get("date"):
        try:
            day = date.fromisoformat(str(args["date"]))
        except ValueError:
            raise NotReady("Give the date as YYYY-MM-DD.") from None
        if day > today:
            raise NotReady("That day has not come yet. A record is for something that already happened.")
        if day < today - timedelta(days=spoken_records.DAYS_BACK):
            raise NotReady("Ask for a day in the last year.")

    rows = spoken_records.product_rows(None, org)
    said = " ".join(str(args.get("product") or "").split())[:120]
    name, listing, unit = said, None, ""
    if said:
        exact = next((p for p in rows if p["name"].casefold() == said.casefold()), None)
        if exact:
            name, listing, unit = exact["name"], exact["id"], exact["unit"]
        else:
            found, pid, found_unit, _ = record_parser.find_product(record_parser.normalize(said), _tuples(rows))
            name, listing, unit = found or said, pid, found_unit
    category = args.get("category") if args.get("category") in CATEGORIES else "other"
    record = {"kind": kind, "amount": numbers.get("amount"), "quantity": numbers.get("quantity"), "unit": unit,
              "unit_differs": False, "product": name, "listing": listing,
              "category": category if kind == "expense" else "", "date": day.isoformat(), "future": False}
    record["summary"] = record_parser.describe(record, today)
    record["missing"] = record_parser.needs(record)
    return card(record, rows)


def next_after(org, membership, kind, listing_id):
    """
    One next step after a record is saved. After stock comes in: buyers with open requests for that crop,
    counted now. Otherwise the usual next step. None when there is nothing worth saying.
    """
    if org is None:
        return None
    if listing_id and kind in ("harvest", "stock"):
        try:
            from listings.models import Listing
            from market_data import insights
            from regions.districts import REGION_LABELS

            listing = Listing.objects.filter(pk=listing_id).first()
            crop = insights.crop_name(listing.name) if listing else None
            if crop and insights.has_access(None, org):
                groups = insights.buyers_waiting(insights.Owner(None, org), crop)["groups"]
                if groups:
                    g = groups[0]
                    return {"key": "vici.next_buyers", "ask": "vici.ask_buyers", "ask_params": {"crop": g["crop"]},
                            "params": {"count": g["buyers"], "crop": g["crop"],
                                       "region": REGION_LABELS.get(g["region"], "") or "Uganda"},
                            "topic": "buyers_waiting"}
        except Exception:  # a next step must never cost the person their saved record
            log.exception("Vici: no next step after a record")
    return nudges.next_step(org, membership) if membership else None
