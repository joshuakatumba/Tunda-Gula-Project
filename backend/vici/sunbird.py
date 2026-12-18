"""
Client for Sunbird AI (api.sunbird.ai), Uganda's speech and translation models.

TundaGula's standard engine for local languages: translation, speech
recognition, speech synthesis and, when no Claude key is set, conversation.
Configured with SUNBIRD_API_KEY; every function raises SunbirdUnavailable when
the key is missing or the service fails, so callers can degrade cleanly.
"""

import io
import logging
import threading
import wave

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile

from .languages import ISO3

log = logging.getLogger(__name__)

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


def transcribe(audio_file, lang, seconds=60):
    """Speech → text. audio_file is a Django UploadedFile."""
    try:
        resp = requests.post(
            _url("/tasks/audio/transcriptions"),
            headers=_headers(),
            data={"language": ISO3[lang]},
            files={"audio": (audio_file.name or "speech.webm", audio_file.read(), audio_file.content_type or "audio/webm")},
            timeout=(5, seconds),
        )
    except requests.RequestException as exc:
        raise SunbirdUnavailable("Could not reach Sunbird AI.") from exc
    return (_check(resp, "transcription").json().get("audio_transcription") or "").strip()


def _whole_wav(audio):
    """A streamed WAV is sent before its length is known. Write the real sizes in, or some phones refuse to play it."""
    data = audio.find(b"data", 12, 400)
    if audio[:4] != b"RIFF" or data < 0:
        return audio
    fixed = bytearray(audio)
    fixed[4:8] = (len(audio) - 8).to_bytes(4, "little")
    fixed[data + 4:data + 8] = (len(audio) - data - 8).to_bytes(4, "little")
    return bytes(fixed)


def speak(text, lang, seconds=60):
    """Text → speech. Returns (audio bytes, content type)."""
    try:
        resp = requests.post(
            _url("/tasks/audio/speech"), headers=_headers(), timeout=(5, seconds),
            json={"text": text, "language": ISO3[lang], "response_mode": "stream"},
        )
    except requests.RequestException as exc:
        raise SunbirdUnavailable("Could not reach Sunbird AI.") from exc
    _check(resp, "speech")
    kind = resp.headers.get("Content-Type", "")
    if not kind.startswith("audio/") or not resp.content:
        raise SunbirdUnavailable("Sunbird returned no audio.")
    return _whole_wav(resp.content), kind


def _silence():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(bytes(16000))
    return SimpleUploadedFile("silence.wav", buffer.getvalue(), "audio/wav")


def wake(chat):
    """
    Sunbird's models sleep when unused and then need up to a minute. Called when somebody opens Vici, at most
    once in four minutes for the whole platform. chat: whether Sunbird also holds the conversation.
    """
    jobs = {"voice": lambda: speak("Kale.", "lg", 110), "hearing": lambda: transcribe(_silence(), "lg", 110)}
    if chat:
        jobs["chat"] = lambda: converse([{"role": "user", "content": "Hi"}], 1, 110)

    def run(name, job):
        try:
            job()
        except SunbirdUnavailable:
            log.info("Sunbird %s did not wake up", name)

    for name, job in jobs.items():
        if is_configured() and cache.add(f"vici:awake:{name}", 1, 240):
            threading.Thread(target=run, args=(name, job), daemon=True).start()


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


def speaks(lang):
    """Whether Sunbird has a voice for this language. Assumes yes when its list cannot be read."""
    key = "vici:sunbird-voices"
    catalog = cache.get(key)
    if catalog is None:
        try:
            resp = requests.get(_url("/tasks/voice/speakers"), headers=_headers(), timeout=(3, 8))
            catalog = _check(resp, "voice list").text
            cache.set(key, catalog, 24 * 3600)
        except (requests.RequestException, SunbirdUnavailable):
            cache.set(key, "", 300)
            return True
    return not catalog or f'"{ISO3[lang]}"' in catalog


def converse(messages, max_tokens=700, seconds=60):
    """One reply from Sunbird's Sunflower model. messages: [{"role", "content"}]."""
    try:
        resp = requests.post(
            _url("/tasks/chat/completions"), headers=_headers(), timeout=(5, seconds),
            json={"messages": messages, "temperature": 0.1, "max_tokens": max_tokens},
        )
        return (_check(resp, "conversation").json()["choices"][0]["message"]["content"] or "").strip()
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
        raise SunbirdUnavailable("Could not reach Sunbird AI.") from exc
