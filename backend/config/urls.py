"""
TundaGula — Root URL configuration.

All API routes live under /api/v1/ for clean versioning.
Django Admin is available at /admin/.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from accounts import views as accounts_views
from organizations.views import platform as platform_views

from .throttles import admin_login

urlpatterns = [
    # Django Admin panel
    path("admin/login/", admin_login),
    path("admin/", admin.site.urls),

    # Direct root OTP verification endpoints
    path("send-otp/", accounts_views.send_otp_view, name="root-send-otp"),
    path("verify-otp/", accounts_views.verify_otp_view, name="root-verify-otp"),

    # API v1 endpoints
    path("api/v1/accounts/", include("accounts.urls")),
    path("api/v1/listings/", include("listings.urls")),
    path("api/v1/orders/", include("orders.urls")),
    path("api/v1/payments/", include("payments.urls")),
    path("api/v1/disputes/", include("disputes.urls")),
    path("api/v1/market/", include("market_data.urls")),
    path("api/v1/inventory/", include("inventory.urls")),
    path("api/v1/org/<slug:org_slug>/stock/", include("inventory.org_urls")),
    path("api/v1/org/", include("organizations.urls")),
    path("api/v1/platform/orgs/", platform_views.org_list, name="platform-org-list"),
    path("api/v1/platform/orgs/<slug:org_slug>/", platform_views.org_overview, name="platform-org-overview"),
    path("api/v1/trade/", include("trade.urls")),
    path("api/v1/public/", include("public_site.urls")),
    path("api/v1/regions/", include("regions.urls")),
    path("api/v1/billing/", include("billing.urls")),
    path("api/v1/vici/", include("vici.urls")),
    path("api/v1/activity/", include("activity.urls")),
    path("api/v1/recs/", include("recs.urls")),
    path("api/v1/control/", include("control.urls")),
]

# Development only
if settings.DEBUG:
    urlpatterns += [path("api-auth/", include("rest_framework.urls"))]  # sign-in for the browsable API
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
