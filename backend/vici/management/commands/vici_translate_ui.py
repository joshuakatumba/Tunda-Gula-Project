import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from vici import sunbird, translator
from vici.languages import BUILT_IN, NAMES
from vici.models import Phrase, text_key


class Command(BaseCommand):
    help = (
        "Translate the app's own wording into a language once, so every page opens already translated. "
        "Safe to run again: it only does what is missing. Give the folder holding en.json, lg.json and sw.json."
    )

    def add_arguments(self, parser):
        parser.add_argument("folder", type=Path)
        parser.add_argument("languages", nargs="*", help="Codes such as nyn ach teo. Default: all of them.")
        parser.add_argument("--limit", type=int, help="Stop after this many phrases per language, to try it out")

    def handle(self, *args, folder, languages, limit, **options):
        if not translator.available():
            raise CommandError("Set SUNBIRD_API_KEY first.")
        unknown = set(languages) - set(NAMES)
        if unknown:
            raise CommandError(f"Unknown language: {', '.join(sorted(unknown))}. Choose from {', '.join(NAMES)}.")
        english = json.loads((folder / "en.json").read_text(encoding="utf-8"))
        for lang in languages or [c for c in NAMES if c != "en"]:
            shipped = json.loads((folder / f"{lang}.json").read_text(encoding="utf-8")) if lang in BUILT_IN else {}
            texts = list(dict.fromkeys(v for k, v in english.items() if k not in shipped and re.search(r"[A-Za-z]{2}", v)))
            todo = [t for t in texts if t not in translator.known(texts, lang)][:limit]
            done = 0
            for i in range(0, len(todo), 40):
                got = translator.translate_page(todo[i:i + 40], lang, private=False, is_interface=True)
                done += len(got)
                self.stdout.write(f"{NAMES[lang]}: {done} of {len(todo)}")
                if not got and sunbird.is_configured():
                    raise CommandError("The translation service stopped answering. Run this again later to continue.")
            # Wording a visitor already had translated on a page belongs to the interface too.
            keys = [text_key(t) for t in texts]
            Phrase.objects.filter(target=lang, source_key__in=keys).update(is_interface=True)
            self.stdout.write(self.style.SUCCESS(f"{NAMES[lang]}: {len(texts) - len(todo) + done} of {len(texts)} phrases ready."))
