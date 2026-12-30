"""
Writing activity events. Recording must never break or slow the real request: each write is
one small INSERT inside its own savepoint, and any failure is logged and swallowed.
"""

from regions.districts import region_of
import logging
import re
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from accounts.permissions import is_platform_admin
from trade.privacy import has_contact, mask_contacts

from .models import Event

log = logging.getLogger(__name__)

KAMPALA = ZoneInfo("Africa/Kampala")
VISITOR_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
NAME = re.compile(r"^[A-Za-z0-9_./:-]{1,80}$")
MAX_BATCH = 30
QUERY_CHARS = 80
FILTER_CHARS = 40
CLIENT_KINDS = {Event.Kind.PAGE, Event.Kind.FEATURE}


def clean_text(value, limit, lower=False):
    """Cut, mask contacts, and make sure nothing that looks like a contact is left."""
    text = " ".join(str(value or "").split())[:limit]
    if lower:
        text = text.lower()
    for _ in range(3):
        if not has_contact(text):
            return text
        text = mask_contacts(text)
    return "" if has_contact(text) else text


def visitor_of(request):
    raw = str(request.headers.get("X-Visitor-Id", "") or "")
    return raw if VISITOR_ID.match(raw) else ""


def _write(events):
    Event.objects.bulk_create(events)


def _save(events, what):
    """Save in a savepoint, so a failure cannot spoil the caller's transaction."""
    if not events:
        return 0
    try:
        with transaction.atomic():
            _write(events)
        return len(events)
    except Exception:
        log.exception("activity: could not record %s", what)
        return 0


def _build(request, kind, listing=None, category="", query="", filters=None, result_count=None, name="",
           rec_id="", slot=None):
    """An unsaved event, or None when this request is not to be recorded (the admin)."""
    user = getattr(request, "user", None)
    if is_platform_admin(user):
        return None
    signed_in = bool(user and user.is_authenticated)
    now = timezone.now()
    local = now.astimezone(KAMPALA)
    district = (getattr(listing, "district", "") if listing is not None else "") or \
        (getattr(user, "district", "") if signed_in else "")
    return Event(
        user=user if signed_in else None,
        visitor_id="" if signed_in else visitor_of(request),
        kind=kind,
        listing_id=listing.pk if listing is not None else None,
        category=str(category or (getattr(listing, "category", "") if listing is not None else ""))[:20],
        name=name,
        query=clean_text(query, QUERY_CHARS, lower=True),
        filters={str(k)[:20]: clean_text(v, FILTER_CHARS) for k, v in (filters or {}).items()},
        result_count=result_count,
        no_results=kind == Event.Kind.SEARCH and result_count == 0,
        district=str(district or "")[:100],
        region=region_of(district) or None,
        rec_id=str(rec_id or "")[:32],
        slot=slot,
        hour=local.hour,
        weekday=local.weekday(),
        created_at=now,
    )


def record(request, kind, **details):
    """Record one event. Never raises. Returns the number saved (0 or 1)."""
    try:
        event = _build(request, kind, **details)
    except Exception:
        log.exception("activity: could not build a %s event", kind)
        return 0
    return _save([event] if event else [], kind)


def record_shown(request, rec_id, items):
    """A recommendation list as served: one event per item, with its slot and lead signal.

    items: [(listing, signal_name), …] in the order shown. Never raises. Returns the number saved.
    """
    try:
        events = []
        for slot, (listing, signal) in enumerate(items):
            event = _build(request, Event.Kind.REC_SHOWN, listing=listing, name=signal, rec_id=rec_id, slot=slot)
            if event is None:  # the admin
                return 0
            events.append(event)
    except Exception:
        log.exception("activity: could not build a recommendation list")
        return 0
    return _save(events, "a recommendation list")


def record_search(request, params, result_count, filter_keys, empty=("", "All")):
    """A search: the text, the filters used and how many products it found.

    Only a real search counts: some text or a filter, on the first page. Later pages of the
    same search and plain browsing are not new searches.
    """
    try:
        if str(params.get("page") or "1") != "1":
            return 0
        query = str(params.get("q") or "").strip()
        filters = {k: params.get(k) for k in filter_keys if params.get(k) not in (None, *empty)}
        if not query and not filters:
            return 0
        if params.get("sort"):
            filters["sort"] = params.get("sort")
    except Exception:
        log.exception("activity: could not read a search")
        return 0
    return record(request, Event.Kind.SEARCH, query=query, filters=filters, result_count=result_count,
                  category=filters.get("category", ""))


def record_batch(request, items):
    """Page and feature events sent by the browser. Bad items are skipped, at most MAX_BATCH kept."""
    try:
        events = []
        for item in list(items or [])[:MAX_BATCH]:
            if not isinstance(item, dict):
                continue
            kind, name = item.get("kind"), item.get("name")
            if kind not in CLIENT_KINDS or not isinstance(name, str) or not NAME.match(name):
                continue
            if has_contact(name):  # a route never holds a phone number; drop it rather than keep a mask
                continue
            event = _build(request, kind, name=name)
            if event is None:  # the admin
                return 0
            events.append(event)
    except Exception:
        log.exception("activity: could not read a batch")
        return 0
    return _save(events, "a batch")
