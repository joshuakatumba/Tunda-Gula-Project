"""
USSD menu for basic phones, in the Africa's Talking callback format.

PREPARED, NOT SWITCHED ON: answers 404 unless USSD_ENABLED is set. See docs/USSD_SETUP.md.

Africa's Talking POSTs sessionId, serviceCode, phoneNumber and text. `text` holds every
answer of the session joined by "*" ("" first, then "1", then "1*2" ...). We reply in
plain text: "CON ..." keeps the session open for another answer, "END ..." closes it.

Menu
  1 Market prices        -> region -> crop -> price
  2 My orders            -> last orders and payment state for this phone's account
  3 Price SMS            -> 1 Start (region -> crop) | 2 Stop all
"""

import hmac

from django.conf import settings
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from accounts.utils import clean_phone
from config.features import ussd_enabled
from regions.districts import REGION_LABELS, REGIONS

from .alerts import crops, price_line
from .models import PriceAlertSubscription

HOME = "CON Welcome to TundaGula\n1. Market prices\n2. My orders and payments\n3. Price SMS"
REGION_MENU = "CON Choose region\n" + "\n".join(f"{i}. {REGION_LABELS[r]}" for i, r in enumerate(REGIONS, 1))
MAX_SCREEN = 182  # longest USSD screen most phones show
WRONG = "END Sorry, that choice is not on the menu. Please dial again."

ORDER_WORDS = {
    "placed": "waiting for payment", "accepted": "accepted", "out_for_delivery": "on the way",
    "delivered": "delivered", "reserved": "reserved", "cancelled": "cancelled",
}
PAYMENT_WORDS = {
    "pending": "not paid yet", "held": "paid, money held safely", "released": "money sent to seller",
    "refunded": "money returned to buyer", "failed": "payment failed",
}


def _pick(options, answer):
    """The option a number stands for, or None."""
    try:
        i = int(answer)
    except (TypeError, ValueError):
        return None
    return options[i - 1] if 1 <= i <= len(options) else None


def _crop_menu(title):
    names = crops()
    if not names:
        return None
    return f"CON {title}\n" + "\n".join(f"{i}. {n}" for i, n in enumerate(names, 1))


def _prices(steps):
    if len(steps) == 1:
        return REGION_MENU
    region = _pick(REGIONS, steps[1])
    if not region:
        return WRONG
    if len(steps) == 2:
        return _crop_menu("Choose crop") or "END No market prices yet. Please try again later."
    crop = _pick(crops(), steps[2])
    if not crop or len(steps) > 3:
        return WRONG
    return "END " + price_line(crop, region)


def _orders(phone):
    from accounts.models import User
    from orders.models import Order

    user = User.objects.filter(phone=phone, is_active=True).first()
    if not user:
        return "END This phone number has no TundaGula account. Register on the app or ask your cooperative."
    orders = list(Order.objects.filter(Q(buyer=user) | Q(seller=user)).select_related("payout")
                  .prefetch_related("payments").order_by("-placed_at")[:3])
    if not orders:
        return "END You have no orders yet."
    lines = []
    for o in orders:
        pay = max(o.payments.all(), key=lambda p: p.id, default=None)
        money = PAYMENT_WORDS.get(pay.status, pay.status) if pay else "not paid yet"
        payout = getattr(o, "payout", None) if o.seller_id == user.id else None
        if payout and payout.status == "sent":
            money = "money sent to you"
        lines.append(f"#{o.id} {o.item_name[:14]} {o.quantity}{o.unit}: {ORDER_WORDS.get(o.status, o.status)}, {money}")
    return ("END " + "\n".join(lines))[:MAX_SCREEN]


def _subscribe(steps, phone):
    if len(steps) == 1:
        return "CON Price SMS\n1. Start price SMS\n2. Stop all price SMS"
    if steps[1] == "2" and len(steps) == 2:
        n = PriceAlertSubscription.objects.filter(phone=phone, is_active=True).update(is_active=False)
        return "END Price SMS stopped." if n else "END You had no price SMS."
    if steps[1] != "1":
        return WRONG
    if len(steps) == 2:
        return REGION_MENU
    region = _pick(REGIONS, steps[2])
    if not region:
        return WRONG
    if len(steps) == 3:
        return _crop_menu("Price SMS for which crop?") or "END No crops yet. Please try again later."
    crop = _pick(crops(), steps[3])
    if not crop or len(steps) > 4:
        return WRONG
    sub, _ = PriceAlertSubscription.objects.get_or_create(phone=phone, crop_name=crop, region=region)
    if not sub.is_active:
        sub.is_active = True
        sub.save(update_fields=["is_active"])
    return (f"END Done. You will get {crop} prices for {REGION_LABELS[region]} by SMS. "
            "To stop, dial again and choose 3, then 2.")


def reply(text, phone):
    """The screen for the answers so far. Kept apart from the view so it is easy to try."""
    steps = [s.strip() for s in (text or "").split("*")] if text else []
    if not steps:
        return HOME
    if steps[0] == "1":
        return _prices(steps)
    if steps[0] == "2":
        return _orders(phone) if len(steps) == 1 else WRONG
    if steps[0] == "3":
        return _subscribe(steps, phone)
    return WRONG


@csrf_exempt
@require_POST
def ussd_callback(request):
    """POST /api/v1/market/ussd/ — the callback URL to give Africa's Talking."""
    if not ussd_enabled():
        raise Http404("USSD is not switched on.")
    key = getattr(settings, "USSD_CALLBACK_KEY", "")
    if key and not hmac.compare_digest(request.GET.get("key", ""), key):
        raise Http404()
    phone = clean_phone(request.POST.get("phoneNumber", ""))
    if not phone:
        return HttpResponse("END We could not read your phone number.", content_type="text/plain")
    return HttpResponse(reply(request.POST.get("text", ""), phone), content_type="text/plain")
