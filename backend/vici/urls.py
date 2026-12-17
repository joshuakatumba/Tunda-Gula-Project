from django.urls import path

from . import views

urlpatterns = [
    path("status/", views.StatusView.as_view(), name="vici-status"),
    path("translate/", views.TranslateView.as_view(), name="vici-translate"),
    path("transcribe/", views.TranscribeView.as_view(), name="vici-transcribe"),
    path("speak/", views.SpeakView.as_view(), name="vici-speak"),
    path("org/<slug:org_slug>/chat/", views.ChatView.as_view(), name="vici-chat"),
]
