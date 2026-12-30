"""
Speak, and the records update themselves (Premium).

    1. The app records speech and sends it to /vici/transcribe/ (Sunbird; counts as voice use).
    2. draft() reads the text with record_parser: no paid model, nothing saved.
    3. The person sees a confirm card, can change any field, and taps Save.
    4. save() writes the record in English: money to FarmIncome / FarmExpense, stock through move_stock.
    5. For a short while after, undo() takes it back: a stock line is answered by an opposite
       "count corrected" line (stock lines are never deleted), a money line is deleted.

The same card appears inside Vici: a message that reads as a record (record_parser.task) becomes
this card at once, without asking a model (see record_tasks.py).

Who may use it
    A cooperative: its plan has "voice_records" (Premium or Enterprise). Money: owner, manager, clerk,
    accountant. Stock: whoever may move that product's stock (inventory.services.can_move_stock).
    A farmer on their own: a seller account on Pro.
"""

from datetime import timedelta

from django.core import signing
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from billing.limits import account_plan
from inventory.models import StockMovement
from inventory.services import Direction, Reason, can_move_stock, move_stock
from listings.models import FarmExpense, FarmIncome, Listing

from . import record_parser

FEATURE = "voice_records"
MONEY_ROLES = frozenset({"owner", "manager", "clerk", "accountant"})
# "stock" is stock added without saying it was a harvest ("add 50 kg to stock"): a count correction upwards.
STOCK_KINDS = {"harvest": (Direction.IN, Reason.HARVEST), "loss": (Direction.OUT, Reason.LOSS),
               "stock": (Direction.IN, Reason.ADJUSTMENT)}
MAX_EXPENSE = 2_000_000_000  # FarmExpense.amount is a 32-bit number
MAX_INCOME = 100_000_000_000
MAX_QUANTITY = 10_000_000
DAYS_BACK = 366
# The app offers undo for 10 seconds; the server keeps it open a little longer for a slow network.
UNDO_SECONDS = 60
UNDO_SALT = "vici.records.undo"


def refusal(org, membership=None):
    """Why this person cannot use spoken records here, as the error the app shows, or None."""
    if org is not None:
        if not org.has_feature(FEATURE):
            return {"detail": "Spoken records are part of the Premium plan. Ask your owner to upgrade.",
                    "code": "plan_feature_required", "feature": FEATURE, "scope": "organization"}
        if membership is None or membership.role not in MONEY_ROLES:
            return {"detail": "Your role in this organization cannot add records.", "code": "role"}
    return None


def personal_refusal(user):
    if getattr(user, "role", None) != "seller":
        return {"detail": "Spoken records are for farmers and organizations.", "code": "role"}
    if account_plan(user) != "pro":
        return {"detail": "Spoken records are part of Pro. Ask for Pro to use them.",
                "code": "plan_feature_required", "feature": FEATURE, "scope": "account"}
    return None


def check(user, org, membership):
    why = refusal(org, membership) if org is not None else personal_refusal(user)
    if why:
        raise PermissionDenied(why)


def products(user, org):
    """The products a record can be about: the organization's, or the farmer's own."""
    qs = Listing.objects.filter(organization=org) if org is not None else \
        Listing.objects.filter(seller=user, organization__isnull=True)
    return qs.order_by("-is_active", "name")


def product_rows(user, org):
    return [{"id": p.pk, "name": p.name, "unit": p.unit, "stock_left": p.quantity, "is_active": p.is_active}
            for p in products(user, org)[:200]]


def draft(text, user, org):
    """What the card shows first. Nothing is saved."""
    rows = product_rows(user, org)
    record = record_parser.parse(text, timezone.localdate(), [(p["id"], p["name"], p["unit"]) for p in rows])
    return {"record": record, "products": rows}


def _date(value):
    today = timezone.localdate()
    if value > today:
        raise ValidationError({"date": "That day has not come yet."})
    if value < today - timedelta(days=DAYS_BACK):
        raise ValidationError({"date": "Choose a day in the last year."})
    return value


def _note(day):
    today = timezone.localdate()
    return "Recorded by voice" if day == today else f"Recorded by voice, for {day.strftime('%-d %b %Y')}"


