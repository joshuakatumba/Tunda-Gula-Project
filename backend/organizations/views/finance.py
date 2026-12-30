"""Financing, project activities and services (Phase 5)."""

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from config.features import FinancingGateMixin
from notifications.sms import send_sms
from regions.filters import by_place
from ..models import (
    FinancingApplication,
    FinancingProduct,
    OrgMembership,
    Organization,
    Project,
    ServiceListing,
    ServiceRequest,
)
from ..permissions import ALL_ROLES, FINANCE_ROLES, PROJECT_ROLES, OrgScopedMixin, record_audit
from ..serializers import (
    FinancingApplicationSerializer,
    FinancingDecisionSerializer,
    FinancingProductSerializer,
    ProjectActivitySerializer,
    ServiceListingSerializer,
    ServiceRequestSerializer,
)
from .core import OrgPagination


def _require_financier(org):
    if org.org_type != Organization.OrgType.FINANCIER:
        raise PermissionDenied("Only financier organizations can manage financing products and decisions.")


class FinancingProductViewSet(FinancingGateMixin, OrgScopedMixin, viewsets.ModelViewSet):
    """A financier's own products."""

    serializer_class = FinancingProductSerializer
    pagination_class = OrgPagination
    read_roles = FINANCE_ROLES
    write_roles = FINANCE_ROLES
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return FinancingProduct.objects.filter(financier=self.org).select_related("financier")

    def perform_create(self, serializer):
        _require_financier(self.org)
        p = serializer.save(financier=self.org)
        self.audit("financing_product.created", p, f"Created product {p.name}")

    def perform_update(self, serializer):
        p = serializer.save()
        self.audit("financing_product.updated", p, f"Updated product {p.name}")


class FinancierDirectoryView(FinancingGateMixin, generics.ListAPIView):
    """GET /org/financiers/ — active financing products from all financiers, for applicants."""

    serializer_class = FinancingProductSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = OrgPagination

    def get_queryset(self):
        qs = FinancingProduct.objects.filter(is_active=True, financier__plan_status="active").select_related("financier")
        kind = self.request.query_params.get("kind")
        if kind:
            qs = qs.filter(kind=kind)
        return qs


