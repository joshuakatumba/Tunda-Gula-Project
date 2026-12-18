from django.conf import settings
from django.db import models


class AccountPlan(models.Model):
    """
    The plan of an individual seller or buyer. No row means the free plan.
    Organizations have their own plan on organizations.Organization.
    """

    class Plan(models.TextChoices):
        FREE = "free", "Free"
        PRO = "pro", "Pro"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="account_plan")
    plan = models.CharField(max_length=10, choices=Plan.choices, default=Plan.FREE)
    paid_until = models.DateField(null=True, blank=True, help_text="Pro ends after this day. Empty: no end date.")
    upgrade_requested_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tg_account_plans"

    def __str__(self):
        return f"{self.user}: {self.plan}"


class UsageCounter(models.Model):
    """How much of a metered feature one owner has used in one period."""

    owner = models.CharField(max_length=40, help_text="org:<id>, user:<id> or anon")
    metric = models.CharField(max_length=30)
    period = models.CharField(max_length=10, help_text="2026-12 for monthly limits, 2026-12-17 for daily ones")
    count = models.PositiveBigIntegerField(default=0)

    class Meta:
        db_table = "tg_usage_counters"
        unique_together = [("owner", "metric", "period")]

    def __str__(self):
        return f"{self.owner} {self.metric} {self.period}: {self.count}"
