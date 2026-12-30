from django.urls import path

from . import views

urlpatterns = [
    path("features/", views.FeaturesView.as_view(), name="public-features"),
    path("plans/", views.PlansView.as_view(), name="public-plans"),
    path("stats/", views.ImpactStatsView.as_view(), name="public-stats"),
    path("demo-request/", views.DemoRequestView.as_view(), name="public-demo"),
    path("newsletter/", views.NewsletterView.as_view(), name="public-newsletter"),
]
