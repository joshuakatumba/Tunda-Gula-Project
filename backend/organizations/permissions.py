"""
Tenant access control for organization workspaces.

Every workspace endpoint is mounted under /api/v1/org/<org_slug>/… and goes
through OrgScopedMixin, which:
  1. authenticates the user (DRF IsAuthenticated),
  2. resolves the organization from the URL and requires an active membership
     (non-members get 404, so the existence of other orgs is not disclosed),
  3. checks the member's role against the roles allowed for the current action,
  4. scopes every queryset to that organization.
"""

from django.http import Http404
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.utils import get_client_ip
from .models import AuditEvent, OrgMembership

OWNER = OrgMembership.Role.OWNER
MANAGER = OrgMembership.Role.MANAGER

ALL_ROLES = frozenset(r.value for r in OrgMembership.Role)
ADMIN_ROLES = frozenset({OWNER, MANAGER})
FIELD_ROLES = frozenset({OWNER, MANAGER, OrgMembership.Role.CLERK, OrgMembership.Role.FIELD_OFFICER})
FINANCE_ROLES = frozenset({OWNER, MANAGER, OrgMembership.Role.ACCOUNTANT})
PROJECT_ROLES = frozenset({OWNER, MANAGER, OrgMembership.Role.FIELD_OFFICER})

SAFE_ACTIONS = {"list", "retrieve"}


def get_membership(user, org_slug):
    if not user or not user.is_authenticated:
        raise PermissionDenied("Authentication required.")
    membership = (
        OrgMembership.objects.select_related("organization")
        .filter(organization__slug=org_slug, user=user, is_active=True)
        .first()
    )
    if not membership:
        raise Http404("Organization not found.")
    return membership


class OrgScopedMixin:
    """
    Mixin for ViewSets whose URL contains <org_slug>.

    Configure per ViewSet:
      read_roles   – roles allowed for safe methods (default: every member)
      write_roles  – roles allowed for unsafe methods
      action_roles – optional {action_name: roles} overrides
    """

    permission_classes = [permissions.IsAuthenticated]
    read_roles = ALL_ROLES
    write_roles = ADMIN_ROLES
    action_roles = {}
    required_feature = None  # plan feature needed for writes, e.g. "marketplace_selling"

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.membership = get_membership(request.user, kwargs.get("org_slug"))
        self.org = self.membership.organization
        allowed = self.roles_for_request(request)
        if self.membership.role not in allowed:
            raise PermissionDenied("Your role in this organization cannot perform this action.")
        if (
            self.required_feature
            and request.method not in permissions.SAFE_METHODS
            and not self.org.has_feature(self.required_feature)
        ):
            raise PermissionDenied(
                {"detail": "Your plan does not include this feature. Upgrade in Settings → Billing.",
                 "code": "plan_feature_required", "feature": self.required_feature}
            )

    def roles_for_request(self, request):
        action = getattr(self, "action", None)
        if action in self.action_roles:
            return self.action_roles[action]
        if request.method in permissions.SAFE_METHODS:
            return self.read_roles
        return self.write_roles

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["org"] = getattr(self, "org", None)
        return ctx

    def audit(self, action, obj=None, summary="", data=None):
        record_audit(self.request, self.org, action, obj=obj, summary=summary, data=data)


def record_audit(request, org, action, obj=None, summary="", data=None):
    AuditEvent.objects.create(
        organization=org,
        actor=request.user if request.user.is_authenticated else None,
        action=action,
        object_type=obj.__class__.__name__ if obj is not None else "",
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        summary=summary[:255],
        data=data or {},
        ip_address=get_client_ip(request) or None,
    )


def check_plan_quota(org, resource):
    if resource == "members":
        count = org.memberships.filter(is_active=True).count()
        if count >= org.max_members:
            raise ValidationError(
                {"detail": f"Your plan allows {org.max_members} team members. Upgrade to add more."}
            )
    elif resource == "farmers":
        count = org.outgrowers.filter(is_active=True).count()
        if count >= org.max_farmers:
            raise ValidationError(
                {"detail": f"Your plan allows {org.max_farmers} farmers. Upgrade to add more."}
            )
