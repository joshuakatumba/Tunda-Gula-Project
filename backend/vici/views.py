from django.conf import settings
from django.http import HttpResponse
from rest_framework import mixins, permissions, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet

from organizations.permissions import ADMIN_ROLES, ALL_ROLES, OrgScopedMixin

from . import agent, learning, local_model, sunbird
from .models import OrgLesson, TranslationCorrection

LANGS = ["en", "lg", "sw"]
MAX_AUDIO_BYTES = 10 * 1024 * 1024


class ViciThrottle(UserRateThrottle):
    scope = "vici"
    rate = "30/min"


def _unavailable(detail):
    return Response({"detail": detail}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class StatusView(APIView):
    """GET /vici/status/ — which Vici features this server has switched on."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        chat = bool(settings.ANTHROPIC_API_KEY)
        voice = sunbird.is_configured()
        return Response({"chat": chat, "translate": chat or voice or local_model.is_configured(), "voice": voice, "languages": LANGS})


class TurnSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=4000, trim_whitespace=True)


class ChatSerializer(serializers.Serializer):
    messages = TurnSerializer(many=True, allow_empty=False)
    lang = serializers.ChoiceField(choices=LANGS, default="en")

    def validate_messages(self, value):
        value = value[-20:]
        while value and value[0]["role"] != "user":
            value = value[1:]
        if not value or value[-1]["role"] != "user":
            raise serializers.ValidationError("The last message must be from the user.")
        return value


class ChatView(OrgScopedMixin, APIView):
    """POST /vici/org/<slug>/chat/ — ask Vici about this organization."""

    throttle_classes = [ViciThrottle]
    write_roles = ALL_ROLES  # asking is read-only; every member may ask

    def post(self, request, org_slug=None):
        s = ChatSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            result = agent.chat(s.validated_data["messages"], self.org, self.membership, request.user,
                                s.validated_data["lang"])
        except agent.ViciUnavailable as exc:
            return _unavailable(str(exc))
        return Response(result)


class TranslateSerializer(serializers.Serializer):
    texts = serializers.ListField(child=serializers.CharField(max_length=4000), min_length=1, max_length=50)
    target = serializers.ChoiceField(choices=LANGS)
    source = serializers.ChoiceField(choices=LANGS, required=False)


class TranslateView(APIView):
    """POST /vici/translate/ — translate text between English, Luganda and Swahili."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ViciThrottle]

    def post(self, request):
        s = TranslateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        texts, target, source = s.validated_data["texts"], s.validated_data["target"], s.validated_data.get("source")
        if source == target:
            return Response({"translations": texts, "engine": "none"})
        # Anything a reviewer has already approved is reused as it is.
        known = {t: learning.remembered(t, target) for t in texts}
        missing = [t for t in known if known[t] is None]
        engine = "memory"
        if missing:
            try:
                translated, engine = _translate(missing, target, source)
            except agent.ViciUnavailable as exc:
                return _unavailable(str(exc))
            known.update(zip(missing, translated))
        return Response({"translations": [known[t] for t in texts], "engine": engine})


def _translate(texts, target, source):
    """Our own model first, then Sunbird, then Claude. Returns (translations, engine)."""
    examples = learning.similar(texts, target)
    if len(texts) <= 10:
        if local_model.is_configured():
            try:
                return [local_model.translate(t, target, examples) for t in texts], "local"
            except local_model.LocalModelUnavailable:
                pass
        # Sunbird's models are trained on Ugandan languages: prefer them for short batches.
        if sunbird.is_configured():
            try:
                return [sunbird.translate(t, target, source) for t in texts], "sunbird"
            except sunbird.SunbirdUnavailable:
                pass
    return agent.translate(texts, target, source, examples), "claude"


class CorrectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TranslationCorrection
        fields = ["source_text", "target", "machine_text", "corrected_text", "engine"]


class CorrectionView(APIView):
    """POST /vici/translate/correct/ — suggest a better translation; staff review it before it is used."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ViciThrottle]

    def post(self, request):
        s = CorrectionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save(created_by=request.user)
        return Response({"status": "pending"}, status=status.HTTP_201_CREATED)


class LessonSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.name", read_only=True, default="")

    class Meta:
        model = OrgLesson
        fields = ["id", "text", "is_active", "created_by_name", "created_at"]
        read_only_fields = ["is_active", "created_at"]


class LessonViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin,
                    GenericViewSet):
    """
    /vici/org/<slug>/lessons/ — what this organization has taught Vici.

    Any member may suggest a lesson. One from an owner or manager is used at once;
    others wait until an owner or manager approves them.
    """

    serializer_class = LessonSerializer
    pagination_class = None
    throttle_classes = [ViciThrottle]
    action_roles = {"create": ALL_ROLES}

    def get_queryset(self):
        qs = self.org.vici_lessons.select_related("created_by")
        return qs if self.membership.role in ADMIN_ROLES else qs.filter(is_active=True)

    def _check_room(self, active):
        limit = OrgLesson.MAX_ACTIVE
        if self.org.vici_lessons.filter(is_active=active).count() >= limit:
            raise ValidationError({"detail": f"Vici keeps up to {limit} lessons. Delete one first.", "code": "lessons_full"})

    def perform_create(self, serializer):
        active = self.membership.role in ADMIN_ROLES
        self._check_room(active)
        lesson = serializer.save(organization=self.org, created_by=self.request.user, is_active=active)
        self.audit("vici.lesson_added", lesson, f"Taught Vici: {lesson.text}")

    def perform_destroy(self, instance):
        self.audit("vici.lesson_removed", instance, f"Removed from Vici: {instance.text}")
        instance.delete()

    @action(detail=True, methods=["post"])
    def approve(self, request, org_slug=None, pk=None):
        lesson = self.get_object()
        if not lesson.is_active:
            self._check_room(True)
            lesson.is_active = True
            lesson.save(update_fields=["is_active"])
            self.audit("vici.lesson_approved", lesson, f"Approved for Vici: {lesson.text}")
        return Response(self.get_serializer(lesson).data)


class TranscribeView(APIView):
    """POST /vici/transcribe/ (multipart: audio, lang) — speech to text."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ViciThrottle]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        audio = request.FILES.get("audio")
        lang = request.data.get("lang", "lg")
        if not audio or lang not in LANGS:
            return Response({"detail": "Send an audio file and a language (en, lg or sw)."}, status=400)
        if audio.size > MAX_AUDIO_BYTES:
            return Response({"detail": "Recording is too long. Keep it under a minute."}, status=400)
        try:
            return Response({"text": sunbird.transcribe(audio, lang)})
        except sunbird.SunbirdUnavailable as exc:
            return _unavailable(str(exc))


class SpeakSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=1500)
    lang = serializers.ChoiceField(choices=LANGS)


class SpeakView(APIView):
    """POST /vici/speak/ — text to speech; returns audio bytes."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ViciThrottle]

    def post(self, request):
        s = SpeakSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            audio, ctype = sunbird.speak(s.validated_data["text"], s.validated_data["lang"])
        except sunbird.SunbirdUnavailable as exc:
            return _unavailable(str(exc))
        resp = HttpResponse(audio, content_type=ctype)
        resp["Cache-Control"] = "no-store"
        return resp
