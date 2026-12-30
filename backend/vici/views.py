from django.http import HttpResponse
from rest_framework import mixins, permissions, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet

from billing import limits
from config import throttles
from organizations.permissions import ADMIN_ROLES, ALL_ROLES, OrgScopedMixin, get_membership, record_audit

import logging

from . import agent, local_model, nudges, record_tasks, spoken_records, sunbird, translator, understand
from .languages import BUILT_IN, CODES, LANGUAGES
from .models import OrgLesson, Phrase, TranslationCorrection, ViciMiss

log = logging.getLogger(__name__)

LANGS = CODES
MAX_AUDIO_BYTES = 10 * 1024 * 1024


def _unavailable(detail):
    return Response({"detail": detail}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class StatusView(APIView):
    """GET /vici/status/ — which Vici features this server has switched on."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response({"chat": agent.can_converse(), "translate": translator.available(),
                         "voice": sunbird.is_configured(), "languages": LANGS})


class WakeView(APIView):
    """POST /vici/wake/ — somebody opened Vici: start Sunbird's sleeping models before the first question."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]

    def post(self, request):
        sunbird.wake(chat=not agent.is_ready() and not local_model.is_configured())
        return Response(status=204)


class LanguagesView(APIView):
    """GET /vici/languages/ — the languages a visitor can choose, and whether each can be heard and spoken."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        live, voice = translator.available(), sunbird.is_configured()
        return Response([
            {"code": code, "name": row["name"], "native": row["native"], "hears": voice and row["hears"],
             "speaks": voice and sunbird.speaks(code), "live": live}
            for code, row in LANGUAGES.items() if live or code in BUILT_IN
        ])


class PhrasesView(APIView):
    """GET /vici/phrases/<lang>/ — the app's own wording in a language, {English: translation}."""

    permission_classes = [permissions.AllowAny]

    def get(self, request, target):
        if target not in LANGS:
            return Response({"detail": "Unknown language."}, status=404)
        rows = Phrase.objects.filter(target=target, is_interface=True).values_list("source_key", "source_text", "text")
        fixed = dict(TranslationCorrection.objects.filter(
            target=target, status=TranslationCorrection.Status.APPROVED).order_by("id").values_list("source_key", "corrected_text"))
        resp = Response({source: fixed.get(key, text) for key, source, text in rows})
        resp["Cache-Control"] = "public, max-age=300"
        return resp


class PageSerializer(serializers.Serializer):
    texts = serializers.ListField(child=serializers.CharField(max_length=1500, trim_whitespace=False), min_length=1, max_length=60)
    target = serializers.ChoiceField(choices=LANGS)
    private = serializers.BooleanField(default=False)


class PageView(APIView):
    """
    POST /vici/page/ — translate the text on a page. Open to visitors, within a shared daily allowance.
    An item is null when its translation is not ready; the page keeps the original.
    """

    permission_classes = [permissions.AllowAny]
    throttle_classes = [throttles.ViciPage]

    def post(self, request):
        s = PageSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        texts, target = s.validated_data["texts"], s.validated_data["target"]
        if target == "en":
            return Response({"translations": texts})
        done = translator.translate_page(
            texts, target, s.validated_data["private"], allow=lambda n: limits.take_translation(request.user, n))
        return Response({"translations": [done.get(t) for t in texts]})


class TurnSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=4000, trim_whitespace=True)
    english = serializers.CharField(max_length=4000, required=False, allow_blank=True)


class ChatSerializer(serializers.Serializer):
    messages = TurnSerializer(many=True, allow_empty=False)
    lang = serializers.ChoiceField(choices=LANGS, default="en")
    spoken = serializers.BooleanField(default=False)

    def validate_messages(self, value):
        value = value[-20:]
        while value and value[0]["role"] != "user":
            value = value[1:]
        if not value or value[-1]["role"] != "user":
            raise serializers.ValidationError("The last message must be from the user.")
        return value


