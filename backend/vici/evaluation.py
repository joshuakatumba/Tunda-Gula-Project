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
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import understand
from .insight_tools import insight_intent

CASES = Path(__file__).parent / "evals" / "cases.jsonl"
MAX_WORDS = 45  # a reply longer than this is too long to read on a phone or hear aloud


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
        if live:
            checks += [("length", self.short_ok), ("facts", self.facts_ok)]
        return [name for name, ok in checks if not ok]


def every_tool():
    from .agent import definitions_for

    return {d["name"] for d in definitions_for("owner")}


def offline(case, allowed):
    """How the code routes the message today, with no model."""
    r = understand.read(case["text"], allowed)
    return Result(case, intent=r.intent, tool=r.tool, args=r.args)


def baseline(case, allowed):
    """How the code routed it before the word reader: insight keywords only."""
    found = insight_intent(case["text"], allowed)
    if not found:
        return Result(case)
    return Result(case, intent=found[0], tool=found[0], args=found[1])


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


def by_language(results):
    langs = sorted({r.case.get("lang", "en") for r in results})
    return {lang: sum(r.intent_ok for r in results if r.case.get("lang") == lang)
            / max(1, sum(1 for r in results if r.case.get("lang") == lang)) for lang in langs}


def worst(results, n=10, live_run=False):
    failing = [r for r in results if r.failures(live_run)]
    return sorted(failing, key=lambda r: -len(r.failures(live_run)))[:n]


def words_of(text):
    return re.findall(r"[a-z']+", understand.normalise(text))
