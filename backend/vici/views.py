from django.conf import settings
from django.http import HttpResponse
from rest_framework import permissions, serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from organizations.permissions import ALL_ROLES, OrgScopedMixin

from . import agent, sunbird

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
        return Response({"chat": chat, "translate": chat or voice, "voice": voice, "languages": LANGS})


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
        # Sunbird's models are trained on Ugandan languages: prefer them for short batches.
        if sunbird.is_configured() and len(texts) <= 10:
            try:
                return Response({"translations": [sunbird.translate(t, target, source) for t in texts],
                                 "engine": "sunbird"})
            except sunbird.SunbirdUnavailable:
                pass
        if not settings.ANTHROPIC_API_KEY:
            return _unavailable("Translation is not configured on this server.")
        try:
            return Response({"translations": agent.translate(texts, target, source), "engine": "claude"})
        except agent.ViciUnavailable as exc:
            return _unavailable(str(exc))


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
