from django.test import SimpleTestCase, TestCase

from accounts.models import User
from payments.models import PlatformSettings
from trade.models import Conversation, Message
from trade.privacy import HIDDEN, has_contact, mask_contacts


class MaskContactsTests(SimpleTestCase):
    def test_hides_ugandan_numbers_in_every_spelling(self):
        for number in ["0772123456", "0772 123 456", "+256 772 123456", "256-772-123-456", "+256772123456", "(0772) 123-456"]:
            with self.subTest(number=number):
                out = mask_contacts(f"Call me on {number} tomorrow")
                self.assertNotIn("772", out)
                self.assertIn(HIDDEN, out)

    def test_hides_emails_and_chat_links(self):
        for text in ["mail joe.okello@gmail.com", "joe at gmail dot com", "wa.me/256772123456",
                     "https://chat.whatsapp.com/AbCd", "t.me/joefarm"]:
            with self.subTest(text=text):
                self.assertTrue(has_contact(text))

    def test_keeps_prices_quantities_and_dates(self):
        for text in ["UGX 100,000 per bunch", "2000 kg by 2026-12-30", "Total UGX 6,500,000", "Order #12345", "500 bags at 45,000"]:
            with self.subTest(text=text):
                self.assertEqual(mask_contacts(text), text)


class SavedTextIsMaskedTests(TestCase):
    def test_message_saved_from_anywhere_is_masked(self):
        u = User.objects.create_user(email="b@example.com", password="x-Strong-pass-1", name="B", role="buyer")
        convo = Conversation.objects.create(subject="Beans")
        msg = Message.objects.create(conversation=convo, sender=u, body="Skip the app, my number is 0772 123 456")
        msg.refresh_from_db()
        self.assertNotIn("123 456", msg.body)
        self.assertIn(HIDDEN, msg.body)


class CommissionTests(TestCase):
    def test_platform_fee_is_five_percent(self):
        self.assertEqual(float(PlatformSettings.load().commission_rate), 5.0)
