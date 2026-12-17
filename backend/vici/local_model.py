"""
Our own translation model, served on our own machine.

Works with any server that speaks the OpenAI chat format (vLLM, llama.cpp,
Ollama). Set VICI_LOCAL_URL, e.g. http://model:11434/v1, and VICI_LOCAL_MODEL.
"""

import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)

LANG_NAMES = {"en": "English", "lg": "Luganda", "sw": "Swahili"}
TIMEOUT = (3, 60)


class LocalModelUnavailable(Exception):
    pass


def is_configured():
    return bool(settings.VICI_LOCAL_URL and settings.VICI_LOCAL_MODEL)


def messages_for(text, target, examples=()):
    """The prompt. Training examples are exported in exactly this shape."""
    out = [{"role": "system", "content": "You translate between English, Luganda and Swahili for people who trade farm "
                                         "produce in Uganda. Reply with the translation only."}]
    for source, translation in examples:
        out += [{"role": "user", "content": f"Translate to {LANG_NAMES[target]}: {source}"},
                {"role": "assistant", "content": translation}]
    return out + [{"role": "user", "content": f"Translate to {LANG_NAMES[target]}: {text}"}]


def translate(text, target, examples=(), model=None):
    if not settings.VICI_LOCAL_URL:
        raise LocalModelUnavailable("No local model is configured.")
    try:
        resp = requests.post(
            settings.VICI_LOCAL_URL.rstrip("/") + "/chat/completions",
            json={"model": model or settings.VICI_LOCAL_MODEL, "messages": messages_for(text, target, examples),
                  "temperature": 0, "max_tokens": 2048},
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        choice = resp.json()["choices"][0]
        answer = (choice["message"]["content"] or "").strip()
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
        log.warning("Local model failed: %s", type(exc).__name__)
        raise LocalModelUnavailable("The local model did not answer.") from exc
    if not answer or choice.get("finish_reason") == "length":
        raise LocalModelUnavailable("The local model gave no complete answer.")
    return answer
