from django.contrib import admin
from .models import (Category, CropSpoilage, FieldReport, PriceAlertSubscription, PriceMoveAlert, PriceWatch,
                     ReferencePrice, RegionalPrice, TransportCost)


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


@admin.register(RegionalPrice)
class RegionalPriceAdmin(admin.ModelAdmin):
    list_display = ("crop", "unit", "price", "region", "district", "market", "date", "source", "is_estimate")
    list_filter = ("source", "region", "is_estimate", "crop")
    search_fields = ("crop", "market", "district")
    date_hierarchy = "date"
    readonly_fields = ("created_at", "updated_at")


@admin.register(TransportCost)
class TransportCostAdmin(admin.ModelAdmin):
    """Estimates to start with: untick "is estimate" once a route has a real transporter quote."""
    list_display = ("from_region", "to_region", "cost_per_kg", "is_estimate", "note", "updated_at")
    list_editable = ("cost_per_kg", "is_estimate", "note")


@admin.register(CropSpoilage)
class CropSpoilageAdmin(admin.ModelAdmin):
    list_display = ("crop", "spoilage_pct", "kg_per_unit", "is_estimate", "updated_at")
    list_editable = ("spoilage_pct", "kg_per_unit", "is_estimate")
    search_fields = ("crop",)


@admin.register(PriceWatch)
class PriceWatchAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "crop", "region", "threshold_pct", "is_active", "created_at")
    list_filter = ("is_active", "region")
    search_fields = ("crop", "user__name", "user__email")
    raw_id_fields = ("user", "organization")


@admin.register(PriceMoveAlert)
class PriceMoveAlertAdmin(admin.ModelAdmin):
    list_display = ("user", "crop", "region", "change_pct", "price", "price_date", "sent_on", "sms_sent", "read_at")
    list_filter = ("region", "sms_sent", "sent_on")
    search_fields = ("crop", "user__name", "user__email")
    raw_id_fields = ("user", "watch")
