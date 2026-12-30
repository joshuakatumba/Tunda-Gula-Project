from django.urls import path

from . import views

urlpatterns = [
    path("for-you/", views.ForYouView.as_view(), name="recs-for-you"),
    path("tap/", views.TapView.as_view(), name="recs-tap"),
    path("versions/", views.VersionsView.as_view(), name="recs-versions"),
]
