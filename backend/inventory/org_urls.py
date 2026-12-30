"""Mounted at /api/v1/org/<org_slug>/stock/ (see config/urls.py)."""

from rest_framework.routers import SimpleRouter

from .views import OrgStockViewSet

router = SimpleRouter()
router.register(r"", OrgStockViewSet, basename="org-stock")

urlpatterns = router.urls
