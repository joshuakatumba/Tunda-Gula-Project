#!/usr/bin/env python3
"""
Native-speaker review of the app's Luganda and Swahili.

  python translations/review.py build <drafts.json>   write translations/review.xlsx
  python translations/review.py fill <drafts.json>    put the drafts in the app until they are reviewed
  python translations/review.py apply [review.xlsx]   copy reviewed phrases into the app

`apply` takes only rows a reviewer marked "Correct" or wrote a correction for;
everything else keeps what the app has now. It updates frontend/src/i18n/{lg,sw}.json and
writes translations/approved.json for `manage.py vici_import_reviewed`.
Needs openpyxl (pip install openpyxl).
"""

import json
import re
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.worksheet.datavalidation import DataValidation

HERE = Path(__file__).resolve().parent
I18N = HERE.parent / "frontend" / "src" / "i18n"
SHEETS = {"Luganda": "lg", "Swahili": "sw"}
HEADERS = ["No.", "Where it appears", "English", "Draft", "Is the draft right?", "Your correction", "Comment", "Key"]
WIDTHS = [6, 22, 48, 48, 18, 48, 30, 14]
OK, FIX = "Correct", "Needs fixing"
PLACES = {
    "vici": "Vici, the assistant", "limit": "Plans and limits", "seller": "Seller pages",
    "site": "Public website", "mk": "Marketplace", "ws.st": "Settings", "ws.scm": "Supply chain", "ws.f": "Form field",
    "ws.fin": "Financing", "ws.sv": "Services", "ws.mk": "Marketplace (workspace)", "ws.tr": "Traceability",
    "ws.pr": "Projects", "ws.dash": "Dashboard", "ws.rp": "Reports", "ws.feature": "Plan features",
    "ws.status": "Status label", "ws.orgtype": "Organization type", "ws.doc": "Document type", "ws.input": "Input type",
    "ws.event": "Batch timeline", "ws.type": "Search result type", "ws.plan_d": "Plan description", "ws.msg": "Messages",
}
NOTES = {
    "ws.by": "Column heading: the person who recorded it", "ws.none": "Choice in a list", "ws.f.movement": "Stock coming in or being adjusted",
    "ws.sv.per": "Price per trip, day, acre…", "mk.less": "Button: lower the quantity", "mk.more": "Button: raise the quantity",
    "mk.available_in": "Followed by a month", "mk.buy_as": "Followed by: Myself, or an organization", "ws.st.w_gross": "Before commission",
    "ws.st.w_net": "After commission", "ws.fin.ev_captured_at": "Date the evidence was copied", "mk.yours": "Your own buyer request",
    "ws.tr.internal": "Event not shown to the public", "ws.withdraw": "Take back a quotation or request",
}
PLACEHOLDER = re.compile(r"\{\{\w+\}\}")


def place(key):
    return PLACES.get(".".join(key.split(".")[:2])) or PLACES.get(key.split(".")[0], "Workspace")


