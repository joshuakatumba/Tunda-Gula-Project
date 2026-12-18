from django.urls import include, path
from rest_framework.routers import SimpleRouter

from trade import org_views as market

from .views import core, finance, reports, supply, workspace

ORG = r"(?P<org_slug>[-\w]+)"

org_router = SimpleRouter()
org_router.register(r"", core.OrganizationViewSet, basename="org")

ws = SimpleRouter()
for prefix, viewset in [
    # team & settings
    ("members", core.MemberViewSet),
    ("audit", core.AuditEventViewSet),
    ("documents", workspace.DocumentViewSet),
    ("settlement-accounts", workspace.SettlementAccountViewSet),
    # supply chain
    ("outgrowers", core.OutgrowerViewSet),
    ("centres", core.CentreViewSet),
    ("collections", core.CollectionViewSet),
    ("customers", supply.CustomerViewSet),
    ("inspections", supply.InspectionViewSet),
    ("procurement", supply.ProcurementViewSet),
    ("payout-runs", supply.PayoutRunViewSet),
    ("input-items", supply.InputItemViewSet),
    ("input-stock", supply.InputStockViewSet),
    ("input-distributions", supply.InputDistributionViewSet),
    # traceability & logistics
    ("batches", core.BatchViewSet),
    ("transporters", core.TransporterViewSet),
    ("shipments", core.ShipmentViewSet),
    # projects, finance, services
    ("projects", core.ProjectViewSet),
    (r"projects/(?P<project_pk>\d+)/activities", finance.ProjectActivityViewSet),
    ("financing", core.FinancingViewSet),
    ("financing-products", finance.FinancingProductViewSet),
    ("financing-received", finance.ReceivedApplicationViewSet),
    ("services", finance.ServiceViewSet),
    ("service-requests", finance.ReceivedServiceRequestViewSet),
    # marketplace
    ("products", market.OrgProductViewSet),
    ("sales-orders", market.OrgSalesOrderViewSet),
    ("purchase-orders", market.OrgPurchaseOrderViewSet),
    ("quotation-requests", market.OrgQuotationRequestViewSet),
]:
    ws.register(rf"{ORG}/{prefix}", viewset, basename=f"org-{prefix.split('/')[0]}-{prefix.split('/')[-1]}")

urlpatterns = [
    # Public / cross-organization routes (their names are reserved slugs).
    path("trace/<str:batch_code>/", core.trace_batch_public, name="trace-public"),
    path("financiers/", finance.FinancierDirectoryView.as_view(), name="financier-directory"),
    path("services/", finance.ServiceDirectoryView.as_view(), name="service-directory"),
    path("services/<int:pk>/request/", finance.ServiceRequestCreateView.as_view(), name="service-request-create"),
    path("service-requests/mine/", finance.MyServiceRequestsView.as_view(), name="my-service-requests"),
    path("national/summary/", reports.NationalSummaryView.as_view(), name="national-summary"),
    # Workspace views that are not plain resources.
    path("<slug:org_slug>/marketplace/analytics/", market.MarketplaceAnalyticsView.as_view(), name="org-market-analytics"),
    path("<slug:org_slug>/dashboard/", workspace.DashboardView.as_view(), name="org-dashboard"),
    path("<slug:org_slug>/usage/", workspace.UsageView.as_view(), name="org-usage"),
    path("<slug:org_slug>/search/", workspace.SearchView.as_view(), name="org-search"),
    path("<slug:org_slug>/wallet/", workspace.WalletView.as_view(), name="org-wallet"),
    path("<slug:org_slug>/map/", supply.MapView.as_view(), name="org-map"),
    path("<slug:org_slug>/input-credit/", supply.InputCreditView.as_view(), name="org-input-credit"),
    path("<slug:org_slug>/outgrowers/import/", supply.OutgrowerImportView.as_view(), name="org-outgrower-import"),
    path("<slug:org_slug>/invoice.csv", core.OrgInvoiceView.as_view(), name="org-invoice-csv"),
    path("<slug:org_slug>/reports/<str:kind>.csv", reports.OrgReportView.as_view(), name="org-report"),
    path("", include(ws.urls)),
    path("", include(org_router.urls)),
]
