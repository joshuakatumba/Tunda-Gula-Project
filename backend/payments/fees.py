"""The platform fee, worked out in one place with exact arithmetic (no floats)."""

from decimal import Decimal


def split_fee(gross, rate):
    """Return (fee, payout) for a sale of `gross` UGX at `rate` percent.

    The fee is rounded down to the shilling, so rounding never takes from the seller.
    Rules (see trade/test_properties.py): fee + payout == gross, 0 <= fee <= gross,
    fee == floor(gross * rate / 100).
    """
    gross = int(gross)
    rate = Decimal(str(rate))
    if gross < 0 or not (0 <= rate <= 100):
        raise ValueError("gross must be >= 0 and rate between 0 and 100")
    fee = int((gross * rate) // 100)
    return fee, gross - fee


REPEAT_B2B_RATE = Decimal("2.00")  # lower fee for recurring B2B contracts, so they stay on the platform


def rate_for(order):
    """The fee rate for an order: the same whichever way its money is released."""
    from payments.models import PlatformSettings

    return REPEAT_B2B_RATE if order.is_repeat_b2b else PlatformSettings.load().commission_rate
