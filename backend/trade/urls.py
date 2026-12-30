from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("quotation-requests", views.QuotationRequestViewSet, basename="trade-qr")
router.register("quotations", views.QuotationViewSet, basename="trade-quotation")
router.register("buyer-requests", views.BuyerRequestViewSet, basename="trade-buyer-request")
router.register("cart", views.CartViewSet, basename="trade-cart")
router.register("conversations", views.ConversationViewSet, basename="trade-conversation")

urlpatterns = [
    path("products/", views.ProductSearchView.as_view(), name="trade-products"),
    path("products/<slug:slug>/", views.ProductDetailView.as_view(), name="trade-product"),
    path("products/<slug:slug>/like/", views.LikeToggleView.as_view(), name="trade-product-like"),
    path("rails/", views.RailsView.as_view(), name="trade-rails"),
    path("inquiries/", views.InquiryCreateView.as_view(), name="trade-inquiry"),
    path("suppliers/", views.MySuppliersView.as_view(), name="trade-suppliers"),
    path("suppliers/<int:supplier_id>/<str:kind>/", views.SupplierToggleView.as_view(), name="trade-supplier-toggle"),
    path("summary/", views.TradeSummaryView.as_view(), name="trade-summary"),
    path("fee-preview/", views.fee_preview, name="trade-fee-preview"),
    path("", include(router.urls)),
]
