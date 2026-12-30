from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register(r"org/(?P<org_slug>[-\w]+)/lessons", views.LessonViewSet, basename="vici-lesson")

urlpatterns = [
    path("status/", views.StatusView.as_view(), name="vici-status"),
    path("wake/", views.WakeView.as_view()),
    path("languages/", views.LanguagesView.as_view(), name="vici-languages"),
    path("phrases/<slug:target>/", views.PhrasesView.as_view(), name="vici-phrases"),
    path("page/", views.PageView.as_view(), name="vici-page"),
    path("translate/", views.TranslateView.as_view(), name="vici-translate"),
    path("translate/correct/", views.CorrectionView.as_view(), name="vici-translate-correct"),
    path("transcribe/", views.TranscribeView.as_view(), name="vici-transcribe"),
    path("speak/", views.SpeakView.as_view(), name="vici-speak"),
    path("records/", views.SpokenRecordsView.as_view(), name="vici-records"),
    path("records/draft/", views.RecordDraftView.as_view(), name="vici-records-draft"),
    path("records/save/", views.RecordSaveView.as_view(), name="vici-records-save"),
    path("records/undo/", views.RecordUndoView.as_view(), name="vici-records-undo"),
    path("org/<slug:org_slug>/chat/", views.ChatView.as_view(), name="vici-chat"),
    path("org/<slug:org_slug>/next/", views.NextView.as_view(), name="vici-next"),
    path("org/<slug:org_slug>/feedback/", views.FeedbackView.as_view(), name="vici-feedback"),
    path("", include(router.urls)),
]
