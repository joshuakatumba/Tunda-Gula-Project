"""
Activity API — /api/v1/activity/…

  POST events/   the browser sends page and feature use, in batches (anyone; the admin is not recorded)
  GET  summary/  the admin's summaries for a date range: ?start=YYYY-MM-DD&end=YYYY-MM-DD
"""

from datetime import date, datetime, time, timedelta

from django.db.models import Avg, Count, F
from django.db.models.functions import Collate
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPlatformAdmin
from config import throttles

from .models import Event
from .record import KAMPALA, record_batch

DEFAULT_DAYS = 30
MAX_DAYS = 366
TOP = 20


def plain(field):
    """Sort text by its characters, the same on every server, whatever the database's language."""
    return Collate(F(field), "C")


class ActivityLimit(throttles.PerMember):
    scope = "activity"


class EventBatchView(APIView):
    """{"events": [{"kind": "page", "name": "/market"}, {"kind": "feature", "name": "vici.open"}]}"""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [ActivityLimit]

    def post(self, request):
        items = request.data.get("events") if isinstance(request.data, dict) else None
        saved = record_batch(request, items if isinstance(items, list) else [])
        return Response({"saved": saved}, status=status.HTTP_202_ACCEPTED)


def parse_range(params):
    """The Kampala dates asked for, both included. Refuses a bad or too-long range."""

    def day(key):
        raw = params.get(key)
        if not raw:
            return None
        try:
            return date.fromisoformat(raw)
        except ValueError:
            raise ValidationError({key: "Use a date like 2026-01-31."})

    end = day("end") or timezone.localtime(timezone.now(), KAMPALA).date()
    start = day("start") or end - timedelta(days=DEFAULT_DAYS - 1)
    if start > end:
        raise ValidationError({"start": "The start date must be on or before the end date."})
    if (end - start).days + 1 > MAX_DAYS:
        raise ValidationError({"start": f"Choose at most {MAX_DAYS} days."})
    return start, end


def events_between(start, end):
    since = datetime.combine(start, time.min, tzinfo=KAMPALA)
    until = datetime.combine(end + timedelta(days=1), time.min, tzinfo=KAMPALA)
    return Event.objects.filter(created_at__gte=since, created_at__lt=until)


class SummaryView(APIView):
    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        start, end = parse_range(request.query_params)
        return Response(summarize(start, end))


def summarize(start, end):
    """The activity summary for these Kampala dates. Also used by the admin's control room."""
    events = events_between(start, end).order_by()
    searches = events.filter(kind=Event.Kind.SEARCH)
    totals = dict(events.values_list("kind").annotate(n=Count("id")))
    top = (searches.exclude(query="").values("query").annotate(count=Count("id"), avg_results=Avg("result_count"))
           .order_by("-count", plain("query"))[:TOP])
    empty = (searches.filter(no_results=True).values("query", "category").annotate(count=Count("id"))
             .order_by("-count", plain("query"), plain("category"))[:TOP])
    pages = (events.filter(kind__in=[Event.Kind.PAGE, Event.Kind.FEATURE]).values("kind", "name")
             .annotate(count=Count("id")).order_by("-count", plain("kind"), plain("name"))[:TOP * 2])
    hours = dict(events.values_list("hour").annotate(n=Count("id")))
    days = dict(events.values_list("weekday").annotate(n=Count("id")))
    n_search = totals.get(Event.Kind.SEARCH, 0)
    n_empty = searches.filter(no_results=True).count()
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "totals": {k: totals.get(k, 0) for k in Event.Kind.values},
        "top_searches": [{"query": r["query"], "count": r["count"],
                          "avg_results": round(r["avg_results"] or 0, 1)} for r in top],
        "no_result_searches": list(empty),
        "no_result_count": n_empty,
        "no_result_share": round(n_empty / n_search, 3) if n_search else 0,
        "pages": list(pages),
        "by_hour": [{"hour": h, "count": hours.get(h, 0)} for h in range(24)],
        "by_weekday": [{"weekday": d, "count": days.get(d, 0)} for d in range(7)],
    }