class ChatView(OrgScopedMixin, APIView):
    """POST /vici/org/<slug>/chat/ — ask Vici about this organization."""

    throttle_classes = [throttles.ViciChat]
    write_roles = ALL_ROLES  # asking is read-only; every member may ask

    def post(self, request, org_slug=None):
        s = ChatSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        # A record ("Leero nkungudde ennyaanya 20") is read by plain rules into a card: no model, no AI question used.
        card = record_tasks.from_chat(s.validated_data["messages"], self.org, self.membership, request.user)
        if card:
            return Response(card)
        limits.take_org(self.org, "ai_questions")
        try:
            result = self._answer(**s.validated_data)
        except agent.ViciUnavailable as exc:
            limits.give_back_org(self.org, "ai_questions")
            return _unavailable(str(exc))
        learn_from(self.org, s.validated_data["messages"], result, s.validated_data["lang"])
        step = nudges.next_step(self.org, self.membership, result.get("tools_used") or [])
        if step:
            result["next"] = step
        return Response(result)

    def _answer(self, messages, lang, spoken):
        """
        Claude is strong in English, Luganda and Swahili. For the other languages Sunbird carries the meaning both
        ways, and the app keeps the English beside each turn so nothing is translated twice.
        """
        bridge = lang not in BUILT_IN and agent.is_configured() and sunbird.is_configured()
        if not bridge:
            return agent.chat(messages, self.org, self.membership, self.request.user, lang, spoken)
        last = messages[-1]
        try:
            if not last.get("english"):
                last["english"] = sunbird.translate(last["content"], "en", lang)
        except sunbird.SunbirdUnavailable as exc:
            raise agent.ViciUnavailable("Vici can't answer right now. Try again.") from exc
        english = [{"role": m["role"], "content": m.get("english") or m["content"]} for m in messages]
        result = agent.chat(english, self.org, self.membership, self.request.user, "en", spoken)
        result["question_english"] = last["english"]
        if result["reply"]:
            result["reply_english"] = result["reply"]
            try:
                translated = sunbird.translate(result["reply"], lang, "en")
                if translator.faithful(result["reply"], translated):
                    result["reply"] = translated
            except sunbird.SunbirdUnavailable:
                pass  # an English answer is better than none
        return result


def _words(text):
    return set(understand.normalise(text).split())


def learn_from(org, messages, result, lang):
    """
    Note the moments Vici missed, for `manage.py vici_improve`: a message no request was read in and
    that got no lookup, and a question asked again in other words right after an answer.
    Learning must never cost the person their answer, so any failure here is only logged.
    """
    try:
        last = messages[-1]
        text = last.get("english") or last["content"]
        if len(text.split()) < 2:
            return  # "yes", "ok", a number: replies, not requests
        reading = understand.read(text)
        if not reading.intent and not result.get("tools_used") and not result.get("action"):
            ViciMiss.objects.create(organization=org, kind=ViciMiss.Kind.NO_INTENT, lang=lang, text=text,
                                    reply=result.get("reply") or "")
        if len(messages) >= 3 and messages[-2]["role"] == "assistant" and messages[-3]["role"] == "user":
            before = messages[-3].get("english") or messages[-3]["content"]
            a, b = _words(before), _words(text)
            earlier = understand.read(before)
            close = len(a & b) / max(1, len(a | b)) >= 0.35
            if close or (not earlier.intent and reading.intent):
                ViciMiss.objects.create(organization=org, kind=ViciMiss.Kind.REPHRASED, lang=lang, text=text,
                                        earlier=before, reply=messages[-2]["content"], intent=reading.intent or "",
                                        earlier_intent=earlier.intent or "")
    except Exception:
        log.exception("Vici: could not note a miss")


class FeedbackSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=4000)
    reply = serializers.CharField(max_length=4000, allow_blank=True)
    lang = serializers.ChoiceField(choices=LANGS, default="en")


