"""
Switches for features that are built but not offered yet.

Both are read from the environment (see settings.py) and default to off:
- FINANCING_ENABLED: loans, financier products, farmer input credit and harvest advances.
- USSD_ENABLED: the USSD menu for basic phones.
"""

from django.conf import settings
from rest_framework.exceptions import NotFound


def financing_enabled():
    return bool(getattr(settings, "FINANCING_ENABLED", False))


def ussd_enabled():
    return bool(getattr(settings, "USSD_ENABLED", False))


def public_flags():
    """What the app may show. Safe to send to anyone."""
    return {"financing": financing_enabled(), "ussd": ussd_enabled()}


FINANCING_OFF = "Financing is not available yet."


def require_financing():
    if not financing_enabled():
        raise NotFound(FINANCING_OFF)


class FinancingGateMixin:
    """Put first in a view's bases: every request is refused while financing is off.
    Existing records stay visible in the Django admin."""

    def initial(self, request, *args, **kwargs):
        require_financing()
        super().initial(request, *args, **kwargs)
