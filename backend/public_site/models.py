from django.db import models


class PlanPrice(models.Model):
    """Subscription prices shown on the pricing page. Edited by staff in the admin."""

    plan = models.CharField(max_length=20, unique=True)
    monthly_ugx = models.PositiveBigIntegerField(null=True, blank=True, help_text="Leave empty for 'Contact us'")
    yearly_ugx = models.PositiveBigIntegerField(null=True, blank=True)
    trial_days = models.PositiveSmallIntegerField(default=7)

    class Meta:
        db_table = "tg_plan_prices"

    def __str__(self):
        return self.plan


class DemoRequest(models.Model):
    name = models.CharField(max_length=120)
    organization_name = models.CharField(max_length=150)
    org_type = models.CharField(max_length=24, blank=True, default="")
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True, default="")
    message = models.TextField(blank=True, default="")
    handled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_demo_requests"
        ordering = ["-created_at"]


class NewsletterSubscriber(models.Model):
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_newsletter_subscribers"
