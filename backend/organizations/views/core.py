"""
Organization workspace API — /api/v1/org/…

All workspace resources are scoped by <org_slug> through OrgScopedMixin
(see permissions.py). Collection records are append-only: they can be created
and marked paid, never edited or deleted, so the purchase ledger stays auditable.
"""

import csv
import re
from datetime import date

from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from regions.filters import by_place
from accounts.permissions import is_platform_admin
from config import throttles
from config.features import FinancingGateMixin
from inventory.services import record_collection
from accounts.utils import clean_phone
from listings.models import Listing
from notifications.sms import send_sms
from orders.models import Order
from ..models import (
    BatchEvent,
    InputDistribution,
    PLAN_LIMITS,
    PLAN_ORDER,
    Project,
    AuditEvent,
    CollectionRecord,
    OrgMembership,
    Organization,
    ProjectParticipation,
    Shipment,
    TraceableBatch,
)
from ..permissions import (
    ADMIN_ROLES,
    ALL_ROLES,
    FIELD_ROLES,
    FINANCE_ROLES,
    OWNER,
    PROJECT_ROLES,
    OrgScopedMixin,
    check_plan_quota,
    record_audit,
)
from ..serializers import (
    AuditEventSerializer,
    BatchPublishSerializer,
    CollectionCentreSerializer,
    CollectionPaymentSerializer,
    CollectionRecordSerializer,
    FinancingApplicationSerializer,
    MemberInviteSerializer,
    OrganizationSerializer,
    OrgMembershipSerializer,
    OutgrowerSerializer,
    ProjectParticipationSerializer,
    ProjectSerializer,
    ShipmentSerializer,
    ShipmentStatusSerializer,
    SubscribeSerializer,
    TraceableBatchSerializer,
    TransporterSerializer,
)

MAX_OWNED_ORGS = 5


class OrgPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


