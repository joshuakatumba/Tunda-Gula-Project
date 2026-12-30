from django.urls import path

from . import views

urlpatterns = [
    path("events/", views.EventBatchView.as_view(), name="activity-events"),
    path("summary/", views.SummaryView.as_view(), name="activity-summary"),
]
