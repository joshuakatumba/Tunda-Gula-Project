#!/usr/bin/env python3
"""
Native-speaker review of the Luganda and Kiswahili text, as one CSV file.

  python translations/review_csv.py export            write frontend/src/i18n/REVIEW_lg_sw.csv
  python translations/review_csv.py import [file.csv] copy corrections back into lg.json and sw.json

Columns: key, English, Luganda, Luganda corrected, Kiswahili, Kiswahili corrected.
Reviewers fill only the "corrected" columns; blank means the current text is right.
Import changes only the rows with a correction, keeps every {{placeholder}} check,
and edits the JSON line by line so the key order and layout stay the same.
No extra packages needed (only the Python standard library).
"""

import csv
import json
import re
import sys
from pathlib import Path

I18N = Path(__file__).resolve().parent.parent / "frontend" / "src" / "i18n"
CSV_PATH = I18N / "REVIEW_lg_sw.csv"
HEADERS = ["key", "English", "Luganda", "Luganda corrected", "Kiswahili", "Kiswahili corrected"]
LANGS = {"lg": "Luganda corrected", "sw": "Kiswahili corrected"}
PLACEHOLDER = re.compile(r"\{\{\w+\}\}")


def load(lang):
    return json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))


def export():
    en, lg, sw = load("en"), load("lg"), load("sw")
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:  # BOM so Excel opens it as UTF-8
        w = csv.writer(f)
        w.writerow(HEADERS)
        for key, english in en.items():
            w.writerow([key, english, lg.get(key, ""), "", sw.get(key, ""), ""])
    print(f"Wrote {len(en)} rows to {CSV_PATH}")


def set_value(text, key, value):
    pattern = re.compile(r'^(\s*' + re.escape(json.dumps(key, ensure_ascii=False)) + r'\s*:\s*)".*"(,?)\s*$', re.M)
    text, n = pattern.subn(lambda m: m.group(1) + json.dumps(value, ensure_ascii=False) + m.group(2), text, count=1)
    return text, n


def import_(path):
    en = load("en")
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    problems, changed = [], {lang: 0 for lang in LANGS}
    for lang, column in LANGS.items():
        file = I18N / f"{lang}.json"
        text = file.read_text(encoding="utf-8")
        for row in rows:
            key, fix = (row.get("key") or "").strip(), (row.get(column) or "").strip()
            if not fix:
                continue
            if key not in en:
                problems.append(f"{lang} {key}: no such key")
                continue
            if sorted(PLACEHOLDER.findall(fix)) != sorted(PLACEHOLDER.findall(en[key])):
                problems.append(f"{lang} {key}: keep these exactly: {' '.join(PLACEHOLDER.findall(en[key])) or '(none)'}")
                continue
            text, n = set_value(text, key, fix)
            if n:
                changed[lang] += 1
            else:
                problems.append(f"{lang} {key}: key not found in {file.name}")
        json.loads(text)  # never write a broken file
        file.write_text(text, encoding="utf-8")
    print(f"Updated {changed['lg']} Luganda and {changed['sw']} Kiswahili phrases.")
    for p in problems:
        print("  skipped:", p)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "export":
        export()
    elif cmd == "import":
        import_(sys.argv[2] if len(sys.argv) > 2 else CSV_PATH)
    else:
        sys.exit(__doc__)
