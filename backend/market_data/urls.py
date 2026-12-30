from django.urls import path
from rest_framework.routers import SimpleRouter
from . import views

app_name = "market_data"

router = SimpleRouter()
router.register("categories", views.CategoryViewSet, basename="categories")

urlpatterns = [
    path("prices/", views.ReferencePriceListView.as_view(), name="prices"),
    path("predictions/", views.market_predictions, name="predictions"),
    path("regional/", views.regional_prices, name="regional"),
    path("regional/import/", views.import_price_sheet, name="regional-import"),
    path("profit/", views.profit_calculator, name="profit"),
    path("transport/", views.transport_costs, name="transport"),
] + router.urls
