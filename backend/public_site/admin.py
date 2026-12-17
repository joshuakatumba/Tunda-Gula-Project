from django.contrib import admin

from .models import DemoRequest, NewsletterSubscriber, PlanPrice


@admin.register(PlanPrice)
class PlanPriceAdmin(admin.ModelAdmin):
    list_display = ("plan", "monthly_ugx", "yearly_ugx", "trial_days")


@admin.register(DemoRequest)
class DemoRequestAdmin(admin.ModelAdmin):
    list_display = ("organization_name", "name", "email", "phone", "org_type", "handled", "created_at")
    list_filter = ("handled", "org_type")
    search_fields = ("organization_name", "name", "email")
    list_editable = ("handled",)


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("email",)
