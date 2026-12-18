from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from accounts.otp_service import OTP
from billing import limits
from billing.models import UsageCounter
from organizations.tests import OrgTestBase, make_user

from . import throttles

LOGIN = "/api/v1/accounts/login/"


class LimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.c = APIClient()
        self.user = make_user("Sarah")
        self.user.phone = "+256772000001"
        self.user.set_password("right-password")
        self.user.save()

    def login(self, password="wrong", phone="0772000001", ip="41.210.1.1", **extra):
        return self.c.post(LOGIN, {"phone": phone, "password": password}, format="json", REMOTE_ADDR="172.18.0.5",
                           HTTP_X_FORWARDED_FOR=ip, **extra)

    @override_settings(RATE_LIMITS={"login": "3/15m"})
    def test_password_guessing_stops(self):
        for _ in range(3):
            self.assertEqual(self.login().status_code, 401)
        resp = self.login("right-password")
        self.assertEqual(resp.status_code, 429)
        self.assertTrue(0 < int(resp["Retry-After"]) <= 900)
        self.assertEqual(self.login(phone="+256772000001").status_code, 429)  # the same number written another way
        self.assertEqual(self.login("right-password", ip="41.210.1.2").status_code, 200)  # the owner, elsewhere

    @override_settings(RATE_LIMITS={"login-account": "4/1h"})
    def test_guessing_from_many_addresses_stops(self):
        codes = [self.login(ip=f"41.210.1.{n}").status_code for n in range(5)]
        self.assertEqual(codes, [401] * 4 + [429])

    @override_settings(RATE_LIMITS={"login": "2/15m"})
    def test_a_faked_address_does_not_help(self):
        # nginx appends the real address after whatever the caller sent
        codes = [self.login(ip=f"10.9.8.{n}, 41.210.1.1").status_code for n in range(3)]
        self.assertEqual(codes, [401, 401, 429])

    @override_settings(RATE_LIMITS={"visitor": "2/1m", "member": "4/1m"})
    def test_every_api_is_limited_and_members_are_counted_by_person(self):
        url = "/api/v1/vici/languages/"
        self.assertEqual([self.c.get(url).status_code for _ in range(3)], [200, 200, 429])
        self.c.force_authenticate(self.user)
        self.assertEqual([self.c.get(url).status_code for _ in range(5)], [200] * 4 + [429])
        self.c.force_authenticate(make_user("Okello"))
        self.assertEqual(self.c.get(url).status_code, 200)

    @override_settings(RATE_LIMITS={"visitor": "1/1m"}, PAYMENT_WEBHOOK_SECRET="s")
    def test_payment_provider_is_never_limited(self):
        codes = {self.c.post("/api/v1/payments/webhook/", {}, format="json").status_code for _ in range(4)}
        self.assertEqual(codes, {403})

    @override_settings(RATE_LIMITS={"code-phone-hour": "2/1h", "code-total": "3/1d"})
    def test_sms_codes(self):
        def send(phone):
            return self.c.post("/api/v1/accounts/otp/request/", {"phone": phone}, format="json").status_code

        with mock.patch("accounts.otp_service._is_test_mode", return_value=True), mock.patch("builtins.print"):
            self.assertEqual(send("0772111111"), 200)
            OTP.objects.all().delete()  # a checked code is deleted, which must not reset the count
            self.assertEqual(send("0772111111"), 200)
            OTP.objects.all().delete()
            self.assertEqual(send("0772111111"), 429)
            self.assertEqual(send("0772222222"), 429)  # the whole platform's allowance

    @override_settings(RATE_LIMITS={"code-check": "2/15m"})
    def test_code_guessing_stops(self):
        codes = [self.c.post("/verify-otp/", {"phone": "0772000001", "code": "000000"}, format="json").status_code for _ in range(3)]
        self.assertEqual(codes, [400, 400, 429])

    @override_settings(RATE_LIMITS={"admin-login": "2/15m"})
    def test_admin_sign_in(self):
        codes = [self.client.post("/admin/login/", {"username": "x", "password": "y"}).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(self.client.get("/admin/login/").status_code, 200)

    @override_settings(RATE_LIMITS={"login": "1/15m"})
    def test_odd_bodies_do_not_break_it(self):
        for body in ([], [1], {"phone": ["a"]}, {"email": {"a": 1}}):
            for url in (LOGIN, "/api/v1/accounts/otp/verify/", "/api/v1/accounts/otp/request/"):
                self.assertIn(self.c.post(url, body, format="json").status_code, (400, 401, 429), (url, body))

    @override_settings(RATE_LIMITS={"login": "1/15m"}, CACHES={"default": {
        "BACKEND": "django_redis.cache.RedisCache", "LOCATION": "redis://127.0.0.1:1/1",
        "OPTIONS": {"IGNORE_EXCEPTIONS": True, "SOCKET_CONNECT_TIMEOUT": 1}}})
    def test_site_works_while_the_cache_is_down(self):
        for _ in range(2):
            self.assertEqual(self.login("right-password").status_code, 200)

    def test_rates(self):
        self.assertEqual(throttles.parse("10/15m"), (10, 900))
        self.assertEqual(throttles.parse("5/m"), (5, 60))


class PlatformCeilingTests(OrgTestBase):
    def used(self, owner, metric):
        row = UsageCounter.objects.filter(owner=owner, metric=metric).first()
        return row.count if row else 0

    @override_settings(PLATFORM_DAILY={"ai_questions": 1, "voice": 1, "translate": 10})
    def test_ceiling_holds_for_everyone_and_costs_nobody_their_plan(self):
        limits.take_org(self.org, "ai_questions")
        with self.assertLogs("billing.limits", "ERROR"), self.assertRaises(limits.PlatformLimitReached):
            limits.take_org(self.org, "ai_questions")
        self.assertEqual(self.used(f"org:{self.org.pk}", "ai_questions"), 1)
        limits.give_back_org(self.org, "ai_questions")
        limits.take_org(self.org, "ai_questions")  # a failed question is free for the platform too

        staff = make_user("Admin")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        staff = User.objects.get(pk=staff.pk)
        limits.take_voice(staff)
        with self.assertLogs("billing.limits", "ERROR"), self.assertRaises(limits.PlatformLimitReached):
            limits.take_voice(staff)
        self.assertTrue(limits.take_translation(self.owner, 10))
        with self.assertLogs("billing.limits", "ERROR"):
            self.assertFalse(limits.take_translation(self.owner, 1))
        self.assertEqual(self.used(f"user:{self.owner.pk}", "translate"), 10)