def safe_cell(value):
    """Neutralise spreadsheet formula injection in exported CSV cells."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def csv_response(filename):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp.write("\ufeff")
    return resp


# ── Organizations ────────────────────────────────────────────────────


class OrganizationViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET  /org/                 my organizations
    POST /org/                 register an organization (caller becomes owner)
    GET  /org/<slug>/          profile
    PATCH /org/<slug>/         update profile (owner, manager)
    POST /org/<slug>/subscribe/  change plan (owner)
    """

    serializer_class = OrganizationSerializer
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = "slug"
    lookup_url_kwarg = "org_slug"
    lookup_value_regex = r"[-\w]+"
    http_method_names = ["get", "post", "patch", "head", "options"]
    pagination_class = None

    def get_queryset(self):
        return Organization.objects.filter(
            memberships__user=self.request.user,
            memberships__is_active=True,
        ).distinct()

    def _membership(self, org):
        return org.memberships.get(user=self.request.user, is_active=True)

    @transaction.atomic
    def perform_create(self, serializer):
        # Rules R2, R4, R5: only a farmer or cooperative account (role seller) creates an organization.
        user = self.request.user
        if is_platform_admin(user):
            raise PermissionDenied("The TundaGula admin account cannot create organizations.")
        if user.role != User.Role.SELLER:
            raise PermissionDenied("Organizations are for farmers and cooperatives. Buyers buy with their own account.")
        if serializer.validated_data.get("org_type") == Organization.OrgType.BULK_BUYER:
            raise ValidationError({"org_type": "Buyers buy with their own account, not an organization."})
        owned = OrgMembership.objects.filter(user=self.request.user, role=OWNER, is_active=True).count()
        if owned >= MAX_OWNED_ORGS:
            raise ValidationError({"detail": f"You can own at most {MAX_OWNED_ORGS} organizations."})
        org = serializer.save()
        org.apply_plan_limits(Organization.Plan.STARTER)
        org.save(update_fields=["plan", "max_members", "max_farmers"])
        OrgMembership.objects.create(organization=org, user=self.request.user, role=OWNER)
        record_audit(self.request, org, "org.created", org, f"Created {org.name}")

    def perform_update(self, serializer):
        if self._membership(serializer.instance).role not in ADMIN_ROLES:
            raise PermissionDenied("Only owners and managers can edit the organization profile.")
        before = {f: getattr(serializer.instance, f) for f in serializer.validated_data}
        org = serializer.save()
        record_audit(
            self.request, org, "org.updated", org, "Updated organization profile",
            {"before": {k: str(v) for k, v in before.items()}},
        )

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def subscribe(self, request, org_slug=None):
        org = Organization.objects.select_for_update().get(pk=self.get_object().pk)
        if self._membership(org).role != OWNER:
            raise PermissionDenied("Only the organization owner can change the plan.")
        ser = SubscribeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        plan = ser.validated_data["plan"]
        if plan == org.plan:
            raise ValidationError({"plan": "This is already your current plan."})

        if PLAN_ORDER.index(plan) > PLAN_ORDER.index(org.plan):
            # Upgrades take effect once payment is confirmed by platform staff.
            org.requested_plan = plan
            org.plan_status = Organization.PlanStatus.PENDING_PAYMENT
            org.save(update_fields=["requested_plan", "plan_status"])
            record_audit(request, org, "plan.upgrade_requested", org, f"Requested upgrade to {plan}")
            return Response(OrganizationSerializer(org, context={"request": request}).data, status=status.HTTP_202_ACCEPTED)

        limits = PLAN_LIMITS[plan]
        members = org.memberships.filter(is_active=True).count()
        farmers = org.outgrowers.filter(is_active=True).count()
        if members > limits["members"] or farmers > limits["farmers"]:
            raise ValidationError({
                "plan": f"The {plan} plan allows {limits['members']} members and {limits['farmers']} farmers. "
                        f"You have {members} members and {farmers} farmers."
            })
        previous = org.plan
        org.apply_plan_limits(plan)
        org.requested_plan = ""
        org.plan_status = Organization.PlanStatus.ACTIVE
        org.save(update_fields=["plan", "max_members", "max_farmers", "requested_plan", "plan_status"])
        record_audit(request, org, "plan.downgraded", org, f"Changed plan from {previous} to {plan}")
        return Response(OrganizationSerializer(org, context={"request": request}).data)


# ── Team ─────────────────────────────────────────────────────────────


class MemberViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    """Team members. Owners and managers manage the team; only owners grant owner or manager."""

    serializer_class = OrgMembershipSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    pagination_class = OrgPagination

    def get_queryset(self):
        return self.org.memberships.select_related("user").filter(is_active=True).order_by("joined_at")

    def _check_can_assign(self, role):
        if role in ADMIN_ROLES and self.membership.role != OWNER:
            raise PermissionDenied("Only the owner can assign the owner or manager role.")

    def _check_can_modify(self, target):
        if target.role == OWNER and self.membership.role != OWNER:
            raise PermissionDenied("Only an owner can change another owner.")

    def _check_not_last_owner(self, target):
        if target.role == OWNER and self.org.memberships.filter(role=OWNER, is_active=True).count() <= 1:
            raise ValidationError({"detail": "An organization must keep at least one owner."})

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        ser = MemberInviteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        role = ser.validated_data["role"]
        self._check_can_assign(role)

        identifier = ser.validated_data["identifier"].strip()
        target = (
            User.objects.filter(email__iexact=identifier).first()
            if "@" in identifier
            else User.objects.filter(phone=clean_phone(identifier)).first()
        )
        if not target:
            raise ValidationError({"identifier": "No TundaGula account uses this email or phone. Ask them to sign up first."})
        if is_platform_admin(target):
            raise ValidationError({"identifier": OrgMembership.ADMIN_REFUSED})
        if target.role == "buyer":
            raise ValidationError({"identifier": OrgMembership.BUYER_REFUSED})

        existing = OrgMembership.objects.filter(organization=self.org, user=target).first()
        if existing and existing.is_active:
            raise ValidationError({"identifier": "This person is already a member. Change their role instead."})
        check_plan_quota(self.org, "members")

        if existing:
            existing.role, existing.is_active = role, True
            existing.save(update_fields=["role", "is_active"])
            membership = existing
        else:
            membership = OrgMembership.objects.create(organization=self.org, user=target, role=role)
        self.audit("member.added", membership, f"Added {target.name} as {role}")
        return Response(OrgMembershipSerializer(membership).data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        target = self.get_object()
        new_role = request.data.get("role")
        if new_role not in ALL_ROLES:
            raise ValidationError({"role": "Choose a valid role."})
        self._check_can_modify(target)
        self._check_can_assign(new_role)
        if target.role == OWNER and new_role != OWNER:
            self._check_not_last_owner(target)
        old_role = target.role
        target.role = new_role
        target.save(update_fields=["role"])
        self.audit("member.role_changed", target, f"{target.user.name}: {old_role} → {new_role}")
        return Response(OrgMembershipSerializer(target).data)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        target = self.get_object()
        self._check_can_modify(target)
        self._check_not_last_owner(target)
        target.is_active = False
        target.save(update_fields=["is_active"])
        self.audit("member.removed", target, f"Removed {target.user.name}")
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── Farmers / outgrowers ─────────────────────────────────────────────


class OutgrowerViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = OutgrowerSerializer
    pagination_class = OrgPagination
    write_roles = FIELD_ROLES
    action_roles = {"destroy": ADMIN_ROLES}
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = self.org.outgrowers.filter(is_active=True)
        params = self.request.query_params
        q = params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(village__icontains=q) | Q(nin__iexact=q))
        qs = by_place(qs, params)
        if params.get("crop"):
            qs = qs.filter(primary_crop__iexact=params["crop"])
        return qs.order_by("full_name")

    def perform_create(self, serializer):
        check_plan_quota(self.org, "farmers")
        linked = User.objects.filter(phone=serializer.validated_data["phone"]).first()
        farmer = serializer.save(organization=self.org, linked_user=linked)
        self.audit("farmer.registered", farmer, f"Registered {farmer.full_name}")

    def perform_update(self, serializer):
        farmer = serializer.save()
        self.audit("farmer.updated", farmer, f"Updated {farmer.full_name}", {"fields": sorted(serializer.validated_data)})

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        self.audit("farmer.deactivated", instance, f"Deactivated {instance.full_name}")


# ── Collection centres ───────────────────────────────────────────────


class CentreViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = CollectionCentreSerializer
    pagination_class = OrgPagination
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return self.org.centres.select_related("manager").order_by("name")

    def perform_create(self, serializer):
        check_plan_quota(self.org, "centres")
        centre = serializer.save(organization=self.org, manager=self.request.user)
        self.audit("centre.created", centre, f"Created centre {centre.name}")

    def perform_update(self, serializer):
        centre = serializer.save()
        self.audit("centre.updated", centre, f"Updated centre {centre.name}")


# ── Produce collection (purchase ledger) ─────────────────────────────


