from django.contrib import admin
from django.utils import timezone

from django.core.cache import cache

from .models import TranslationCorrection, ViciMiss, ViciSynonym


@admin.register(TranslationCorrection)
class TranslationCorrectionAdmin(admin.ModelAdmin):
    """Review queue. Approved corrections are shared with every organization and used for training."""

    list_display = ["source_text", "target", "machine_text", "corrected_text", "engine", "status", "created_at"]
    list_filter = ["status", "target", "engine"]
    search_fields = ["source_text", "corrected_text"]
    readonly_fields = ["engine", "created_by", "reviewed_by", "reviewed_at", "created_at"]
    actions = ["approve", "reject"]
    fieldsets = [
        (None, {
            "description": "Approve only if the translation is right and the text names no person, business or amount "
                           "that could identify someone. Edit those out first: approved text is shared with every "
                           "organization and used to train the translation model.",
            "fields": ["source_text", "target", "machine_text", "corrected_text", "status"],
        }),
        ("History", {"fields": ["engine", "created_by", "created_at", "reviewed_by", "reviewed_at"]}),
    ]

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data:
            obj.reviewed_by, obj.reviewed_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)

    def _review(self, request, queryset, status):
        n = queryset.update(status=status, reviewed_by=request.user, reviewed_at=timezone.now())
        self.message_user(request, f"{n} correction(s) {status}.")

    @admin.action(description="Approve: correct, and contains nothing personal", permissions=["change"])
    def approve(self, request, queryset):
        self._review(request, queryset, TranslationCorrection.Status.APPROVED)

    @admin.action(description="Reject", permissions=["change"])
    def reject(self, request, queryset):
        self._review(request, queryset, TranslationCorrection.Status.REJECTED)


@admin.register(ViciSynonym)
class ViciSynonymAdmin(admin.ModelAdmin):
    """Words Vici should read as a request. Proposed by `manage.py vici_improve`; used only once approved."""

    list_display = ["phrase", "intent", "seen", "example", "status"]
    list_filter = ["status", "intent"]
    search_fields = ["phrase", "example"]
    readonly_fields = ["seen", "example", "reviewed_by", "created_at"]
    actions = ["approve", "reject"]

    def _review(self, request, queryset, status):
        n = queryset.update(status=status, reviewed_by=request.user)
        cache.delete("vici:synonyms")
        self.message_user(request, f"{n} phrase(s) {status}.")

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data:
            obj.reviewed_by = request.user
        super().save_model(request, obj, form, change)
        cache.delete("vici:synonyms")

    @admin.action(description="Approve: Vici reads these words as this request", permissions=["change"])
    def approve(self, request, queryset):
        self._review(request, queryset, ViciSynonym.Status.APPROVED)

    @admin.action(description="Reject", permissions=["change"])
    def reject(self, request, queryset):
        self._review(request, queryset, ViciSynonym.Status.REJECTED)


@admin.register(ViciMiss)
class ViciMissAdmin(admin.ModelAdmin):
    list_display = ["created_at", "kind", "lang", "text", "intent", "earlier_intent"]
    list_filter = ["kind", "lang"]
    search_fields = ["text", "earlier"]
    readonly_fields = [f.name for f in ViciMiss._meta.fields]
