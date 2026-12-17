"""Organization CSV reports and the national (platform staff) summary."""

import csv
from datetime import date, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import permissions
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.models import Order
from ..models import (
    CollectionRecord,
    FinancingApplication,
    InputDistribution,
    Organization,
    Outgrower,
    ProjectParticipation,
    TraceableBatch,
)
from ..permissions import OrgScopedMixin, record_audit
from .core import csv_response, safe_cell

REPORTS = ("purchases", "payouts", "batches", "inputs", "sales", "farmers")


def _date_range(params):
    try:
        end = date.fromisoformat(params["to"]) if params.get("to") else timezone.localdate()
        start = date.fromisoformat(params["from"]) if params.get("from") else end - timedelta(days=30)
    except ValueError:
        raise ValidationError({"detail": "Dates must use the format YYYY-MM-DD."})
    if start > end:
        raise ValidationError({"detail": "The start date must be before the end date."})
    if (end - start).days > 366:
        raise ValidationError({"detail": "Choose a period of at most one year."})
    return start, end


class OrgReportView(OrgScopedMixin, APIView):
    """GET /org/<slug>/reports/<kind>.csv?from=YYYY-MM-DD&to=YYYY-MM-DD"""

    def get(self, request, org_slug=None, kind=None):
        if kind not in REPORTS:
            raise ValidationError({"detail": f"Unknown report. Choose one of: {', '.join(REPORTS)}."})
        if not self.org.has_feature("exports"):
            raise ValidationError({"detail": "Exports are not included in your plan."})
        start, end = _date_range(request.query_params)
        resp = csv_response(f"{self.org.slug}-{kind}-{start}-to-{end}.csv")
        w = csv.writer(resp)
        w.writerow([safe_cell(self.org.name), f"{kind.title()} report", f"{start} to {end}"])
        w.writerow([])
        getattr(self, f"_{kind}")(w, start, end)
        record_audit(request, self.org, "report.exported", summary=f"{kind} {start}..{end}")
        return resp

    def _purchases(self, w, start, end):
        w.writerow(["Date", "Farmer", "District", "Centre", "Crop", "Grade", "Kg", "UGX/kg", "Gross", "Advance", "Net", "Status", "Batch"])
        qs = self.org.collections.filter(collected_at__date__range=(start, end)).select_related("outgrower", "centre", "batch")
        for c in qs.order_by("collected_at"):
            w.writerow([timezone.localtime(c.collected_at).strftime("%Y-%m-%d"), safe_cell(c.outgrower.full_name),
                        safe_cell(c.outgrower.district), safe_cell(c.centre.name), safe_cell(c.crop_name), c.grade,
                        c.weight_kg, c.price_per_kg, c.gross_amount, c.advance_deducted, c.net_payable,
                        c.payout_status, c.batch.batch_code if c.batch else ""])

    def _payouts(self, w, start, end):
        w.writerow(["Paid on", "Farmer", "Phone", "Amount (UGX)", "Method", "Reference", "Recorded by"])
        qs = self.org.collections.filter(payout_status=CollectionRecord.PayoutStatus.PAID, paid_at__date__range=(start, end))
        for c in qs.select_related("outgrower", "paid_by").order_by("paid_at"):
            w.writerow([timezone.localtime(c.paid_at).strftime("%Y-%m-%d"), safe_cell(c.outgrower.full_name),
                        c.outgrower.phone, c.net_payable, c.get_payment_method_display(),
                        safe_cell(c.payment_reference), safe_cell(c.paid_by.name if c.paid_by else "")])

    def _batches(self, w, start, end):
        w.writerow(["Batch", "Crop", "Grade", "Centre", "Total kg", "Remaining kg", "Farmers", "Closed", "Created"])
        qs = self.org.batches.filter(created_at__date__range=(start, end)).select_related("centre").annotate(
            farmers=Count("collections__outgrower", distinct=True))
        for b in qs:
            w.writerow([b.batch_code, safe_cell(b.crop_name), b.grade, safe_cell(b.centre.name if b.centre else ""),
                        b.total_kg, b.remaining_kg, b.farmers, "Yes" if b.is_closed else "No",
                        timezone.localtime(b.created_at).strftime("%Y-%m-%d")])

    def _inputs(self, w, start, end):
        w.writerow(["Date", "Farmer", "Input", "Quantity", "Unit", "Value (UGX)", "On credit", "Credit outstanding"])
        qs = self.org.input_distributions.filter(distributed_at__date__range=(start, end)).select_related("outgrower", "item")
        for d in qs.order_by("distributed_at"):
            w.writerow([timezone.localtime(d.distributed_at).strftime("%Y-%m-%d"), safe_cell(d.outgrower.full_name),
                        safe_cell(d.item.name), d.quantity, d.item.unit, d.total_value,
                        "Yes" if d.on_credit else "No", d.credit_balance])

    def _sales(self, w, start, end):
        w.writerow(["Order", "Date", "Buyer", "Item", "Qty", "Unit", "Unit price", "Total (UGX)", "Status"])
        qs = Order.objects.filter(seller_organization=self.org, placed_at__date__range=(start, end)).select_related("buyer")
        for o in qs.order_by("placed_at"):
            w.writerow([f"ORD-{o.id}", timezone.localtime(o.placed_at).strftime("%Y-%m-%d"), safe_cell(o.buyer.name),
                        safe_cell(o.item_name), o.quantity, o.unit, o.price_per_unit, o.total, o.status])

    def _farmers(self, w, start, end):
        w.writerow(["Name", "Phone", "Gender", "District", "Village", "Crop", "Acreage", "Consent", "Registered"])
        for f in self.org.outgrowers.filter(is_active=True).order_by("full_name"):
            w.writerow([safe_cell(f.full_name), f.phone, f.gender, safe_cell(f.district), safe_cell(f.village),
                        safe_cell(f.primary_crop), f.acreage, "Yes" if f.consent_given else "No",
                        timezone.localtime(f.created_at).strftime("%Y-%m-%d")])