class ReceivedApplicationViewSet(FinancingGateMixin, OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Applications addressed to this financier."""

    serializer_class = FinancingApplicationSerializer
    pagination_class = OrgPagination
    read_roles = FINANCE_ROLES
    write_roles = FINANCE_ROLES

    def get_queryset(self):
        _require_financier(self.org)
        qs = FinancingApplication.objects.filter(financier=self.org).select_related("organization", "product")
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def decide(self, request, org_slug=None, pk=None):
        app = get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=pk)
        if app.status in (FinancingApplication.Status.APPROVED, FinancingApplication.Status.DECLINED):
            raise ValidationError({"detail": "A decision has already been made on this application."})
        ser = FinancingDecisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        app.status = ser.validated_data["status"]
        app.decision_note = ser.validated_data["decision_note"].strip()
        if app.status in (FinancingApplication.Status.APPROVED, FinancingApplication.Status.DECLINED):
            app.decided_at, app.decided_by = timezone.now(), request.user
        app.save(update_fields=["status", "decision_note", "decided_at", "decided_by"])
        self.audit("financing.decided", app, f"{app.organization.name}: {app.status}")
        record_audit(request, app.organization, "financing.status_changed", app,
                     f"{self.org.name} marked the application {app.get_status_display().lower()}")
        applicant_phone = app.organization.phone
        if applicant_phone and app.status in ("approved", "declined"):
            msg = f"{self.org.name}: your financing request of UGX {app.requested_amount:,} was {app.status}."
            transaction.on_commit(lambda: send_sms(applicant_phone, msg))
        return Response(self.get_serializer(app).data)


class ProjectActivityViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    serializer_class = ProjectActivitySerializer
    pagination_class = OrgPagination
    write_roles = PROJECT_ROLES
    read_roles = ALL_ROLES
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def _project(self):
        return get_object_or_404(
            Project.objects.filter(Q(organization=self.org) | Q(partner_orgs=self.org)).distinct(),
            pk=self.kwargs["project_pk"],
        )

    def get_queryset(self):
        return self._project().activities.prefetch_related("attendees")

    def perform_create(self, serializer):
        project = self._project()
        if project.organization_id != self.org.id:
            raise PermissionDenied("Only the project owner can record activities.")
        act = serializer.save(project=project, created_by=self.request.user)
        self.audit("project.activity", act, f"{project.title}: {act.title}")

    def perform_update(self, serializer):
        if serializer.instance.project.organization_id != self.org.id:
            raise PermissionDenied("Only the project owner can edit activities.")
        serializer.save()

    def perform_destroy(self, instance):
        if instance.project.organization_id != self.org.id:
            raise PermissionDenied("Only the project owner can delete activities.")
        self.audit("project.activity_deleted", instance, instance.title)
        instance.delete()


class ServiceViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    """Services this organization offers."""

    serializer_class = ServiceListingSerializer
    pagination_class = OrgPagination
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return self.org.services.filter(is_active=True)

    def perform_create(self, serializer):
        svc = serializer.save(organization=self.org)
        self.audit("service.created", svc, f"Listed service {svc.title}")

    def perform_update(self, serializer):
        svc = serializer.save()
        self.audit("service.updated", svc, f"Updated service {svc.title}")

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])
        self.audit("service.removed", instance, f"Removed service {instance.title}")


class ReceivedServiceRequestViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = ServiceRequestSerializer
    pagination_class = OrgPagination

    def get_queryset(self):
        qs = ServiceRequest.objects.filter(service__organization=self.org).select_related("service", "requester", "service__organization")
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def respond(self, request, org_slug=None, pk=None):
        req = get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=pk)
        new_status = request.data.get("status")
        if new_status not in ServiceRequest.FLOW.get(req.status, set()):
            raise ValidationError({"status": f"A {req.status} request cannot become {new_status}."})
        req.status = new_status
        req.response_note = str(request.data.get("response_note", ""))[:500]
        req.save(update_fields=["status", "response_note"])
        self.audit("service_request.updated", req, f"{req.service.title}: {new_status}")
        phone = req.requester.phone
        msg = f"{self.org.name}: your request for {req.service.title} is {new_status}."
        transaction.on_commit(lambda: send_sms(phone, msg))
        return Response(self.get_serializer(req).data)


class ServiceDirectoryView(generics.ListAPIView):
    """GET /org/services/ — public catalogue of services."""

    serializer_class = ServiceListingSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = OrgPagination

    def get_queryset(self):
        qs = ServiceListing.objects.filter(is_active=True).select_related("organization")
        p = self.request.query_params
        if p.get("category"):
            qs = qs.filter(category=p["category"])
        qs = by_place(qs, p)
        if p.get("q"):
            qs = qs.filter(Q(title__icontains=p["q"]) | Q(description__icontains=p["q"]))
        return qs


class ServiceRequestCreateView(generics.CreateAPIView):
    """POST /org/services/<id>/request/ — ask a provider for a service."""

    serializer_class = ServiceRequestSerializer
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def perform_create(self, serializer):
        service = get_object_or_404(ServiceListing, pk=self.kwargs["pk"], is_active=True)
        org_slug = self.request.data.get("requester_org")
        requester_org = None
        if org_slug:
            m = OrgMembership.objects.filter(organization__slug=org_slug, user=self.request.user, is_active=True).first()
            if not m:
                raise ValidationError({"requester_org": "You are not a member of that organization."})
            requester_org = m.organization
        if requester_org and requester_org.pk == service.organization_id:
            raise ValidationError({"detail": "You cannot request your own service."})
        req = serializer.save(service=service, requester=self.request.user, requester_org=requester_org)
        record_audit(self.request, service.organization, "service_request.received", req,
                     f"Request for {service.title} from {self.request.user.name}")
        phone = service.organization.phone
        if phone:
            msg = f"TundaGula: new request for {service.title} from {self.request.user.name}. Open your workspace to respond."
            transaction.on_commit(lambda: send_sms(phone, msg))


class MyServiceRequestsView(generics.ListAPIView):
    serializer_class = ServiceRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = OrgPagination

    def get_queryset(self):
        return ServiceRequest.objects.filter(requester=self.request.user).select_related("service", "service__organization", "requester")

