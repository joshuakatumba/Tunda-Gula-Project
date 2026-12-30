from django.contrib import admin

from .models import StockMovement


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    """Read only: stock lines are never changed or deleted."""

    list_display = ("created_at", "listing", "organization", "direction", "reason", "quantity", "balance_after",
                    "order", "collection", "created_by")
    list_filter = ("direction", "reason")
    search_fields = ("listing__name", "note")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