class CollectionViewSet(
    OrgScopedMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = CollectionRecordSerializer
    pagination_class = OrgPagination
    write_roles = FIELD_ROLES
    action_roles = {"pay": FINANCE_ROLES}

    def get_queryset(self):
        qs = self.org.collections.select_related("outgrower", "centre", "batch", "recorded_by", "paid_by")
        params = self.request.query_params
        if params.get("payout_status") in CollectionRecord.PayoutStatus.values:
            qs = qs.filter(payout_status=params["payout_status"])
        if params.get("centre"):
            qs = qs.filter(centre_id=params["centre"])
        if params.get("outgrower"):
            qs = qs.filter(outgrower_id=params["outgrower"])
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        data = serializer.validated_data
        centre, outgrower = data["centre"], data["outgrower"]
        weight, price = data["weight_kg"], data["price_per_kg"]
        advance = data.get("advance_deducted", 0)
        gross = weight * price
        net = gross - advance
        crop_name = data["crop_name"].strip()
        category = data.get("category", "Cereals")
        grade = data.get("grade", "A")

        batch = (
            TraceableBatch.objects.select_for_update()
            .filter(organization=self.org, centre=centre, crop_name__iexact=crop_name, grade=grade,
                    remaining_kg__gt=0, is_closed=False)
            .order_by("-created_at")
            .first()
        )
        if batch:
            batch.total_kg += weight
            batch.remaining_kg += weight
            batch.save(update_fields=["total_kg", "remaining_kg"])
        else:
            batch = TraceableBatch.objects.create(
                organization=self.org, centre=centre, crop_name=crop_name, category=category,
                grade=grade, total_kg=weight, remaining_kg=weight,
            )

        rec = serializer.save(
            organization=self.org,
            crop_name=crop_name,
            batch=batch,
            recorded_by=self.request.user,
            gross_amount=gross,
            net_payable=net,
            payout_status=CollectionRecord.PayoutStatus.PENDING,
        )
        BatchEvent.objects.create(
            batch=batch, kind=BatchEvent.Kind.COLLECTED, created_by=self.request.user,
            summary=f"{weight:,} kg collected at {centre.name}",
        )
        if advance:
            self._recover_input_credit(outgrower, advance)
        # Rule V10: the kilograms go into the matching marketplace product's stock, when it is clear which one.
        record_collection(rec, by=self.request.user)
        self.audit(
            "collection.recorded", rec,
            f"{weight} kg {crop_name} from {outgrower.full_name}",
            {"weight_kg": weight, "price_per_kg": price, "net_payable": net, "batch": batch.batch_code},
        )
        message = (
            f"{self.org.name}: {weight}kg {crop_name} (grade {grade}) received at {centre.name}. "
            f"Amount due: UGX {net:,}. Ref {batch.batch_code}."
        )
        transaction.on_commit(lambda: send_sms(outgrower.phone, message))

    def _recover_input_credit(self, outgrower, amount):
        """Apply an advance deduction to the farmer's oldest outstanding input credit first."""
        remaining = amount
        open_credit = (
            InputDistribution.objects.select_for_update()
            .filter(organization=self.org, outgrower=outgrower, credit_balance__gt=0)
            .order_by("distributed_at")
        )
        for dist in open_credit:
            if remaining <= 0:
                break
            take = min(dist.credit_balance, remaining)
            dist.credit_balance -= take
            dist.save(update_fields=["credit_balance"])
            remaining -= take

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def pay(self, request, org_slug=None, pk=None):
        """Record how a farmer was paid. This records a payment; it does not move money."""
        rec = get_object_or_404(
            CollectionRecord.objects.select_for_update(of=("self",)).select_related("outgrower"),
            pk=pk, organization=self.org,
        )
        if rec.payout_status == CollectionRecord.PayoutStatus.PAID:
            raise ValidationError({"detail": "This purchase has already been marked as paid."})
        ser = CollectionPaymentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)

        rec.payout_status = CollectionRecord.PayoutStatus.PAID
        rec.payment_method = ser.validated_data["payment_method"]
        rec.payment_reference = ser.validated_data["payment_reference"]
        rec.paid_at = timezone.now()
        rec.paid_by = request.user
        rec.save(update_fields=["payout_status", "payment_method", "payment_reference", "paid_at", "paid_by"])
        self.audit(
            "collection.paid", rec, f"Paid UGX {rec.net_payable:,} to {rec.outgrower.full_name}",
            {"method": rec.payment_method, "reference": rec.payment_reference, "amount": rec.net_payable},
        )
        method_label = rec.get_payment_method_display()
        ref = f", ref {rec.payment_reference}" if rec.payment_reference else ""
        message = f"{self.org.name}: payment of UGX {rec.net_payable:,} for {rec.weight_kg}kg {rec.crop_name} recorded ({method_label}{ref})."
        phone = rec.outgrower.phone
        transaction.on_commit(lambda: send_sms(phone, message))
        return Response(CollectionRecordSerializer(rec, context=self.get_serializer_context()).data)


