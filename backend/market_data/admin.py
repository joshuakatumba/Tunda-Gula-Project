from django.contrib import admin
from .models import ReferencePrice, Category, RegionalPrice, TransportCost, CropSpoilage


@admin.register(ReferencePrice)
class ReferencePriceAdmin(admin.ModelAdmin):
    list_display = ("name", "unit", "price", "week_change", "source", "updated_at")
    list_editable = ("price", "week_change")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "examples", "color_tint", "order")
    list_editable = ("order", "color_tint")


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
