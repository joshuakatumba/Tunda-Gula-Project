"""
Keeping order: the admin's actions on accounts and organizations, each with a reason,
each written in the platform audit log (AdminAction) in the same transaction.
"""

from django.db import transaction
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import ValidationError

from notifications.sms import send_sms

from .models import AccountStanding, AdminAction

REASON_MIN = 3
REASON_MAX = 500
A = AdminAction.Action
S = AccountStanding.Status


def clean_reason(value):
    """Every action needs a reason a person wrote: 3 to 500 characters."""
    reason = " ".join(str(value or "").split())
    if len(reason) < REASON_MIN:
        raise ValidationError({"reason": "Write the reason for this action."})
    return reason[:REASON_MAX]


def log_action(actor, action, reason, user=None, org=None, dispute=None, label=""):
    return AdminAction.objects.create(
        actor=actor if actor and actor.is_authenticated else None,
        actor_name=getattr(actor, "name", "") or "",
        action=action,
        target_user=user,
        target_org=org,
        dispute_id=dispute.pk if dispute is not None else None,
        target_label=(label or (org.name if org else "") or (user.name if user else ""))[:200],
        reason=clean_reason(reason),
    )


def standing_of(user):
    return AccountStanding.objects.get_or_create(user=user)[0]


def _tell(user, text):
    if user.phone:
        transaction.on_commit(lambda: send_sms(user.phone, text))


ACCOUNT_ACTIONS = (A.WARN, A.SUSPEND, A.REACTIVATE, A.BAN, A.UNBAN)


@transaction.atomic
def act_on_account(actor, user, action, reason):
    """Warn, suspend, reactivate, ban or unban one account. Returns its standing."""
    from accounts.permissions import is_platform_admin

    if action not in ACCOUNT_ACTIONS:
        raise ValidationError({"action": "Choose warn, suspend, reactivate, ban or unban."})
    reason = clean_reason(reason)
    if user.pk == getattr(actor, "pk", None) or is_platform_admin(user):
        raise ValidationError({"error": "The admin account cannot be acted on here."})
    standing = AccountStanding.objects.select_for_update().get_or_create(user=user)[0]
    banned = standing.status == S.BANNED

    if action == A.WARN:
        standing.warnings += 1
        if standing.status == S.GOOD:
            standing.status = S.WARNED
        _tell(user, f"TundaGula: a warning on your account. Reason: {reason}")
    elif action == A.SUSPEND:
        if banned:
            raise ValidationError({"error": "This account is banned. Lift the ban first."})
        standing.status = S.SUSPENDED
        _block(user)
        _tell(user, f"TundaGula: your account is paused. Reason: {reason}")
    elif action == A.BAN:
        if banned:
            raise ValidationError({"error": "This account is already banned."})
        standing.status = S.BANNED
        _block(user)
        _tell(user, f"TundaGula: your account is closed. Reason: {reason}")
    elif action == A.REACTIVATE:
        if banned:
            raise ValidationError({"error": "This account is banned. Use lift ban instead."})
        if user.is_active and standing.status != S.SUSPENDED:
            raise ValidationError({"error": "This account is already active."})
        standing.status = S.WARNED if standing.warnings else S.GOOD
        _unblock(user)
    elif action == A.UNBAN:
        if not banned:
            raise ValidationError({"error": "This account is not banned."})
        standing.status = S.WARNED if standing.warnings else S.GOOD
        _unblock(user)
    standing.reason = reason
    standing.save()
    log_action(actor, action, reason, user=user)
    return standing


def _block(user):
    user.is_active = False
    user.save(update_fields=["is_active"])
    Token.objects.filter(user=user).delete()


def _unblock(user):
    user.is_active = True
    user.save(update_fields=["is_active"])


@transaction.atomic
def set_org_verified(request, org, verified, reason):
    """Verify an organization, or take its verification away. Logged here and in its own log."""
    from organizations.permissions import record_audit

    reason = clean_reason(reason)
    verified = bool(verified)
    if org.is_verified == verified:
        raise ValidationError({"error": "Nothing to change."})
    org.is_verified = verified
    org.save(update_fields=["is_verified"])
    action = A.VERIFY_ORG if verified else A.UNVERIFY_ORG
    log_action(request.user, action, reason, org=org)
    record_audit(request, org, f"admin.{action}", org,
                 ("TundaGula verified this organization: " if verified
                  else "TundaGula removed this organization's verification: ") + reason)
    return org
