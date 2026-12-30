"""
Public website API — /api/v1/public/…  (no sign-in needed)

Pricing comes from PlanPrice rows that staff edit in the admin; the feature
lists come from the same PLAN_FEATURES map the workspace enforces, so the
pricing page can never promise a feature the plan does not unlock.
"""

from django.core.cache import cache
from django.db import IntegrityError
from django.db.models import Count, Sum
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config import throttles
from config.features import financing_enabled, public_flags
from listings.models import Listing
from organizations.models import PLAN_LIMITS, PLAN_ORDER, CollectionRecord, Organization, Outgrower, features_for

from .models import DemoRequest, NewsletterSubscriber, PlanPrice

STATS_KEY = "public:impact-stats"


class FeaturesView(APIView):
    """GET /public/features/ — which switched features the app may show (financing, ussd)."""
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response(public_flags())


class PlansView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        prices = {p.plan: p for p in PlanPrice.objects.all()}
        out = []
        for plan in PLAN_ORDER:
            price = prices.get(plan)
            out.append({
                "plan": plan,
                "monthly_ugx": price.monthly_ugx if price else None,
                "yearly_ugx": price.yearly_ugx if price else None,
                "trial_days": price.trial_days if price else 0,
                "features": sorted(f for f in features_for(plan) if f != "financing" or financing_enabled()),
                "limits": PLAN_LIMITS.get(plan, {}),
            })
        return Response(out)


class ImpactStatsView(APIView):
    """Aggregate, anonymous platform figures for the landing page. Cached for 15 minutes."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        data = cache.get(STATS_KEY)
        if data is None:
            farmers = Outgrower.objects.filter(is_active=True)
            data = {
                "organizations": Organization.objects.count(),
                "farmers": farmers.count(),
                "women_farmers": farmers.filter(gender=Outgrower.Gender.FEMALE).count(),
                "districts": farmers.values("district").distinct().count(),
                "tonnes_collected": round((CollectionRecord.objects.aggregate(kg=Sum("weight_kg", default=0))["kg"]) / 1000, 1),
                "paid_to_farmers_ugx": CollectionRecord.objects.filter(
                    payout_status=CollectionRecord.PayoutStatus.PAID).aggregate(v=Sum("net_payable", default=0))["v"],
                "products_listed": Listing.objects.filter(is_active=True).count(),
                "categories": list(Listing.objects.filter(is_active=True).values("category")
                                   .annotate(count=Count("id")).order_by("-count")[:8]),
            }
            cache.set(STATS_KEY, data, 60 * 15)
        return Response(data)


class DemoRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = DemoRequest
        fields = ["name", "organization_name", "org_type", "email", "phone", "message"]

    def validate_org_type(self, v):
        if v and v not in Organization.OrgType.values:
            raise serializers.ValidationError("Choose an organization type.")
        return v


class DemoRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [throttles.PublicForm]

    def post(self, request):
        s = DemoRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response({"detail": "Thank you. Our team will contact you within two working days."},
                        status=status.HTTP_201_CREATED)


class NewsletterView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [throttles.PublicForm]

    def post(self, request):
        email = serializers.EmailField().run_validation(request.data.get("email"))
        try:
            NewsletterSubscriber.objects.update_or_create(email=email.lower(), defaults={"is_active": True})
        except IntegrityError:
            pass
        # Same answer whether or not the address was already subscribed.
        return Response({"detail": "You are subscribed."}, status=status.HTTP_201_CREATED)
