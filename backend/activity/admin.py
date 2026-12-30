from django.contrib import admin

from .models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    """Read only: these records are what happened."""

    list_display = ("created_at", "kind", "query", "name", "listing_id", "district", "no_results")
    list_filter = ("kind", "no_results")
    search_fields = ("query", "name")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
