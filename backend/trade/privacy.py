"""
Keeps every deal inside TundaGula: buyers and sellers never pass each other
phone numbers, emails or chat links. Free text that one side writes for the
other is masked before it is saved, wherever it comes from (API, admin, import).

Prices and quantities are left alone: "UGX 100,000" and "2000 kg" are not contacts.
"""

import re

from django.db.models.signals import pre_save

HIDDEN = "[contact hidden: deal through TundaGula]"

# Anything people put between digits to dodge a filter: spaces, dots, dashes,
# brackets, commas, slashes, stars, underscores, bars, new lines.
_SEP = r"[\s.\-(),/*_|]*"
CONTACT_PATTERNS = [
    # Emails, including "name at gmail dot com" spellings.
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.I),
    re.compile(r"\b[\w.+-]+\s*(?:\(at\)|\[at\]|\sat\s)\s*[\w-]+\s*(?:\(dot\)|\[dot\]|\sdot\s|\.)\s*(?:com|co|ug|org|net)\b", re.I),
    # Chat and call links.
    re.compile(r"(?:https?://)?(?:wa\.me|api\.whatsapp\.com|chat\.whatsapp\.com|t\.me|telegram\.me)/\S*", re.I),
    # Ugandan mobile numbers: +256 7xx xxx xxx, 256..., 07xx xxx xxx, with any spacing.
    # The start is what makes it a phone and not a price: 0 (or the letter O), 256, +256 or 00256,
    # optionally followed by "(0)". A price never starts that way.
    re.compile(r"(?<![\w])(?:\+?" + _SEP + r"(?:00)?256(?:" + _SEP + r"\(0\))?|[0Oo])" + _SEP + r"7(?:" + _SEP + r"\d){8}(?!\d)"),
    # Any other long run of digits that reads like a phone number (9 to 13 digits,
    # spaces or dashes allowed, but no thousands commas, so prices survive).
    re.compile(r"(?<![\d,])\+?\d(?:[\s\-]?\d){8,12}(?![\d,])"),
]


def mask_contacts(text):
    if not text:
        return text
    out = text
    for pattern in CONTACT_PATTERNS:
        out = pattern.sub(HIDDEN, out)
    return out


def has_contact(text):
    return bool(text) and mask_contacts(text) != text


# model label -> text fields that the other side of a deal can read
MASKED_FIELDS = {
    "trade.Message": ["body"],
    "trade.QuotationRequest": ["comment"],
    "trade.BuyerRequest": ["notes"],
    "trade.Quotation": ["notes"],
    "trade.Inquiry": ["message"],
    "listings.Listing": ["description"],
    "organizations.ServiceRequest": ["message", "response_note"],
    "orders.Rating": ["comment"],
    "orders.BuyerRating": ["comment"],
}


def _mask_instance(sender, instance, **kwargs):
    for field in MASKED_FIELDS.get(sender._meta.label, ()):
        value = getattr(instance, field, None)
        if value:
            setattr(instance, field, mask_contacts(value))


def connect():
    from django.apps import apps

    for label in MASKED_FIELDS:
        pre_save.connect(_mask_instance, sender=apps.get_model(label),
                         dispatch_uid=f"tg-mask-contacts-{label}")
