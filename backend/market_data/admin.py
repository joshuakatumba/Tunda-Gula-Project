from django.contrib import admin
from .models import Category, FieldReport, PriceAlertSubscription, ReferencePrice


@admin.register(ReferencePrice)
class ReferencePriceAdmin(admin.ModelAdmin):
    list_display = ("name", "unit", "price", "week_change", "source", "updated_at")
    list_editable = ("price", "week_change")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "examples", "color_tint", "order")
    list_editable = ("order", "color_tint")


@admin.register(PriceAlertSubscription)
class PriceAlertSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("phone", "crop_name", "region", "is_active", "source", "created_at")
    list_filter = ("is_active", "region", "source")
    search_fields = ("phone", "crop_name")


@admin.register(FieldReport)
class FieldReportAdmin(admin.ModelAdmin):
    """Paused feature: review only. See the FieldReport docstring."""
    list_display = ("crop_name", "price", "unit", "market", "district", "region", "status", "agent", "captured_at")
    list_filter = ("status", "region")
    search_fields = ("crop_name", "market", "district")
    readonly_fields = ("region", "received_at", "verified_at")
    raw_id_fields = ("agent", "verified_by")
