from rest_framework.routers import SimpleRouter

from .views import FarmerStockViewSet

router = SimpleRouter()
router.register(r"stock", FarmerStockViewSet, basename="farmer-stock")

urlpatterns = router.urls
