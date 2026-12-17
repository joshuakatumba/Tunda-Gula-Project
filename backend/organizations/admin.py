from django.contrib import admin, messages
from django.utils import timezone

from .permissions import record_audit

from .models import (
    AuditEvent,
    BatchEvent,
    Customer,
    FinancingProduct,
    Inspection,
    InputDistribution,
    InputItem,
    InputStockMovement,
    OrgDocument,
    PayoutRun,
    ProcurementOrder,
    ProjectActivity,
    ServiceListing,
    ServiceRequest,
    SettlementAccount,
    CollectionCentre,
    CollectionRecord,
    FinancingApplication,
    OrgMembership,
    Organization,
    Outgrower,
    Project,
    Shipment,
    TraceableBatch,
    Transporter,
)


class MembershipInline(admin.TabularInline):
    model = OrgMembership
    extra = 0
    autocomplete_fields = ["user"]


def _audit(request, org, action, summary):
    AuditEvent.objects.create(organization=org, actor=request.user, action=action, summary=summary,
                              data={"via": "admin", "at": timezone.now().isoformat()})


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "org_type", "district", "plan", "plan_status", "requested_plan", "is_verified", "created_at"]
    list_filter = ["org_type", "plan", "plan_status", "is_verified", "district"]
    search_fields = ["name", "slug", "tin_or_reg_no", "phone", "email"]
    readonly_fields = ["slug", "created_at"]
    inlines = [MembershipInline]
    actions = ["activate_requested_plan", "mark_verified"]

    @admin.action(description="Activate requested plan (payment confirmed)")
    def activate_requested_plan(self, request, queryset):
        done = 0
        for org in queryset.exclude(requested_plan=""):
            previous = org.plan
            org.apply_plan_limits(org.requested_plan)
            org.requested_plan = ""
            org.plan_status = Organization.PlanStatus.ACTIVE
            org.save(update_fields=["plan", "max_members", "max_farmers", "requested_plan", "plan_status"])
            _audit(request, org, "plan.activated", f"Plan {previous} → {org.plan} activated by staff")
            done += 1
        self.message_user(request, f"Activated {done} plan upgrade(s).", messages.SUCCESS)

    @admin.action(description="Mark as KYB verified")
    def mark_verified(self, request, queryset):
        for org in queryset.filter(is_verified=False):
            org.is_verified = True
            org.save(update_fields=["is_verified"])
            _audit(request, org, "org.verified", "Organization verified by staff")
        self.message_user(request, "Selected organizations marked verified.", messages.SUCCESS)


@admin.register(Outgrower)
class OutgrowerAdmin(admin.ModelAdmin):
    list_display = ["full_name", "organization", "phone", "district", "primary_crop", "is_active"]
    list_filter = ["is_active", "district"]
    search_fields = ["full_name", "phone", "nin", "organization__name"]


@admin.register(CollectionRecord)
class CollectionRecordAdmin(admin.ModelAdmin):
    list_display = ["id", "organization", "outgrower", "crop_name", "weight_kg", "net_payable", "payout_status", "collected_at"]
    list_filter = ["payout_status", "payment_method"]
    search_fields = ["outgrower__full_name", "organization__name", "payment_reference", "batch__batch_code"]

    # The purchase ledger is append-only: staff can inspect but not alter it.
    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ["created_at", "organization", "actor", "action", "summary"]
    list_filter = ["action"]
    search_fields = ["organization__name", "summary", "actor__name"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (CollectionCentre, TraceableBatch, Project, Transporter, Shipment, FinancingApplication,
              Customer, Inspection, ProcurementOrder, PayoutRun, InputItem, InputStockMovement, InputDistribution,
              BatchEvent, FinancingProduct, ProjectActivity, ServiceListing, ServiceRequest, SettlementAccount):
    admin.site.register(model)


@admin.register(OrgDocument)
class OrgDocumentAdmin(admin.ModelAdmin):
    """KYC review: staff approve or reject uploaded documents."""

    list_display = ("organization", "doc_type", "status", "expires_at", "created_at")
    list_filter = ("status", "doc_type")
    search_fields = ("organization__name",)
    actions = ["approve", "reject"]

    @admin.action(description="Approve selected documents")
    def approve(self, request, queryset):
        for doc in queryset:
            doc.status = OrgDocument.Status.APPROVED
            doc.save(update_fields=["status"])
            record_audit(request, doc.organization, "kyc.approved", doc, f"{doc.get_doc_type_display()} approved")

    @admin.action(description="Reject selected documents")
    def reject(self, request, queryset):
        for doc in queryset:
            doc.status = OrgDocument.Status.REJECTED
            doc.save(update_fields=["status"])
            record_audit(request, doc.organization, "kyc.rejected", doc, f"{doc.get_doc_type_display()} rejected")
