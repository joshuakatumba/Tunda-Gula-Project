"""
Scoring Vici on the eval set in evals/cases.jsonl.

Each case is one message a farmer or clerk might send, in English, Luganda, Runyankore or
Kiswahili, with the request it makes (intent), the tool that answers it, the arguments the
words give (crop, region, days, page...) and, for live runs, facts the answer must contain.

Offline (free, no network): the word reader (understand.py) routes each message as the small
brain would before asking a model. `baseline` routes as the code did before the word reader:
only the five where/when-to-sell questions were picked by keyword; everything else needed a model.

Live (`--live`, costs money): each message goes through the real Claude loop for one organization,
and the tools it called, the answer's length and the facts in it are scored.

Every fourth case is held out ("test"): keywords are never tuned on it, so the test score shows how
well the reader handles messages it was not shaped around.

Record cases (intent "prepare_record") also carry the record the words must give: kind, quantity,
amount, product and date ("today", "yesterday", "day_before", or "future" when the words name a day still
to come and the card must ask for the day). Offline, a message goes through record_parser.task() first,
as in the chat, and every field is scored. `baseline` reads them with the parser alone (record_parser.parse,
as SpeakRecord did), since before this the chat had no record path at all.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from . import record_parser, understand
from .insight_tools import insight_intent

CASES = Path(__file__).parent / "evals" / "cases.jsonl"
MAX_WORDS = 45  # a reply longer than this is too long to read on a phone or hear aloud
# Record cases are read as if on this day, for an organization with these products.
TODAY = date(2026, 12, 30)
PRODUCTS = [(1, "Tomatoes", "kg"), (2, "Maize", "kg"), (3, "Beans", "bag"), (4, "Cows", "head"), (5, "Coffee", "kg"),
            (6, "Matooke", "bunch"), (7, "Eggs", "tray"), (8, "Milk", "litre")]
DAYS_AGO = {"today": 0, "yesterday": 1, "day_before": 2}
RECORD_FIELDS = ("kind", "quantity", "amount", "product", "date")


def load(path=None, split=None):
    rows = [json.loads(line) for line in Path(path or CASES).read_text().splitlines() if line.strip()]
    return [r for r in rows if split in (None, "all", r.get("split", "train"))]


@dataclass
class Result:
    case: dict
    intent: str | None = None
    tool: str | None = None
    args: dict = field(default_factory=dict)
    reply: str = ""
    record: dict | None = None

    @property
    def record_checks(self):
        """{field: right?} for a record case, else {}."""
        want = self.case.get("record")
        if not want:
            return {}
        got = self.record or {}
        if want["date"] == "future":
            day_ok = bool(got.get("future")) and "date" in (got.get("missing") or [])
        else:
            day_ok = got.get("date") == (TODAY - timedelta(days=DAYS_AGO[want["date"]])).isoformat() and not got.get("future")
        return {
            "kind": got.get("kind") == want["kind"],
            "quantity": got.get("quantity") == want.get("quantity"),
            "amount": got.get("amount") == want.get("amount"),
            "product": want.get("product") is None or (got.get("product") or "").lower() == want["product"].lower(),
            "date": day_ok,
        }

    @property
    def record_ok(self):
        return all(self.record_checks.values())

    @property
    def intent_ok(self):
        return self.intent == self.case["intent"]

    @property
    def tool_ok(self):
        return (self.tool or "none") == self.case["tool"]

    @property
    def args_ok(self):
        want = self.case.get("args") or {}
        return all(str(self.args.get(k, "")).lower() == str(v).lower() for k, v in want.items())

    @property
    def words(self):
        return len(self.reply.split())

    @property
    def short_ok(self):
        return self.words <= MAX_WORDS

    @property
    def facts_ok(self):
        return all(f.lower() in self.reply.lower() for f in self.case.get("facts") or [])

    def failures(self, live=False):
        checks = [("intent", self.intent_ok), ("tool", self.tool_ok), ("args", self.args_ok)]
        checks += [(f"record.{k}", ok) for k, ok in self.record_checks.items()]
        if live:
            checks += [("length", self.short_ok), ("facts", self.facts_ok)]
        return [name for name, ok in checks if not ok]


def every_tool():
    from .agent import definitions_for

    return {d["name"] for d in definitions_for("owner")}


def offline(case, allowed):
    """How the code routes the message today, with no model: a record first (as the chat does), then the reader."""
    record = record_parser.task(case["text"], TODAY, PRODUCTS)
    if record:
        return Result(case, intent="prepare_record", tool="prepare_record", record=record)
    r = understand.read(case["text"], allowed)
    return Result(case, intent=r.intent, tool=r.tool, args=r.args)


def baseline(case, allowed):
    """How the code routed it before the word reader: insight keywords only. Records: the parser alone."""
    record = record_parser.parse(case["text"], TODAY, PRODUCTS) if case.get("record") else None
    found = insight_intent(case["text"], allowed)
    if not found:
        return Result(case, record=record)
    return Result(case, intent=found[0], tool=found[0], args=found[1], record=record)


def live(case, org, membership, user):
    from .agent import chat

    out = chat([{"role": "user", "content": case["text"]}], org, membership, user, case.get("lang", "en"))
    tools = out.get("tools_used") or []
    tool = tools[0] if tools else None
    # A live answer shows only which tool ran; no tool is right for a greeting or a how-to question.
    intent = tool if tool else (case["intent"] if case["tool"] == "none" else None)
    return Result(case, intent=intent, tool=tool, args=case.get("args") or {}, reply=out.get("reply") or "")


def summary(results, live_run=False):
    n = len(results) or 1
    out = {
        "cases": len(results),
        "intent": sum(r.intent_ok for r in results) / n,
        "tool": sum(r.tool_ok for r in results) / n,
        "args": sum(r.args_ok for r in results) / n,
    }
    if live_run:
        out["short"] = sum(r.short_ok for r in results) / n
        out["facts"] = sum(r.facts_ok for r in results) / n
        out["mean_words"] = sum(r.words for r in results) / n
    return out


def record_summary(results):
    """Field by field, on the record cases; and how many other messages wrongly became a record card."""
    rows = [r for r in results if r.case.get("record")]
    others = [r for r in results if not r.case.get("record")]
    n = len(rows) or 1
    out = {"cases": len(rows), "card": sum(r.intent == "prepare_record" for r in rows) / n,
           "all_fields": sum(r.record_ok for r in rows) / n,
           "false_cards": sum(r.intent == "prepare_record" for r in others)}
    for k in RECORD_FIELDS:
        out[k] = sum(r.record_checks[k] for r in rows) / n
    return out


def by_language(results):
    langs = sorted({r.case.get("lang", "en") for r in results})
    return {lang: sum(r.intent_ok for r in results if r.case.get("lang") == lang)
            / max(1, sum(1 for r in results if r.case.get("lang") == lang)) for lang in langs}


def worst(results, n=10, live_run=False):
    failing = [r for r in results if r.failures(live_run)]
    return sorted(failing, key=lambda r: -len(r.failures(live_run)))[:n]


def words_of(text):
    return re.findall(r"[a-z']+", understand.normalise(text))
