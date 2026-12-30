from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .districts import REGION_LABELS, REGIONS, districts_in


@method_decorator(cache_page(3600), name="dispatch")
class RegionListView(APIView):
    """GET /api/v1/regions/ — the four regions and their districts. The frontend's only district list."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response([{"slug": r, "name": REGION_LABELS[r], "districts": districts_in(r)} for r in REGIONS])