def build(drafts_path):
    rows = json.loads(Path(drafts_path).read_text(encoding="utf-8"))
    wb = Workbook()
    guide = wb.active
    guide.title = "Read first"
    lines = [
        "TundaGula translation review", "",
        "TundaGula is used by cooperatives, traders and NGOs to buy produce from farmers, pay them and sell it. "
        "The drafts were written by an AI and no native speaker has checked them yet.", "",
        "1. Open the sheet for your language: Luganda or Swahili.",
        f"2. Read the English and the draft. If the draft is right, choose “{OK}” in column E.",
        f"3. If it is wrong or sounds unnatural, choose “{FIX}” and write the better version in column F.",
        "4. Keep anything in double curly brackets exactly as it is, for example {{n}} or {{total}}. "
        "The app puts a number or name there. You may move it within the sentence.",
        "5. Use the everyday words a farmer or clerk would use. Keep button text short.",
        "6. The app already shows these drafts. Rows you leave blank keep the draft. You can stop and continue later.",
    ]
    for i, line in enumerate(lines, 1):
        guide.cell(i, 1, line).alignment = Alignment(wrap_text=True, vertical="top")
    guide["A1"].font = Font(bold=True, size=16)
    guide.column_dimensions["A"].width = 100
    top = len(lines) + 2
    for col, text in enumerate(["Progress", "Reviewed", "Total"], 1):
        guide.cell(top, col, text).font = Font(bold=True)
    last = len(rows) + 1
    head, entry = PatternFill("solid", fgColor="163300"), PatternFill("solid", fgColor="F3FBEE")
    rule = Border(bottom=Side(style="thin", color="D5DDD0"))
    for n, (name, lang) in enumerate(SHEETS.items(), 1):
        guide.cell(top + n, 1, name)
        guide.cell(top + n, 2, f'=SUMPRODUCT(--((({name}!E2:E{last}="{OK}")+({name}!F2:F{last}<>""))>0))')
        guide.cell(top + n, 3, len(rows))
        ws = wb.create_sheet(name)
        ws.append(HEADERS)
        for i, r in enumerate(rows, 1):
            note = next((NOTES[k] for k in r["keys"] if k in NOTES), "")
            where = place(r["keys"][0]) + (f". {note}" if note else "")
            ws.append([i, where, r["en"], r[lang], None, None, None, r["keys"][0]])
        for col, width in enumerate(WIDTHS):
            letter = "ABCDEFGH"[col]
            ws.column_dimensions[letter].width = width
            cell = ws[f"{letter}1"]
            cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions["H"].hidden = True
        for row in ws.iter_rows(min_row=2, max_row=last):
            for cell in row:
                cell.alignment, cell.border = Alignment(wrap_text=True, vertical="top"), rule
                if cell.column_letter in "CDF":
                    cell.number_format = "@"
                if cell.column_letter in "EFG":
                    cell.fill, cell.protection = entry, Protection(locked=False)
        choice = DataValidation(type="list", formula1=f'"{OK},{FIX}"', allow_blank=True, showErrorMessage=True)
        ws.add_data_validation(choice)
        choice.add(f"E2:E{last}")
        ws.conditional_formatting.add(f"F2:F{last}", FormulaRule(
            formula=[f'AND($E2="{FIX}",$F2="")'], fill=PatternFill("solid", bgColor="FBD9DB")))
        ws.freeze_panes, ws.auto_filter.ref = "D2", f"A1:H{last}"  # H too, or sorting would part keys from phrases
        ws.protection.sheet = True  # no password: only guards against typing over the English
        for allowed in ("formatColumns", "formatRows", "autoFilter", "sort"):
            setattr(ws.protection, allowed, False)
        ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = "1:1"
    guide.page_setup.fitToHeight = 0
    guide.sheet_properties.pageSetUpPr.fitToPage = True
    for col in "BC":
        guide[f"{col}{top}"].alignment = Alignment(horizontal="right")
    guide.column_dimensions["B"].width = guide.column_dimensions["C"].width = 12
    out = HERE / "review.xlsx"
    if out.exists():
        sys.exit(f"{out} already exists and may hold reviewers' work. Move it away first.")
    wb.save(out)
    print(f"{len(rows)} phrases in each language written to {out}")


def fill(drafts):
    """Show unreviewed drafts instead of English. Never replaces wording the app already has."""
    en = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
    rows = json.loads(Path(drafts).read_text(encoding="utf-8"))
    for name, lang in SHEETS.items():
        file = I18N / f"{lang}.json"
        current = json.loads(file.read_text(encoding="utf-8"))
        before = len(current)
        draft = {row["en"]: row[lang] for row in rows}
        for key, text in en.items():
            if key not in current and text in draft:
                current[key] = draft[text]
        file.write_text(json.dumps({k: current[k] for k in en if k in current}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{name}: {len(current) - before} drafts added, {len(en) - len(current)} phrases still in English")


def apply(path):
    en = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
    by_text = {}
    for key, text in en.items():
        by_text.setdefault(text, []).append(key)
    wb = load_workbook(path, data_only=True)
    approved, problems = [], []
    for name, lang in SHEETS.items():
        file = I18N / f"{lang}.json"
        current = json.loads(file.read_text(encoding="utf-8"))
        added = {}
        for n, row in enumerate(wb[name].iter_rows(min_row=2, values_only=True), 2):
            english, draft, verdict, fix, key = row[2], row[3], row[4], str(row[5] or "").strip(), row[7]
            text = fix or (str(draft).strip() if verdict == OK else "")
            if not text:
                if verdict == FIX:
                    problems.append(f"{name} row {n}: marked “{FIX}” but no correction written")
                continue
            if en.get(key) != english:
                problems.append(f"{name} row {n}: the English has changed in the app since this sheet was made")
                continue
            if sorted(PLACEHOLDER.findall(text)) != sorted(PLACEHOLDER.findall(english)):
                problems.append(f"{name} row {n}: the parts in {{{{ }}}} do not match the English")
                continue
            for k in by_text[english]:
                if k not in current or k == key or current[k] == current.get(key):
                    added[k] = text
            if not PLACEHOLDER.search(english):
                approved.append({"source_text": english, "target": lang, "machine_text": draft, "corrected_text": text})
        current.update(added)
        file.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{name}: {len(added)} phrases added to the app")
    (HERE / "approved.json").write_text(json.dumps(approved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(approved)} approved translations written to translations/approved.json")
    if problems:
        print(f"\nSkipped {len(problems)} rows:\n" + "\n".join(problems))


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"] and len(sys.argv) == 3:
        build(sys.argv[2])
    elif sys.argv[1:2] == ["fill"] and len(sys.argv) == 3:
        fill(sys.argv[2])
    elif sys.argv[1:2] == ["apply"] and len(sys.argv) <= 3:
        apply(sys.argv[2] if len(sys.argv) == 3 else HERE / "review.xlsx")
    else:
        sys.exit(__doc__)
