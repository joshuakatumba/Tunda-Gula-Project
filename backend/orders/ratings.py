"""
Ratings both ways after delivery: the buyer rates the seller, the seller rates the buyer.
The rules (T1-T9) are stated and attacked in orders/test_rating_rules.py.

Comments are masked for phone numbers and emails by trade/privacy.py (MASKED_FIELDS).
"""

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.permissions import is_platform_admin
from organizations.models import OrgMembership

from .models import BuyerRating, Order, Rating

SELLER_ROLES = frozenset({"owner", "manager", "clerk"})
COMMENT_MAX = 1000


def parse_stars(value):
    """T4: a whole number from 1 to 5. Nothing is guessed: a missing or odd value is refused."""
    if isinstance(value, bool):
        value = None
    elif isinstance(value, str) and value.strip().isascii() and value.strip().isdigit():
        value = int(value.strip())
    if not isinstance(value, int) or not 1 <= value <= 5:
        raise ValidationError({"stars": "Choose from 1 to 5 stars."})
    return value


def clean_comment(value):
    return str(value or "").strip()[:COMMENT_MAX]


def rates_for_seller(user, order):
    """T2: who speaks for the selling side. A cooperative sale needs an active owner, manager or clerk."""
    if is_platform_admin(user):
        return False
    if order.seller_organization_id:
        return OrgMembership.objects.filter(organization_id=order.seller_organization_id, user=user,
                                            is_active=True, role__in=SELLER_ROLES).exists()
    return user.id == order.seller_id


def _lock(order_id, user):
    if is_platform_admin(user):  # T6
        raise PermissionDenied("The admin account does not rate trades.")
    return Order.objects.select_for_update().get(pk=order_id)


def _check_delivered(order):
    if order.status != Order.Status.DELIVERED:  # T1
        raise ValidationError({"detail": "You can rate only after the order is delivered."})


@transaction.atomic
def rate_seller(order_id, user, data):
    """The buyer rates the seller."""
    order = _lock(order_id, user)
    if order.buyer_id != user.id:  # T2
        raise PermissionDenied("Only the buyer of this order can rate the seller.")
    _check_delivered(order)
    if Rating.objects.filter(order=order).exists():  # T3
        raise ValidationError({"detail": "You already rated this order."})
    stars = parse_stars(data.get("stars"))
    try:
        with transaction.atomic():
            return Rating.objects.create(order=order, buyer_id=order.buyer_id, seller_id=order.seller_id,
                                         stars=stars, comment=clean_comment(data.get("comment")))
    except IntegrityError:
        raise ValidationError({"detail": "You already rated this order."})


@transaction.atomic
def rate_buyer(order_id, user, data):
    """The seller (or, for a cooperative, one of its sellers) rates the buyer."""
    order = _lock(order_id, user)
    if not rates_for_seller(user, order):  # T2
        raise PermissionDenied("Only the seller of this order can rate the buyer.")
    _check_delivered(order)
    if BuyerRating.objects.filter(order=order).exists():  # T3
        raise ValidationError({"detail": "This buyer is already rated for this order."})
    stars = parse_stars(data.get("stars"))
    try:
        with transaction.atomic():
            return BuyerRating.objects.create(
                order=order, buyer_id=order.buyer_id, buyer_organization_id=order.organization_id,
                seller_organization_id=order.seller_organization_id, rated_by=user,
                stars=stars, comment=clean_comment(data.get("comment")),
            )
    except IntegrityError:
        raise ValidationError({"detail": "This buyer is already rated for this order."})


def summarize(qs):
    """T7, T9: the only thing shown to people outside the order: an average (1 decimal) and a count."""
    agg = qs.aggregate(total=Sum("stars"), count=Count("id"))
    count = agg["count"] or 0
    return {"avg": round(agg["total"] / count, 1) if count else None, "count": count}


def buyer_summary(buyer_id, buyer_org_id=None):
    """A buying organization is judged on its own orders; a person on what they bought for themselves."""
    if buyer_org_id:
        return summarize(BuyerRating.objects.filter(buyer_organization_id=buyer_org_id))
    return summarize(BuyerRating.objects.filter(buyer_id=buyer_id, buyer_organization__isnull=True))


def seller_summary(seller_id, seller_org_id=None):
    """A cooperative is judged on its own sales; a farmer on what they sold alone."""
    if seller_org_id:
        return summarize(Rating.objects.filter(order__seller_organization_id=seller_org_id))
    return summarize(Rating.objects.filter(seller_id=seller_id, order__seller_organization__isnull=True))
