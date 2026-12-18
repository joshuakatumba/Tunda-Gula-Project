from django.utils import timezone
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .limits import ACCOUNT_LIMITS, account_plan, account_usage
from .models import AccountPlan


def _payload(user):
    row = AccountPlan.objects.filter(user=user).first()
    return {
        "plan": account_plan(user),
        "paid_until": row.paid_until if row else None,
        "upgrade_requested": bool(row and row.upgrade_requested_at),
        "unlimited": user.is_staff_member,
        "usage": {} if user.is_staff_member else account_usage(user),
        "pro_limits": ACCOUNT_LIMITS.get(user.role, {}).get("pro", {}),
    }


class AccountPlanView(APIView):
    """GET /billing/me/ my plan and what I have used. POST asks for Pro; staff confirm the payment first."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(_payload(request.user))

    def post(self, request):
        row, _ = AccountPlan.objects.get_or_create(user=request.user)
        if account_plan(request.user) != "pro" and not row.upgrade_requested_at:
            row.upgrade_requested_at = timezone.now()
            row.save(update_fields=["upgrade_requested_at"])
        return Response(_payload(request.user), status=202)
