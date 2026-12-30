from django.contrib import admin

from .models import AccountStanding, AdminAction


@admin.register(AdminAction)
class AdminActionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor_name", "action", "target_label", "reason")
    list_filter = ("action",)
    readonly_fields = [f.name for f in AdminAction._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccountStanding)
class AccountStandingAdmin(admin.ModelAdmin):
    list_display = ("user", "status", "warnings", "updated_at")
    readonly_fields = [f.name for f in AccountStanding._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
