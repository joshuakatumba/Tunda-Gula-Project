"""
Every request limit on the platform. The rates are in settings.RATE_LIMITS, written
"requests/period" with a period such as 30s, 1m, 15m, 1h or 1d. A limit without a rate is off.

Counting happens in the shared cache with an atomic increment, so it holds across all
server processes. When the cache is down requests are let through: the site stays up.
"""

import hashlib
import time

from django.conf import settings
from django.contrib import admin
from django.core.cache import cache
from django.http import HttpResponse
from rest_framework.throttling import BaseThrottle

SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse(rate):
    count, period = rate.split("/")
    return int(count), int(period[:-1] or 1) * SECONDS[period[-1]]


def client_ip(request):
    """The caller's address as our own proxy saw it. Anything the caller put in X-Forwarded-For is ignored."""
    return BaseThrottle().get_ident(request) or ""


def field(request, *names):
    """The first of these fields in the request body, as text."""
    data = getattr(request, "data", None) or request.POST
    if not hasattr(data, "get"):
        return ""
    return str(next((data.get(n) for n in names if data.get(n)), "")).strip().lower()


class Limit(BaseThrottle):
    scope = ""

    def who(self, request):
        """What is counted: a text, or None when this limit does not apply to the request."""
        return client_ip(request)

    def allow_request(self, request, view=None):
        rate = settings.RATE_LIMITS.get(self.scope)
        who = self.who(request) if rate else None
        if not who:
            return True
        allowed, seconds = parse(rate)
        now = time.time()
        self.retry = seconds - now % seconds
        key = f"rate:{self.scope}:{hashlib.sha256(who.encode()).hexdigest()[:32]}:{int(now // seconds)}"
        cache.add(key, 0, seconds + 60)
        try:
            count = cache.incr(key)
        except ValueError:  # the window ended between the two calls
            return True
        return count is None or count <= allowed

    def wait(self):
        return self.retry


class PerMember(Limit):
    """Counts each signed-in person, and visitors by address."""

    def who(self, request):
        return f"user:{request.user.pk}" if request.user and request.user.is_authenticated else client_ip(request)


# ── every API request ──

class Visitors(Limit):
    scope = "visitor"

    def who(self, request):
        return None if request.user and request.user.is_authenticated else client_ip(request)


class Members(PerMember):
    scope = "member"

    def who(self, request):
        return super().who(request) if request.user and request.user.is_authenticated else None


# ── signing in ──

def account_named(request):
    from accounts.utils import clean_phone

    name = field(request, "email", "phone", "username")
    return name if "@" in name else clean_phone(name)


class LoginTry(Limit):
    """One account from one address: someone guessing a password."""

    scope = "login"

    def who(self, request):
        name = account_named(request)
        return name and f"{name}|{client_ip(request)}"


class LoginAccount(Limit):
    """One account from anywhere: many machines guessing the same password."""

    scope = "login-account"

    def who(self, request):
        return account_named(request)


class LoginAddress(Limit):
    """One address, any account. Wide, because a mobile network puts many people behind one address."""

    scope = "login-address"


class Register(Limit):
    scope = "register"


class GoogleLogin(Limit):
    scope = "google"


class AdminLogin(Limit):
    scope = "admin-login"


# ── SMS codes ──

class _PerPhone(Limit):
    def who(self, request):
        from accounts.utils import clean_phone

        return clean_phone(field(request, "phone"))


class CodePhoneHour(_PerPhone):
    scope = "code-phone-hour"


class CodePhoneDay(_PerPhone):
    scope = "code-phone-day"


class CodeAddress(Limit):
    scope = "code-address"


class CodeTotal(Limit):
    """Every SMS code the platform sends, so a flood of numbers cannot run up the SMS bill."""

    scope = "code-total"

    def who(self, request):
        return "all"


class CodeCheck(_PerPhone):
    scope = "code-check"


class CodeCheckAddress(Limit):
    scope = "code-check-address"


# ── parts of the app ──

class ViciChat(PerMember):
    scope = "vici-chat"


class Vici(PerMember):
    scope = "vici"


class ViciPage(PerMember):
    scope = "vici-page"


class Trade(PerMember):
    scope = "trade"


class PublicForm(Limit):
    scope = "public-form"


class Trace(Limit):
    scope = "trace"


LOGIN = [LoginTry, LoginAccount, LoginAddress]
SEND_CODE = [CodeAddress, CodePhoneHour, CodePhoneDay, CodeTotal]
CHECK_CODE = [CodeCheck, CodeCheckAddress]


def admin_login(request, **kwargs):
    """The Django admin sign-in page, with a limit on attempts."""
    if request.method == "POST":
        limit = AdminLogin()
        if not limit.allow_request(request):
            wait = int(limit.wait()) + 1
            return HttpResponse(f"Too many attempts. Try again in {wait // 60 + 1} minutes.", status=429,
                                headers={"Retry-After": str(wait)}, content_type="text/plain")
    return admin.site.login(request, **kwargs)
