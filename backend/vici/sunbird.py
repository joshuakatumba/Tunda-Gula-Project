"""
Client for Sunbird AI (api.sunbird.ai), Uganda's speech and translation models.

Used for what Ugandan languages need most: speech recognition and speech
synthesis in Luganda and Swahili, and Luganda/Swahili text translation.
Configured with SUNBIRD_API_KEY; every function raises SunbirdUnavailable when
the key is missing or the service fails, so callers can degrade cleanly.
"""

import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)

# App language codes → ISO 639-3 codes Sunbird expects.
ISO3 = {"en": "eng", "lg": "lug", "sw": "swa"}

TIMEOUT = (5, 60)  # connect, read


class SunbirdUnavailable(Exception):
    pass


def is_configured():
    return bool(getattr(settings, "SUNBIRD_API_KEY", ""))


def _url(path):
    return settings.SUNBIRD_API_URL.rstrip("/") + path


def _headers():
    if not is_configured():
        raise SunbirdUnavailable("Sunbird AI is not configured.")
    return {"Authorization": f"Bearer {settings.SUNBIRD_API_KEY}"}


def _check(resp, what):
    if resp.status_code >= 400:
        log.warning("Sunbird %s failed: HTTP %s", what, resp.status_code)
        raise SunbirdUnavailable(f"Sunbird {what} failed ({resp.status_code}).")
    return resp


def transcribe(audio_file, lang):
    """Speech → text. audio_file is a Django UploadedFile."""
    try:
        resp = requests.post(
            _url("/tasks/audio/transcriptions"),
            headers=_headers(),
            data={"language": ISO3[lang]},
            files={"audio": (audio_file.name or "speech.webm", audio_file.read(), audio_file.content_type or "audio/webm")},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise SunbirdUnavailable("Could not reach Sunbird AI.") from exc
    return (_check(resp, "transcription").json().get("audio_transcription") or "").strip()


def speak(text, lang):
    """Text → speech. Returns (audio bytes, content type)."""
    try:
        resp = requests.post(
            _url("/tasks/audio/speech"),
            headers=_headers(),
            json={"text": text, "language": ISO3[lang], "response_mode": "stream"},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise SunbirdUnavailable("Could not reach Sunbird AI.") from exc
    _check(resp, "speech")
    return resp.content, resp.headers.get("Content-Type", "audio/wav")


def translate(text, target, source=None):
    body = {"text": text, "target_language": ISO3[target]}
    if source:
        body["source_language"] = ISO3[source]
    try:
        resp = requests.post(_url("/tasks/translate"), headers=_headers(), json=body, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise SunbirdUnavailable("Could not reach Sunbird AI.") from exc
    out = (_check(resp, "translation").json().get("output") or {})
    translated = out.get("translated_text")
    if not translated:
        raise SunbirdUnavailable("Sunbird returned no translation.")
    return translated