def save(user, org, membership, data):
    """
    Write one confirmed record. data comes from the card (already checked by the serializer):
    kind, amount, quantity, listing, product, category, date. Returns what was written.
    """
    check(user, org, membership)
    kind, amount, quantity = data["kind"], data.get("amount"), data.get("quantity")
    day = _date(data.get("date") or timezone.localdate())
    product = (data.get("product") or "").strip()[:120]
    listing = None
    if data.get("listing"):
        listing = products(user, org).filter(pk=data["listing"]).first()
        if listing is None:
            raise ValidationError({"listing": "Choose one of your products."})
        product = listing.name

    if kind in ("sale", "expense") and not amount:
        raise ValidationError({"amount": "Say or type how much money."})
    if kind in STOCK_KINDS and not (quantity and listing):
        raise ValidationError({"quantity": "Choose the product and how many."})
    if kind == "expense" and amount > MAX_EXPENSE:
        raise ValidationError({"amount": "That amount is too big. Check the number."})
    moves_stock = listing is not None and bool(quantity) and kind in ("sale", *STOCK_KINDS)
    if moves_stock and not can_move_stock(user, listing):
        raise PermissionDenied("Only the owner of this product can change its stock.")

    out = {"kind": kind, "stock": None, "income": None, "expense": None}
    line = None
    with transaction.atomic():
        if moves_stock:
            direction, reason = STOCK_KINDS.get(kind, (Direction.OUT, Reason.SALE))
            line = move_stock(listing, direction=direction, reason=reason, quantity=quantity, by=user, note=_note(day))
            out["stock"] = {"product": listing.name, "unit": listing.unit, "change": quantity if direction == Direction.IN
                            else -quantity, "stock_left": line.balance_after}
        if kind == "sale":
            income = FarmIncome.objects.create(
                seller=user, organization=org, listing=listing, crop_name=product, quantity=quantity or None,
                unit=(listing.unit if listing else (data.get("unit") or ""))[:20], amount=amount, date=day,
                note=_note(day), spoken=True)
            out["income"] = {"id": income.pk, "amount": income.amount}
        elif kind == "expense":
            expense = FarmExpense.objects.create(
                seller=user, organization=org, crop_name=product or "General", category=data.get("category") or "other",
                amount=amount, date=day, note=_note(day), spoken=True)
            out["expense"] = {"id": expense.pk, "amount": expense.amount}
    out["summary"] = record_parser.describe({**data, "product": product, "date": day,
                                              "unit": listing.unit if listing else data.get("unit", "")},
                                             timezone.localdate())
    out["undo"] = signing.dumps({"u": user.pk, "o": org.pk if org else None, "line": line.pk if line else None,
                                 "income": (out["income"] or {}).get("id"), "expense": (out["expense"] or {}).get("id")},
                                salt=UNDO_SALT)
    out["undo_seconds"] = 10
    return out


def undo(user, org, membership, token):
    """
    Take back a record saved moments ago, exactly: the same quantity back through move_stock (a "count
    corrected" line in the other direction) and the money line deleted. Only the person who saved it, in
    the same place, within UNDO_SECONDS, and only once.
    """
    try:
        data = signing.loads(token, salt=UNDO_SALT, max_age=UNDO_SECONDS)
    except signing.SignatureExpired:
        raise ValidationError({"detail": "It is too late to undo. Change the record on its page.", "code": "undo_late"})
    except signing.BadSignature:
        raise ValidationError({"detail": "This cannot be undone.", "code": "undo_bad"})
    if data.get("u") != user.pk or data.get("o") != (org.pk if org else None):
        raise PermissionDenied("Only the person who saved this record can undo it.")
    check(user, org, membership)
    out = {"stock": None, "income": False, "expense": False}
    with transaction.atomic():
        if data.get("line"):
            line = StockMovement.objects.select_related("listing").filter(pk=data["line"]).first()
            if line is None:
                raise ValidationError({"detail": "This cannot be undone.", "code": "undo_bad"})
            Listing.objects.select_for_update().get(pk=line.listing_id)  # one undo at a time per product
            note = f"Undo of line {line.pk}"
            if StockMovement.objects.filter(listing_id=line.listing_id, note=note).exists():
                raise ValidationError({"detail": "This was already undone.", "code": "undo_done"})
            if not can_move_stock(user, line.listing):
                raise PermissionDenied("Only the owner of this product can change its stock.")
            back = Direction.OUT if line.direction == Direction.IN else Direction.IN
            reverse = move_stock(line.listing, direction=back, reason=Reason.ADJUSTMENT, quantity=line.quantity, by=user,
                                 note=note)
            out["stock"] = {"product": line.listing.name, "unit": line.listing.unit, "stock_left": reverse.balance_after}
        if data.get("income"):
            out["income"] = FarmIncome.objects.filter(pk=data["income"], seller=user, spoken=True).delete()[0] > 0
        if data.get("expense"):
            out["expense"] = FarmExpense.objects.filter(pk=data["expense"], seller=user, spoken=True).delete()[0] > 0
        if not out["stock"] and not out["income"] and not out["expense"]:
            raise ValidationError({"detail": "This was already undone.", "code": "undo_done"})
    return out


def org_book(org):
    """Money the organization has recorded: totals and the latest lines, for the workspace."""
    incomes = FarmIncome.objects.filter(organization=org)
    expenses = FarmExpense.objects.filter(organization=org)
    lines = [{"type": "income", "id": i.pk, "date": i.date, "what": i.crop_name, "amount": i.amount,
              "quantity": i.quantity, "unit": i.unit, "by": i.seller.name if i.seller_id else ""}
             for i in incomes.select_related("seller")[:15]]
    lines += [{"type": "expense", "id": e.pk, "date": e.date, "what": e.crop_name, "category": e.category,
               "amount": e.amount, "by": e.seller.name if e.seller_id else ""}
              for e in expenses.select_related("seller")[:15]]
    lines.sort(key=lambda r: r["date"], reverse=True)
    income = incomes.aggregate(t=Sum("amount"))["t"] or 0
    spent = expenses.aggregate(t=Sum("amount"))["t"] or 0
    return {"income": income, "expenses": spent, "net": income - spent, "lines": lines[:15]}
