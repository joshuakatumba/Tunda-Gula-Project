from django.contrib import admin

from .models import JobRun


@admin.register(JobRun)
class JobRunAdmin(admin.ModelAdmin):
    list_display = ("name", "day", "ok", "manual", "started_at", "finished_at")
    list_filter = ("name", "ok", "manual")
    readonly_fields = ("name", "day", "ok", "manual", "started_at", "finished_at", "output")

    def has_add_permission(self, request):
        return False
