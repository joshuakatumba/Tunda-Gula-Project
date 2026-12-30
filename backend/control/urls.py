from django.urls import path

from . import views

urlpatterns = [
    path("business/", views.business, name="control-business"),
    path("product/", views.product, name="control-product"),
    path("sections/", views.sections, name="control-sections"),
    path("audit/", views.audit, name="control-audit"),
    path("accounts/<int:pk>/action/", views.account_action, name="control-account-action"),
    path("orgs/<slug:org_slug>/verify/", views.org_verify, name="control-org-verify"),
]