class FeedbackView(OrgScopedMixin, APIView):
    """POST /vici/org/<slug>/feedback/ — thumbs down on an answer. Kept redacted for review, 90 days."""

    throttle_classes = [throttles.Vici]
    write_roles = ALL_ROLES

    def post(self, request, org_slug=None):
        s = FeedbackSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        ViciMiss.objects.create(organization=self.org, kind=ViciMiss.Kind.THUMBS_DOWN, lang=d["lang"],
                                text=d["question"], reply=d["reply"], intent=understand.read(d["question"]).intent or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


class NextView(OrgScopedMixin, APIView):
    """GET /vici/org/<slug>/next/ — the one next step Vici offers when it opens, or null."""

    throttle_classes = [throttles.Vici]

    def get(self, request, org_slug=None):
        return Response({"next": nudges.next_step(self.org, self.membership)})


class TranslateSerializer(serializers.Serializer):
    texts = serializers.ListField(child=serializers.CharField(max_length=4000), min_length=1, max_length=50)
    target = serializers.ChoiceField(choices=LANGS)
    source = serializers.ChoiceField(choices=LANGS, required=False)


class TranslateView(APIView):
    """POST /vici/translate/ — translate text between English, Luganda and Swahili."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]

    def post(self, request):
        s = TranslateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        texts, target, source = s.validated_data["texts"], s.validated_data["target"], s.validated_data.get("source")
        if source == target:
            return Response({"translations": texts, "engine": "none"})
        done = translator.known(texts, target)
        missing = [t for t in dict.fromkeys(texts) if t not in done]
        engine = "memory"
        if missing:
            if not translator.available():
                return _unavailable("Translation is not switched on.")
            if not limits.take_translation(request.user, sum(map(len, missing))):
                raise limits.plan_limit("translate", limits.TRANSLATE_DAILY[limits.account_plan(request.user)],
                                        limits.account_plan(request.user))
            made, engines = translator.engine_translate(missing, target, source)
            if len(made) < len(missing):
                return _unavailable("Translation is unavailable right now.")
            done.update(made)
            engine = engines[missing[0]]
        return Response({"translations": [done[t] for t in texts], "engine": engine})


class CorrectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TranslationCorrection
        fields = ["source_text", "target", "machine_text", "corrected_text", "engine"]


class CorrectionView(APIView):
    """POST /vici/translate/correct/ — suggest a better translation; staff review it before it is used."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]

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
    throttle_classes = [throttles.Vici]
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


class Voice:
    """Counts voice use against the organization named in the request, or else the person's own daily allowance."""

    def take_voice(self, slug):
        self.voice_org = get_membership(self.request.user, slug).organization if slug else None
        if self.voice_org:
            limits.take_org(self.voice_org, "voice")
        else:
            limits.take_voice(self.request.user)

    def return_voice(self):
        if self.voice_org:
            limits.give_back_org(self.voice_org, "voice")
        else:
            limits.give_back_voice(self.request.user)


class TranscribeView(Voice, APIView):
    """POST /vici/transcribe/ (multipart: audio, lang, org) — speech to text."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        audio = request.FILES.get("audio")
        lang = request.data.get("lang", "lg")
        if not audio or lang not in LANGS or not LANGUAGES[lang]["hears"]:
            return Response({"detail": "Send an audio file and a language."}, status=400)
        if audio.size > MAX_AUDIO_BYTES:
            return Response({"detail": "Recording is too long. Keep it under a minute."}, status=400)
        self.take_voice(request.data.get("org"))
        try:
            return Response({"text": sunbird.transcribe(audio, lang)})
        except sunbird.SunbirdUnavailable as exc:
            self.return_voice()
            return _unavailable(str(exc))


class SpeakSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=1500)
    lang = serializers.ChoiceField(choices=LANGS)
    org = serializers.CharField(max_length=64, required=False, allow_blank=True)


class SpeakView(Voice, APIView):
    """POST /vici/speak/ — text to speech; returns audio bytes."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]

    def post(self, request):
        s = SpeakSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        self.take_voice(s.validated_data.get("org"))
        try:
            audio, ctype = sunbird.speak(s.validated_data["text"], s.validated_data["lang"])
        except sunbird.SunbirdUnavailable as exc:
            self.return_voice()
            return _unavailable(str(exc))
        resp = HttpResponse(audio, content_type=ctype)
        resp["Cache-Control"] = "no-store"
        return resp


# ── speak, and the records update themselves (Premium) ──────────────────────

class _OrgFromRequest:
    """Records go to the organization named in ?org= or the body's "org", or else to the farmer's own book."""

    def org_of(self, request):
        slug = request.query_params.get("org") or (request.data.get("org") if hasattr(request.data, "get") else "")
        if not slug:
            return None, None
        membership = get_membership(request.user, slug)
        return membership.organization, membership


class SpokenRecordsView(_OrgFromRequest, APIView):
    """
    GET /vici/records/?org=<slug> — may this person record by voice here, their products, and for an
    organization its money book. Never refused: the app uses "allowed" to show the mic or the upgrade note.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org, membership = self.org_of(request)
        why = spoken_records.refusal(org, membership) if org else spoken_records.personal_refusal(request.user)
        body = {"allowed": why is None, "why": why, "voice": sunbird.is_configured()}
        if why is None:
            body["products"] = spoken_records.product_rows(request.user, org)
            if org:
                body["book"] = spoken_records.org_book(org)
        return Response(body)


class RecordTextSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=1000)
    org = serializers.CharField(max_length=64, required=False, allow_blank=True)


class RecordDraftView(_OrgFromRequest, APIView):
    """POST /vici/records/draft/ {text, org} — read what was said into a record for the confirm card. Saves nothing."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]

    def post(self, request):
        s = RecordTextSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        org, membership = self.org_of(request)
        spoken_records.check(request.user, org, membership)
        return Response(spoken_records.draft(s.validated_data["text"], request.user, org))


class RecordSaveSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["sale", "expense", "harvest", "loss", "stock"])
    amount = serializers.IntegerField(min_value=1, max_value=spoken_records.MAX_INCOME, required=False, allow_null=True)
    quantity = serializers.IntegerField(min_value=1, max_value=spoken_records.MAX_QUANTITY, required=False,
                                        allow_null=True)
    unit = serializers.CharField(max_length=20, required=False, allow_blank=True)
    listing = serializers.IntegerField(required=False, allow_null=True)
    product = serializers.CharField(max_length=120, required=False, allow_blank=True)
    category = serializers.ChoiceField(choices=["seeds", "fertilizer", "labor", "transport", "other"], required=False,
                                       allow_blank=True)
    date = serializers.DateField(required=False)
    org = serializers.CharField(max_length=64, required=False, allow_blank=True)


