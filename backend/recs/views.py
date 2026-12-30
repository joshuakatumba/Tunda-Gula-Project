"""
"For you" API — /api/v1/recs/…

  GET  for-you/?limit=12&region=   a ranked list for the person asking (anyone)
  POST tap/                        {"rec": "<rec_id>", "slot": 0, "listing": 12}: a recommended product was opened
  GET  versions/                   the admin: every trained version, its score and the referee's verdict
"""

import re

from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin
from activity.models import Event
from activity.record import record, visitor_of
from config import throttles
from listings.models import Listing
from trade.serializers import ListingCardSerializer

from .models import ModelVersion
from .serve import recommend

REC_ID = re.compile(r"^[0-9a-f]{32}$")
MAX_ITEMS = 24


class RecsLimit(throttles.PerMember):
    scope = "recs"


class TapLimit(throttles.PerMember):
    scope = "activity"


class ForYouView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [RecsLimit]

    def get(self, request):
        try:
            limit = max(1, min(int(request.query_params.get("limit") or 12), MAX_ITEMS))
        except ValueError:
            limit = 12
        found = recommend(request, limit=limit, region=request.query_params.get("region") or None)
        cards = ListingCardSerializer(found["items"], many=True, context={"request": request}).data
        for slot, (card, listing) in enumerate(zip(cards, found["items"])):
            card["slot"] = slot
            card["seller"] = listing.seller_id
            card["description"] = listing.description
        return Response({"rec_id": found["rec_id"], "version": found["version"], "items": cards})


class TapView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [TapLimit]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        rec_id = str(data.get("rec") or "")
        try:
            slot = int(data.get("slot"))
            listing_id = int(data.get("listing"))
        except (TypeError, ValueError):
            return Response({"saved": 0}, status=status.HTTP_202_ACCEPTED)
        listing = Listing.objects.filter(pk=listing_id).only("id", "category", "district").first()
        if not REC_ID.match(rec_id) or not 0 <= slot < MAX_ITEMS or listing is None:
            return Response({"saved": 0}, status=status.HTTP_202_ACCEPTED)
        shown = Event.objects.filter(kind=Event.Kind.REC_SHOWN, rec_id=rec_id, listing_id=listing_id, slot=slot)
        if request.user and request.user.is_authenticated:
            shown = shown.filter(user=request.user)
        else:
            shown = shown.filter(user__isnull=True, visitor_id=visitor_of(request) or "-")
        if not shown.exists():  # only a list we really showed, to this same person
            return Response({"saved": 0}, status=status.HTTP_202_ACCEPTED)
        saved = record(request, Event.Kind.REC_TAP, listing=listing, rec_id=rec_id, slot=slot)
        return Response({"saved": saved}, status=status.HTTP_202_ACCEPTED)


class VersionsView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        rows = ModelVersion.objects.defer("neighbours")[:30]
        return Response([{
            "id": v.pk, "created_at": v.created_at, "weights": v.weights, "score": v.score,
            "live_score": v.live_score, "holdout_people": v.holdout_people, "holdout_days": v.holdout_days,
            "is_live": v.is_live, "promoted": v.promoted, "verdict": v.verdict,
        } for v in rows])
