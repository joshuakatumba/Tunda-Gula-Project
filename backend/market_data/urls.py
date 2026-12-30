from django.urls import path
from rest_framework.routers import SimpleRouter
from . import ussd, views

app_name = "market_data"

router = SimpleRouter()
router.register("categories", views.CategoryViewSet, basename="categories")

urlpatterns = [
    path("prices/", views.ReferencePriceListView.as_view(), name="prices"),
    path("predictions/", views.market_predictions, name="predictions"),
    path("ussd/", ussd.ussd_callback, name="ussd"),  # off unless USSD_ENABLED
] + router.urls
