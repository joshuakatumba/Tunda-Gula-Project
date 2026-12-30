"""
The platform owners' control room: keeping order.

AdminAction is the platform-level audit log. Every warning, suspension, ban, verification
and dispute decision by the admin writes one line: who, when, what, to whom and why.
Lines are only ever added: nothing in the app edits or deletes them.

AccountStanding is where an account stands: good, warned, suspended or banned. A suspended
or banned account is also made inactive, so it cannot sign in. A ban is only lifted by an
explicit unban; reactivating does not lift it.
"""

from django.conf import settings
from django.db import models


class AdminAction(models.Model):
    class Action(models.TextChoices):
        WARN = "warn", "Warned"
        SUSPEND = "suspend", "Suspended"
        REACTIVATE = "reactivate", "Reactivated"
        BAN = "ban", "Banned"
        UNBAN = "unban", "Ban lifted"
        VERIFY_USER = "verify_user", "Seller verified"
        REJECT_USER = "reject_user", "Seller not verified"
        VERIFY_ORG = "verify_org", "Organization verified"
        UNVERIFY_ORG = "unverify_org", "Organization verification removed"
        RESOLVE_DISPUTE = "resolve_dispute", "Dispute decided"

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    actor_name = models.CharField(max_length=200, blank=True, default="")
    action = models.CharField(max_length=20, choices=Action.choices)
    target_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="admin_actions")
    target_org = models.ForeignKey("organizations.Organization", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="admin_actions")
    dispute_id = models.IntegerField(null=True, blank=True)
    target_label = models.CharField(max_length=200, blank=True, default="", help_text="Its name at the time")
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["action", "created_at"])]

    def __str__(self):
        return f"{self.get_action_display()} · {self.target_label} · {self.created_at:%Y-%m-%d}"


class AccountStanding(models.Model):
    class Status(models.TextChoices):
        GOOD = "good", "Good"
        WARNED = "warned", "Warned"
        SUSPENDED = "suspended", "Suspended"
        BANNED = "banned", "Banned"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="standing")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.GOOD)
    warnings = models.PositiveSmallIntegerField(default=0)
    reason = models.TextField(blank=True, default="", help_text="The reason for the latest change")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user} · {self.status}"
