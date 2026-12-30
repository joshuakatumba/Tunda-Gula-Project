from django.core.management.base import BaseCommand
from accounts.models import User
from config.features import ussd_enabled
from market_data.alerts import price_line
from market_data.models import PriceAlertSubscription, ReferencePrice
from notifications.sms import send_sms


class Command(BaseCommand):
    help = "Sends daily 6:00 AM market price & demand SMS alerts to verified farmers."

    def handle(self, *args, **kwargs):
        # Premium price alerts first: they do not depend on the reference prices below.
        from market_data.insights import send_price_move_alerts

        moved = send_price_move_alerts()
        self.stdout.write(self.style.SUCCESS(f"Sent {moved} price move alert(s)."))

        top_prices = list(ReferencePrice.objects.all()[:3])
        if not top_prices:
            self.stdout.write("No reference prices found.")
            return

        summary = " | ".join(
            f"{p.name}: UGX {p.price:,}/{p.unit} ({p.week_change:+d}%)" for p in top_prices
        )
        msg = f"TundaGula Today: {summary}. Open app to list or adjust prices."

        sellers = User.objects.filter(role="seller", is_active=True, is_verified=True).exclude(phone__isnull=True)
        sent = 0
        for seller in sellers:
            send_sms(seller.phone, msg)
            sent += 1

        self.stdout.write(self.style.SUCCESS(f"Sent daily market pulse to {sent} verified farmer(s)."))

        # Basic phones that asked for prices from the USSD menu (only once USSD is switched on).
        if not ussd_enabled():
            return
        subs = PriceAlertSubscription.objects.filter(is_active=True)
        lines = {}
        for sub in subs:
            key = (sub.crop_name, sub.region)
            if key not in lines:
                lines[key] = price_line(*key)
            send_sms(sub.phone, f"TundaGula: {lines[key]} Dial the TundaGula code, 3, 2 to stop.")
        self.stdout.write(self.style.SUCCESS(f"Sent price SMS to {subs.count()} subscriber(s)."))