class RecordSaveView(_OrgFromRequest, APIView):
    """POST /vici/records/save/ — save the record the person confirmed on the card. The only way one is written."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]

    def post(self, request):
        s = RecordSaveSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        org, membership = self.org_of(request)
        result = spoken_records.save(request.user, org, membership, s.validated_data)
        if org:
            record_audit(request, org, "records.spoken", summary=f"Recorded by voice: {result['summary']}",
                         data={k: result[k] for k in ("stock", "income", "expense")})
            result["next"] = record_tasks.next_after(org, membership, result["kind"], s.validated_data.get("listing"))
        return Response(result, status=status.HTTP_201_CREATED)


class RecordUndoSerializer(serializers.Serializer):
    undo = serializers.CharField(max_length=500)
    org = serializers.CharField(max_length=64, required=False, allow_blank=True)


class RecordUndoView(_OrgFromRequest, APIView):
    """POST /vici/records/undo/ {undo, org} — take back a record saved moments ago (R5)."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [throttles.Vici]

    def post(self, request):
        s = RecordUndoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        org, membership = self.org_of(request)
        result = spoken_records.undo(request.user, org, membership, s.validated_data["undo"])
        if org:
            record_audit(request, org, "records.spoken_undone", summary="Undid a record made by voice", data=result)
        return Response(result)
