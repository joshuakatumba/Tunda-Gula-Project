"""
Formal properties, checked against thousands of generated inputs (Hypothesis).
Each test states one rule as a logical statement; the tool tries to break it.

Contact hiding, mask(t):
  P1  no leak:          for all numbers n, spellings f, text a, b:
                        the 9 digits of n are not in mask(a + f(n) + b)
                        (a phone spelling starts with 0, O, 256, +256 or 00256; a price never does)
  P2  prices survive:   for all comma-grouped prices p: p in mask(text with p)
  P3  stable:           mask(mask(t)) = mask(t)
  P4  nothing else:     t has no '@', no link, no run of 9+ digits  =>  mask(t) = t

Platform fee, for all gross g >= 0 and rate r in [0, 100]:
  F1  fee + payout = g
  F2  0 <= fee <= g
  F3  fee = floor(g * r / 100)
"""

import re
from decimal import Decimal

from django.test import SimpleTestCase
from hypothesis import given, settings, strategies as st

from trade.privacy import mask_contacts

# Text around a contact: words, prices and punctuation, but never a long digit run of its own.
words = st.text(alphabet=st.characters(whitelist_categories=("L", "Zs", "P"), max_codepoint=0x24F), max_size=40)

nine_digits = st.from_regex(r"7\d{8}", fullmatch=True)  # 7XXXXXXXX: an MTN/Airtel style mobile number
prefix = st.sampled_from(["0", "+256", "256", "+256 ", "256-", "(0)", "0 ", "+ 256 ", "O", "o", "00256", "+256(0)"])
seps = st.sampled_from(["", " ", "-", ".", " - ", "  ", ",", "/", "*", "_", ", ", " / ", "|", "\n"])


@st.composite
def spelled_number(draw):
    """One mobile number written the many ways people write it."""
    body = draw(nine_digits)
    groups = draw(st.sampled_from([(3, 3, 3), (1, 2, 3, 3), (3, 6), (9,), (2, 3, 4), (1, 4, 4)]))
    sep = draw(seps)
    parts, i = [], 0
    for g in groups:
        parts.append(body[i:i + g])
        i += g
    return body, draw(prefix) + sep.join(parts)


price = st.integers(1_000, 99_999_999).map(lambda n: f"{n:,}")


def digits_only(s):
    return re.sub(r"\D", "", s)


class ContactHidingProperties(SimpleTestCase):
    @settings(max_examples=3000, deadline=None)
    @given(n=spelled_number(), a=words, b=words)
    def test_p1_no_number_leaks(self, n, a, b):
        body, spelled = n
        out = mask_contacts(f"{a} {spelled} {b}")
        self.assertNotIn(body, digits_only(out), msg=f"leaked: {spelled!r} -> {out!r}")

    @settings(max_examples=3000, deadline=None)
    @given(p=price, a=words, b=words)
    def test_p2_prices_survive(self, p, a, b):
        text = f"{a} UGX {p} {b}"
        self.assertIn(p, mask_contacts(text))

    @settings(max_examples=3000, deadline=None)
    @given(t=st.text(max_size=120))
    def test_p3_stable(self, t):
        once = mask_contacts(t)
        self.assertEqual(mask_contacts(once), once)

    @settings(max_examples=3000, deadline=None)
    @given(t=st.text(max_size=120))
    def test_p4_nothing_else_touched(self, t):
        has_contactish = "@" in t or "/" in t or re.search(r"\d(?:\D{0,3}\d){8}", t) or re.search(r"\b(at|dot)\b", t, re.I)
        if not has_contactish:
            self.assertEqual(mask_contacts(t), t)


class FeeProperties(SimpleTestCase):
    @settings(max_examples=5000, deadline=None)
    @given(g=st.integers(0, 10**11), r=st.decimals(0, 100, places=2))
    def test_f1_f2_f3(self, g, r):
        from payments.fees import split_fee
        fee, payout = split_fee(g, r)
        self.assertEqual(fee + payout, g)                     # F1
        self.assertTrue(0 <= fee <= g)                        # F2
        self.assertEqual(fee, (g * r) // 100)                 # F3


from django.test import TestCase
from rest_framework.test import APIClient


class SameFeeWhicheverPath(TestCase):
    """
    F4  for every order o and amount g:
        payout(o) after delivery = payout(o) after a dispute "release" = split_fee(g, rate_for(o)).
    The fee must not depend on how the money is released.
    """

    def setUp(self):
        from accounts.models import User
        self.buyer = User.objects.create_user(email="buyer@example.com", password="x-Strong-pass-1", name="Buyer", role="buyer")
        self.seller = User.objects.create_user(email="seller@example.com", password="x-Strong-pass-1", name="Seller", role="seller", phone="+256772000111")
        self.admin = User.objects.create_user(email="admin@example.com", password="x-Strong-pass-1", name="Admin", role="admin", is_staff=True)

    def make_order(self, repeat_b2b, amount):
        from orders.models import Order
        from payments.models import Payment
        order = Order.objects.create(buyer=self.buyer, seller=self.seller, item_name="Beans", quantity=1, unit="kg",
                                     price_per_unit=amount, is_repeat_b2b=repeat_b2b, status="accepted")
        Payment.objects.create(order=order, provider=Payment.Provider.values[0], phone="+256772000222", amount=amount, status="held")
        return order

    def release(self, order, path):
        c = APIClient()
        if path == "deliver":
            c.force_authenticate(self.buyer)
            r = c.post(f"/api/v1/orders/{order.pk}/deliver/")
        else:
            from disputes.models import Dispute
            d = Dispute.objects.create(order=order, raised_by=self.buyer, reason="Late", value=order.total)
            c.force_authenticate(self.admin)
            r = c.post(f"/api/v1/disputes/{d.pk}/resolve/", {"resolution": "Release to seller", "action": "release"})
        self.assertLess(r.status_code, 300, r.content)
        from payments.models import Payout
        return Payout.objects.get(order=order)

    def test_f4_fee_is_the_same_on_every_path(self):
        from payments.fees import rate_for, split_fee
        for repeat_b2b in (False, True):
            for path in ("deliver", "dispute"):
                for amount in (1, 99, 1_000, 123_457, 50_000_000):
                    with self.subTest(repeat_b2b=repeat_b2b, path=path, amount=amount):
                        order = self.make_order(repeat_b2b, amount)
                        payout = self.release(order, path)
                        fee, net = split_fee(amount, rate_for(order))
                        self.assertEqual((payout.commission_amount, payout.net_amount), (fee, net))
                        self.assertEqual(payout.commission_amount + payout.net_amount, amount)
