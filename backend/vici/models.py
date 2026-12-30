"""
What people teach Vici.

OrgLesson is private to one organization and shapes Vici's answers there.
TranslationCorrection is shared, so it counts only after a staff reviewer has
approved it; approved corrections are reused at once and become training data.

Phrase keeps machine translations so each is paid for once. It is a cache, not
teaching: only corrections a person has approved count as examples.
"""

import hashlib
import re

from django.conf import settings
from django.db import models

from .languages import NAMES

PHONE = re.compile(r"(?<!\d)(?:\+?256|0)[\s-]?\d(?:[\s-]?\d){7,8}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
HOLDOUT_SHARE = 5  # one in five examples is kept for testing and never trained on


def redact(text):
    """Mask phone numbers and email addresses. Names still need the reviewer's eye."""
    return EMAIL.sub("[email]", PHONE.sub("[phone]", text))


def text_key(text):
    """Same key for texts that differ only in case or spacing."""
    return hashlib.sha256(" ".join(text.split()).casefold().encode()).hexdigest()


class OrgLesson(models.Model):
    MAX_ACTIVE = 40  # all active lessons go into every question, so keep the list short

    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="vici_lessons")
    text = models.CharField(max_length=300)
    is_active = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.text


def in_holdout(source_key):
    """One text in five is never trained on, so a new model can be tested fairly."""
    return int(source_key[:8], 16) % HOLDOUT_SHARE == 0


class TranslationCorrection(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    source_text = models.TextField(max_length=4000)
    source_key = models.CharField(max_length=64, editable=False)
    target = models.CharField(max_length=3, choices=list(NAMES.items()))
    machine_text = models.TextField(max_length=8000, blank=True)
    corrected_text = models.TextField(max_length=8000)
    engine = models.CharField(max_length=20, blank=True, help_text="What produced the translation that was corrected")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["target", "status", "source_key"])]

    def save(self, *args, **kwargs):
        self.source_text = redact(self.source_text)
        self.machine_text = redact(self.machine_text)
        self.corrected_text = redact(self.corrected_text)
        self.source_key = text_key(self.source_text)
        super().save(*args, **kwargs)

    @property
    def is_holdout(self):
        # Decided by the source text, so one sentence can never be in both sets.
        return in_holdout(self.source_key)

    def __str__(self):
        return f"{self.source_text[:40]} → {self.get_target_display()}"


class Phrase(models.Model):
    """A machine translation of text anyone may see: the app's own wording and public pages."""

    source_key = models.CharField(max_length=64)
    source_text = models.TextField()
    target = models.CharField(max_length=3, choices=list(NAMES.items()))
    text = models.TextField()
    engine = models.CharField(max_length=20)
    is_interface = models.BooleanField(default=False, help_text="Part of the app's own wording")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("source_key", "target")]
        indexes = [models.Index(fields=["target", "is_interface"])]

    def __str__(self):
        return f"{self.source_text[:40]} → {self.get_target_display()}"


class ViciMiss(models.Model):
    """
    A moment Vici did not serve someone well: no request was understood, the person asked again
    in other words right after an answer, or pressed thumbs down. `manage.py vici_improve` turns
    the common ones into proposals a person reviews. Text is redacted and kept 90 days.
    """

    class Kind(models.TextChoices):
        NO_INTENT = "no_intent", "Not understood"
        REPHRASED = "rephrased", "Asked again"
        THUMBS_DOWN = "down", "Thumbs down"

    KEEP_DAYS = 90

    organization = models.ForeignKey("organizations.Organization", null=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    lang = models.CharField(max_length=3, blank=True)
    text = models.CharField(max_length=300, help_text="What the person wrote (redacted)")
    earlier = models.CharField(max_length=300, blank=True, help_text="The question before, when they asked again")
    reply = models.CharField(max_length=300, blank=True, help_text="Vici's answer that missed")
    intent = models.CharField(max_length=30, blank=True, help_text="What the word reader understood in `text`")
    earlier_intent = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["kind", "created_at"])]

    def save(self, *args, **kwargs):
        self.text, self.earlier, self.reply = (redact(v or "")[:300] for v in (self.text, self.earlier, self.reply))
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_kind_display()}: {self.text[:40]}"


class ViciSynonym(models.Model):
    """
    A word or phrase that asks for one of Vici's requests, proposed by `vici_improve` from real misses.
    Only approved ones are used, and only by the word reader (understand.py); prompts and code never change.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    phrase = models.CharField(max_length=60)
    intent = models.CharField(max_length=30)
    seen = models.PositiveIntegerField(default=1, help_text="How many misses suggested it")
    example = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-seen"]
        unique_together = [("phrase", "intent")]

    def save(self, *args, **kwargs):
        self.phrase = " ".join(self.phrase.lower().split())
        self.example = redact(self.example or "")[:300]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.phrase} → {self.intent}"