# ── Batches ──────────────────────────────────────────────────────────


class BatchViewSet(OrgScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = TraceableBatchSerializer
    pagination_class = OrgPagination
    action_roles = {"publish": ADMIN_ROLES, "close": ADMIN_ROLES, "events": ALL_ROLES}

    def get_queryset(self):
        qs = self.org.batches.select_related("centre", "organization")
        params = self.request.query_params
        if params.get("available") == "1":
            qs = qs.filter(remaining_kg__gt=0)
        if params.get("q"):
            qs = qs.filter(Q(batch_code__icontains=params["q"]) | Q(crop_name__icontains=params["q"]))
        return qs

    @action(detail=True, methods=["post"])
    def close(self, request, org_slug=None, pk=None):
        batch = self.get_object()
        if batch.is_closed:
            raise ValidationError({"detail": "This batch is already closed."})
        batch.is_closed = True
        batch.save(update_fields=["is_closed"])
        BatchEvent.objects.create(batch=batch, kind=BatchEvent.Kind.CLOSED, created_by=request.user,
                                  summary=f"Batch closed at {batch.total_kg:,} kg")
        self.audit("batch.closed", batch, f"Closed {batch.batch_code}")
        return Response(TraceableBatchSerializer(batch).data)

    @action(detail=True, methods=["get"])
    def events(self, request, org_slug=None, pk=None):
        batch = self.get_object()
        data = [
            {"id": e.id, "kind": e.kind, "summary": e.summary, "is_public": e.is_public, "created_at": e.created_at}
            for e in batch.events.all()
        ]
        return Response(data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def publish(self, request, org_slug=None, pk=None):
        """Publish part of a batch to the marketplace as a traceable wholesale listing."""
        if not self.org.has_feature("marketplace_selling"):
            raise PermissionDenied({"detail": "Selling on the marketplace needs the Premium plan or higher.",
                                    "code": "plan_feature_required", "feature": "marketplace_selling"})
        batch = get_object_or_404(
            TraceableBatch.objects.select_for_update(of=("self",)).select_related("centre"),
            pk=pk, organization=self.org,
        )
        ser = BatchPublishSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        qty, price = ser.validated_data["quantity"], ser.validated_data["price"]
        if qty > batch.remaining_kg:
            raise ValidationError({"quantity": f"Only {batch.remaining_kg:,} kg is left in this batch."})

        check_plan_quota(self.org, "products")
        listing = Listing.objects.create(
            seller=request.user,
            organization=self.org,
            batch=batch,
            name=batch.crop_name,
            category=batch.category,
            grade=batch.grade,
            quantity=qty,
            unit="kg",
            price=price,
            district=batch.centre.district if batch.centre else self.org.district,
            description=f"Traceable batch {batch.batch_code} from {self.org.name}",
        )
        batch.remaining_kg -= qty
        batch.save(update_fields=["remaining_kg"])
        BatchEvent.objects.create(batch=batch, kind=BatchEvent.Kind.LISTED, created_by=request.user,
                                  summary=f"{qty:,} kg listed on the TundaGula marketplace")
        self.audit(
            "batch.published", batch, f"Listed {qty:,} kg of {batch.batch_code} at UGX {price:,}/kg",
            {"listing_id": listing.id, "quantity": qty, "price": price},
        )
        return Response(
            {"listing_id": listing.id, "batch": TraceableBatchSerializer(batch).data},
            status=status.HTTP_201_CREATED,
        )


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
@throttle_classes([throttles.Trace])
def trace_batch_public(request, batch_code):
    """Public traceability record. Contains no farmer names, phones or exact locations."""
    batch = (
        TraceableBatch.objects.select_related("organization", "centre")
        .prefetch_related("collections__outgrower", "shipments__transporter", "events", "inspections")
        .filter(batch_code=batch_code)
        .first()
    )
    if not batch:
        return Response({"detail": "Batch not found."}, status=status.HTTP_404_NOT_FOUND)
    collections = list(batch.collections.all())
    districts = sorted({c.outgrower.district for c in collections if c.outgrower and c.outgrower.district})
    dates = [c.collected_at for c in collections]
    shipments = [
        {
            "origin": s.origin,
            "destination": s.destination,
            "status": s.status,
            "dispatched_at": s.dispatched_at,
            "delivered_at": s.delivered_at,
        }
        for s in batch.shipments.all()
    ]
    return Response({
        "batch_code": batch.batch_code,
        "organization": batch.organization.name,
        "organization_verified": batch.organization.is_verified,
        "org_type": batch.organization.org_type,
        "crop_name": batch.crop_name,
        "category": batch.category,
        "grade": batch.grade,
        "total_kg": batch.total_kg,
        "centre": batch.centre.name if batch.centre else None,
        "district": batch.centre.district if batch.centre else batch.organization.district,
        "farmer_count": len({c.outgrower_id for c in collections}),
        "source_districts": districts,
        "first_collected_at": min(dates) if dates else None,
        "last_collected_at": max(dates) if dates else None,
        "shipments": shipments,
        "events": [
            {"kind": e.kind, "summary": e.summary, "created_at": e.created_at}
            for e in batch.events.filter(is_public=True)
        ],
        "inspections": [
            {"result": i.result, "grade": i.grade, "moisture_pct": i.moisture_pct,
             "foreign_matter_pct": i.foreign_matter_pct, "inspected_at": i.inspected_at}
            for i in batch.inspections.all()
        ],
        "branding": (
            {"logo": request.build_absolute_uri(batch.organization.logo.url) if batch.organization.logo else None,
             "color": batch.organization.brand_color or None}
            if batch.organization.has_feature("trace_branding") else None
        ),
        "created_at": batch.created_at,
    })


# ── Projects ─────────────────────────────────────────────────────────


class ProjectViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = ProjectSerializer
    pagination_class = OrgPagination
    write_roles = PROJECT_ROLES
    action_roles = {"participants": ALL_ROLES, "report": ALL_ROLES}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        if self.request.method in permissions.SAFE_METHODS and self.action in ("list", "retrieve", "participants", "report"):
            return Project.objects.filter(Q(organization=self.org) | Q(partner_orgs=self.org)).distinct().order_by("-created_at")
        return self.org.projects.all().order_by("-created_at")

    def perform_create(self, serializer):
        if not self.org.has_feature("projects_create"):
            raise PermissionDenied({"detail": "Creating projects needs the Premium plan or higher.",
                                    "code": "plan_feature_required", "feature": "projects_create"})
        proj = serializer.save(organization=self.org)
        self.audit("project.created", proj, f"Created project {proj.title}")

    def perform_update(self, serializer):
        proj = serializer.save()
        self.audit("project.updated", proj, f"Updated project {proj.title}")

    @action(detail=True, methods=["get", "post"])
    def participants(self, request, org_slug=None, pk=None):
        proj = self.get_object()
        if request.method == "GET":
            qs = proj.participants.select_related("outgrower").order_by("outgrower__full_name")
            return Response(ProjectParticipationSerializer(qs, many=True, context=self.get_serializer_context()).data)

        if self.membership.role not in FIELD_ROLES:
            raise PermissionDenied("Your role cannot update project participants.")
        ser = ProjectParticipationSerializer(data=request.data, context=self.get_serializer_context())
        ser.is_valid(raise_exception=True)
        part, created = ProjectParticipation.objects.update_or_create(
            project=proj,
            outgrower=ser.validated_data["outgrower"],
            defaults={
                "trained": ser.validated_data.get("trained", False),
                "inputs_received": ser.validated_data.get("inputs_received", False),
                "notes": ser.validated_data.get("notes", ""),
            },
        )
        self.audit("project.participant_saved", part, f"{part.outgrower.full_name} in {proj.title}")
        return Response(
            ProjectParticipationSerializer(part, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="report.csv")
    def report(self, request, org_slug=None, pk=None):
        proj = self.get_object()
        resp = csv_response(f"project-{proj.id}-report.csv")
        w = csv.writer(resp)
        w.writerow(["Project", safe_cell(proj.title), "Partner", safe_cell(proj.donor_or_partner)])
        w.writerow(["Target farmers", proj.target_farmers, "Generated", timezone.localtime().strftime("%Y-%m-%d %H:%M")])
        w.writerow([])
        w.writerow(["Farmer", "District", "Village", "Trained", "Inputs received", "Notes"])
        for p in proj.participants.select_related("outgrower").order_by("outgrower__full_name"):
            o = p.outgrower
            w.writerow([
                safe_cell(o.full_name), safe_cell(o.district), safe_cell(o.village),
                "Yes" if p.trained else "No", "Yes" if p.inputs_received else "No", safe_cell(p.notes),
            ])
        return resp


# ── Logistics ────────────────────────────────────────────────────────


class TransporterViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = TransporterSerializer
    pagination_class = OrgPagination
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return self.org.transporters.filter(is_active=True).order_by("company_or_driver")

    def perform_create(self, serializer):
        tr = serializer.save(organization=self.org)
        self.audit("transporter.added", tr, f"Added transporter {tr.company_or_driver}")

    def perform_update(self, serializer):
        tr = serializer.save()
        self.audit("transporter.updated", tr, f"Updated transporter {tr.company_or_driver}")

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        self.audit("transporter.deactivated", instance, f"Deactivated {instance.company_or_driver}")


class ShipmentViewSet(
    OrgScopedMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = ShipmentSerializer
    pagination_class = OrgPagination
    write_roles = FIELD_ROLES

    def get_queryset(self):
        return self.org.shipments.select_related("transporter", "batch")

    def perform_create(self, serializer):
        sh = serializer.save(organization=self.org)
        self.audit("shipment.created", sh, f"{sh.origin} → {sh.destination}")

    @action(detail=True, methods=["post"], url_path="status")
    @transaction.atomic
    def set_status(self, request, org_slug=None, pk=None):
        sh = get_object_or_404(Shipment.objects.select_for_update(), pk=pk, organization=self.org)
        ser = ShipmentStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        new_status = ser.validated_data["status"]
        if not sh.can_move_to(new_status):
            raise ValidationError({"status": f"A shipment that is {sh.get_status_display().lower()} cannot move to {new_status}."})
        previous = sh.status
        sh.status = new_status
        now = timezone.now()
        if new_status == Shipment.Status.PICKED_UP and not sh.dispatched_at:
            sh.dispatched_at = now
        if new_status == Shipment.Status.DELIVERED:
            sh.delivered_at = now
            sh.dispatched_at = sh.dispatched_at or now
            sh.received_by = ser.validated_data["received_by"].strip()
            sh.delivery_note = ser.validated_data.get("delivery_note", "").strip()
        sh.save(update_fields=["status", "dispatched_at", "delivered_at", "received_by", "delivery_note"])
        if sh.batch_id:
            BatchEvent.objects.create(
                batch_id=sh.batch_id, kind=BatchEvent.Kind.SHIPPED, created_by=request.user,
                summary=f"{sh.get_status_display()}: {sh.origin} → {sh.destination}",
            )
        self.audit("shipment.status", sh, f"{previous} → {new_status}")
        return Response(ShipmentSerializer(sh, context=self.get_serializer_context()).data)


# ── Financing ────────────────────────────────────────────────────────


class FinancingViewSet(
    FinancingGateMixin,
    OrgScopedMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = FinancingApplicationSerializer
    pagination_class = OrgPagination
    read_roles = FINANCE_ROLES
    write_roles = FINANCE_ROLES

    def get_queryset(self):
        return self.org.financing_apps.all()

    def perform_create(self, serializer):
        org = self.org
        col = org.collections.aggregate(total_kg=Sum("weight_kg"), total_ugx=Sum("gross_amount"))
        paid = org.collections.filter(payout_status=CollectionRecord.PayoutStatus.PAID).aggregate(total=Sum("net_payable"))
        snapshot = {
            "captured_at": timezone.now().isoformat(),
            "active_farmers": org.outgrowers.filter(is_active=True).count(),
            "collection_records": org.collections.count(),
            "total_collected_kg": col["total_kg"] or 0,
            "total_purchases_ugx": col["total_ugx"] or 0,
            "total_paid_to_farmers_ugx": paid["total"] or 0,
            "batches": org.batches.count(),
            "delivered_shipments": org.shipments.filter(status=Shipment.Status.DELIVERED).count(),
            "org_verified": org.is_verified,
        }
        product = serializer.validated_data.get("product")
        app = serializer.save(
            organization=org, evidence_snapshot=snapshot,
            financier=product.financier if product else None,
            partner_financier=product.financier.name if product else serializer.validated_data.get("partner_financier", ""),
        )
        self.audit("financing.submitted", app, f"Requested UGX {app.requested_amount:,}")


# ── Audit log & reports ──────────────────────────────────────────────


class AuditEventViewSet(OrgScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditEventSerializer
    pagination_class = OrgPagination
    read_roles = ADMIN_ROLES

    def get_queryset(self):
        return AuditEvent.objects.filter(organization=self.org).select_related("actor")


MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


class OrgInvoiceView(OrgScopedMixin, APIView):
    """GET /org/<slug>/invoice.csv?month=YYYY-MM — consolidated monthly purchase statement."""

    read_roles = FINANCE_ROLES

    def get(self, request, org_slug=None):
        month = request.query_params.get("month") or timezone.localdate().strftime("%Y-%m")
        match = MONTH_RE.match(month)
        if not match or not 1 <= int(match.group(2)) <= 12:
            raise ValidationError({"month": "Use the format YYYY-MM."})
        year, mon = int(match.group(1)), int(match.group(2))
        start = date(year, mon, 1)
        end = date(year + (mon == 12), mon % 12 + 1, 1)

        orders = (
            Order.objects.filter(organization=self.org, placed_at__date__gte=start, placed_at__date__lt=end)
            .select_related("seller")
            .order_by("placed_at")
        )
        resp = csv_response(f"{self.org.slug}-statement-{month}.csv")
        w = csv.writer(resp)
        w.writerow(["Statement", safe_cell(self.org.name), "TIN/Reg", safe_cell(self.org.tin_or_reg_no), "Month", month])
        w.writerow([])
        w.writerow(["Order", "Date", "Supplier", "Item", "Qty", "Unit", "Unit price (UGX)", "Subtotal (UGX)", "Delivery (UGX)", "Total (UGX)", "Status"])
        grand = 0
        for o in orders:
            line_total = o.total + o.delivery_fee
            grand += line_total
            w.writerow([
                f"ORD-{o.id}", timezone.localtime(o.placed_at).strftime("%Y-%m-%d"),
                safe_cell(o.seller.name), safe_cell(o.item_name), o.quantity, o.unit,
                o.price_per_unit, o.total, o.delivery_fee, line_total, o.status,
            ])
        w.writerow([])
        w.writerow(["", "", "", "", "", "", "", "", "", grand, "Grand total"])
        record_audit(request, self.org, "report.statement_exported", summary=f"Statement {month}")
        return resp