class NationalSummaryView(APIView):
    """
    GET /org/national/summary/?from&to[&format=csv]
    Aggregated, anonymous statistics across all organizations, by district. Platform staff only.
    """

    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        start, end = _date_range(request.query_params)
        in_range = Q(collected_at__date__range=(start, end))

        orgs = Organization.objects.values("district").annotate(n=Count("id"))
        farmers = Outgrower.objects.filter(is_active=True).values("district").annotate(
            n=Count("id"), female=Count("id", filter=Q(gender="female")), consented=Count("id", filter=Q(consent_given=True)))
        purchases = CollectionRecord.objects.filter(in_range).values("outgrower__district").annotate(
            kg=Sum("weight_kg"), gross=Sum("gross_amount"),
            paid=Sum("net_payable", filter=Q(payout_status="paid")))
        trained = ProjectParticipation.objects.filter(trained=True).values("outgrower__district").annotate(n=Count("id"))

        rows = {}

        def row(d):
            return rows.setdefault(d or "Unknown", {
                "district": d or "Unknown", "organizations": 0, "farmers": 0, "female_farmers": 0,
                "consented_farmers": 0, "kg_purchased": 0, "purchases_ugx": 0, "paid_to_farmers_ugx": 0,
                "farmers_trained": 0,
            })

        for r in orgs:
            row(r["district"])["organizations"] = r["n"]
        for r in farmers:
            x = row(r["district"])
            x["farmers"], x["female_farmers"], x["consented_farmers"] = r["n"], r["female"], r["consented"]
        for r in purchases:
            x = row(r["outgrower__district"])
            x["kg_purchased"], x["purchases_ugx"], x["paid_to_farmers_ugx"] = r["kg"] or 0, r["gross"] or 0, r["paid"] or 0
        for r in trained:
            row(r["outgrower__district"])["farmers_trained"] = r["n"]
        districts = sorted(rows.values(), key=lambda x: -x["farmers"])

        totals = {k: sum(d[k] for d in districts) for k in districts[0]} if districts else {}
        totals.pop("district", None)
        fin = FinancingApplication.objects.filter(created_at__date__range=(start, end))
        summary = {
            "period": {"from": str(start), "to": str(end)},
            "totals": totals,
            "organizations_by_type": list(Organization.objects.values("org_type").annotate(n=Count("id")).order_by("-n")),
            "verified_organizations": Organization.objects.filter(is_verified=True).count(),
            "batches_created": TraceableBatch.objects.filter(created_at__date__range=(start, end)).count(),
            "inputs_on_credit_ugx": InputDistribution.objects.filter(
                on_credit=True, distributed_at__date__range=(start, end)).aggregate(t=Sum("total_value"))["t"] or 0,
            "financing": {
                "applications": fin.count(),
                "requested_ugx": fin.aggregate(t=Sum("requested_amount"))["t"] or 0,
                "approved_ugx": fin.filter(status="approved").aggregate(t=Sum("requested_amount"))["t"] or 0,
            },
            "marketplace_gmv_ugx": sum(
                o.total for o in Order.objects.filter(status="delivered", delivered_at__date__range=(start, end)).only("quantity", "price_per_unit")
            ),
            "districts": districts,
        }
        if request.query_params.get("format") == "csv":
            resp = csv_response(f"tundagula-national-{start}-to-{end}.csv")
            w = csv.writer(resp)
            w.writerow(["TundaGula national summary", f"{start} to {end}"])
            w.writerow([])
            if districts:
                w.writerow(list(districts[0].keys()))
                for d in districts:
                    w.writerow([safe_cell(v) for v in d.values()])
            return resp
        return Response(summary)
