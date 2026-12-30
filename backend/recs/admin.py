from django.contrib import admin

from .models import ModelVersion


@admin.register(ModelVersion)
class ModelVersionAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "is_live", "promoted", "score", "live_score", "holdout_people", "verdict")
    readonly_fields = [f.name for f in ModelVersion._meta.fields]
    exclude = ("neighbours",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
