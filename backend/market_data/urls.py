from django.urls import path
from rest_framework.routers import SimpleRouter
from . import insight_views as insights, ussd, views

app_name = "market_data"

router = SimpleRouter()
router.register("categories", views.CategoryViewSet, basename="categories")

urlpatterns = [
    path("prices/", views.ReferencePriceListView.as_view(), name="prices"),
    path("predictions/", views.market_predictions, name="predictions"),
    path("ussd/", ussd.ussd_callback, name="ussd"),  # off unless USSD_ENABLED
    path("regional/", views.regional_prices, name="regional"),
    path("regional/import/", views.import_price_sheet, name="regional-import"),
    path("profit/", views.profit_calculator, name="profit"),
    path("transport/", views.transport_costs, name="transport"),
    path("insights/", insights.summary, name="insights"),
    path("insights/where/", insights.where, name="insights-where"),
    path("insights/when/", insights.when, name="insights-when"),
    path("insights/trends/", insights.trends, name="insights-trends"),
    path("insights/forecast/", insights.forecast, name="insights-forecast"),
    path("insights/buyers/", insights.buyers, name="insights-buyers"),
    path("insights/alerts/", insights.watches, name="insights-alerts"),
    path("insights/alerts/sent/", insights.sent, name="insights-alerts-sent"),
    path("insights/alerts/sent/read/", insights.sent_read, name="insights-alerts-read"),
    path("insights/alerts/<int:pk>/", insights.watch, name="insights-alert"),
] + router.urls
