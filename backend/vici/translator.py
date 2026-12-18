"""
Translation for whole pages and single messages.

Order for every text: a person's approved correction, then a translation already
made, then an engine: our own model, Sunbird, Claude. A translation that
changed a figure is thrown away and the original kept, so a price on screen is
never the product of a model.
"""

import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait

from django.core.cache import cache

from . import agent, learning, local_model, sunbird
from .models import Phrase, TranslationCorrection, text_key

log = logging.getLogger(__name__)

WORKERS = 8
SECONDS = 50  # the proxy allows 120 s; what is not ready by then is asked for again
PRIVATE_TTL = 14 * 24 * 3600
KEEP = re.compile(r"\{\{\w+\}\}|\d+(?:[.,]\d+)*")


def available():
    return local_model.is_configured() or sunbird.is_configured() or agent.is_configured()


def faithful(source, translation):
    """The translation holds exactly the figures and {{placeholders}} of the source."""
    return bool(translation and translation.strip()) and Counter(KEEP.findall(source)) == Counter(KEEP.findall(translation))


def _cache_key(text, target):
    return f"vici:tr:{target}:{text_key(text)}"


def known(texts, target):
    """{text: translation} for everything that needs no engine."""
    keys = {text_key(t): t for t in texts}
    found = {}
    for t, value in cache.get_many([_cache_key(t, target) for t in texts]).items():
        found[t.rsplit(":", 1)[1]] = value
    found.update(Phrase.objects.filter(target=target, source_key__in=keys).values_list("source_key", "text"))
    found.update(
        TranslationCorrection.objects.filter(target=target, status=learning.APPROVED, source_key__in=keys)
        .order_by("id").values_list("source_key", "corrected_text"))
    return {t: found[text_key(t)] for t in texts if text_key(t) in found}


def _each(function, texts):
    """Run one request per text side by side. Texts that failed or ran out of time are left out."""
    pool = ThreadPoolExecutor(WORKERS)
    jobs = {pool.submit(function, t): t for t in texts}
    done, _ = wait(jobs, timeout=SECONDS)
    pool.shutdown(wait=False, cancel_futures=True)
    return {jobs[j]: j.result() for j in done if not j.exception()}


def engine_translate(texts, target, source=None):
    """({text: translation}, {text: engine}). Holds only what an engine returned."""
    examples = learning.similar(texts, target)
    out, engines, left = {}, {}, list(texts)
    if local_model.is_configured():
        out.update(_each(lambda t: local_model.translate(t, target, examples), left))
        engines.update(dict.fromkeys(out, "local"))
        left = [t for t in texts if t not in out]
    if left and sunbird.is_configured():
        new = _each(lambda t: sunbird.translate(t, target, source), left)
        out.update(new)
        engines.update(dict.fromkeys(new, "sunbird"))
        left = [t for t in texts if t not in out]
    if left and agent.is_configured():
        try:
            new = dict(zip(left, agent.translate(left, target, source, examples)))
            out.update(new)
            engines.update(dict.fromkeys(new, "claude"))
        except agent.ViciUnavailable:
            log.warning("Translation: %s text(s) left untranslated", len(left))
    return out, engines


def translate_page(texts, target, private, allow=lambda characters: True, source="en", is_interface=False):
    """
    Translations for the texts on a page, in order. None marks one that is not ready.
    private: text from inside an account. It is cached by its hash for two weeks and never stored readable.
    """
    texts = list(dict.fromkeys(texts))
    out = known(texts, target)
    missing = [t for t in texts if t not in out]
    if missing and available() and allow(sum(map(len, missing))):
        made, engines = engine_translate(missing, target, source)
        for t, translation in made.items():
            if not faithful(t, translation):
                made[t] = t
        if private:
            cache.set_many({_cache_key(t, target): v for t, v in made.items()}, PRIVATE_TTL)
        else:
            Phrase.objects.bulk_create(
                [Phrase(source_key=text_key(t), source_text=t, target=target, text=v, engine=engines[t],
                        is_interface=is_interface) for t, v in {text_key(t): (t, v) for t, v in made.items()}.values()],
                ignore_conflicts=True)
        out.update(made)
    return out
