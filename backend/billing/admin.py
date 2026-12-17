from datetime import timedelta

from django.contrib import admin
from django.utils import timezone

from .models import AccountPlan, UsageCounter


@admin.register(AccountPlan)
class AccountPlanAdmin(admin.ModelAdmin):
    list_display = ["user", "plan", "paid_until", "upgrade_requested_at"]
    list_filter = ["plan", ("upgrade_requested_at", admin.EmptyFieldListFilter)]
    search_fields = ["user__name", "user__phone", "user__email"]
    autocomplete_fields = ["user"]
    actions = ["activate_month"]

    @admin.action(description="Payment received: 30 days of Pro", permissions=["change"])
    def activate_month(self, request, queryset):
        today = timezone.localdate()
        for row in queryset:
            start = max(today, row.paid_until or today) if row.plan == AccountPlan.Plan.PRO else today
            row.plan, row.paid_until, row.upgrade_requested_at = AccountPlan.Plan.PRO, start + timedelta(days=30), None
            row.save()
            self.log_change(request, row, f"Pro until {row.paid_until}")
        self.message_user(request, f"{queryset.count()} account(s) now have Pro.")


@admin.register(UsageCounter)
class UsageCounterAdmin(admin.ModelAdmin):
    list_display = ["owner", "metric", "period", "count"]
    list_filter = ["metric", "period"]
    search_fields = ["owner"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
