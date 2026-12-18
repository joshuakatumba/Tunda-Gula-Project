from django.urls import path

from .views import AccountPlanView

urlpatterns = [path("me/", AccountPlanView.as_view(), name="billing-me")]
