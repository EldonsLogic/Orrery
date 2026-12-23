"""The free-form side of the demo interview (WEB-062): the owner talks, the host lists what it understood with the
owner's own words, and nothing counts until the owner says yes. Without an AI connection this module is not used."""
from __future__ import annotations

import json

from interview.agent import SENTINELS
from interview.extract import _norm, is_unknown, parse_deterministic, plain_yes_no
from interview.free_text import tell
from quote.pricebook import MARKET_CURRENCY

from . import _paths as P
from .server import ENGINE_NAME

SHORT = 8  # words: longer text is a description, never one answer (a paragraph is not a company name)


# The short name of each line, the same words the plan screen uses ("Company name"), so the two cannot drift.
NAMES = {lang: json.loads((P.REPO / "web" / "app" / "messages" / f"{lang}.json").read_text(encoding="utf-8"))["planOrigins"]["line"]
         for lang in ("en", "ar")}


MONEY = ("q_sales_order_threshold", "q_po_threshold")
PERCENT = ("q_discount_threshold",)


def _currency(s) -> str:
    """The currency the owner named, else the one of the country they named, else none. By code, never by the AI."""
    said = {k: v for q in ("q_country", "q_currency")
            for k, v in {**(s.answers.get(q) or {}).get("values", {}), **(s.pending.get(q) or {})}.items()
            if v not in SENTINELS}  # a usual setting's marker is no currency
    return str(said.get("currency") or MARKET_CURRENCY.get(str(said.get("country", "")).upper(), ""))


def _unsendable(value) -> bool:
    """The engine's name (ADR-0016) or a character that cannot be sent."""
    text = json.dumps(value, ensure_ascii=False)
    return bool(ENGINE_NAME.search(text)) or any("\ud800" <= c <= "\udfff" for c in text)


def _direct(q, text: str) -> bool:
    """A plain answer to the question just asked, which code reads without the AI."""
    n = len(_norm(text).split())
    if is_unknown(text):
        return n <= 5
    if q.type == "boolean":
        return plain_yes_no(text) is not None
    if q.type in ("integer", "number") and n > 1:
        return False  # "2 branches" is not an answer about days
    return n <= 4 and parse_deterministic(q, text) is not None


def _show(q, values: dict, lang: str) -> str:
    labels = {v: names.get(lang) or names["en"] for v, names in q.options}
    out = []
    for v in values.values():
        for x in v if isinstance(v, list) else [v]:
            shown = labels.get(x) if not isinstance(x, (int, float)) or isinstance(x, bool) else f"{x:,}"
            if (shown or str(x)) not in out:
                out.append(shown or str(x))
    return " / ".join(out)


class Talk:
    def __init__(self, interviewer, port):
        self.iv, self.port = interviewer, port

    @staticmethod
    def open(s) -> list:
        """Question ids waiting for the owner's yes."""
        return [q for q, a in s.answers.items() if a["status"] == "proposed"] + list(s.pending)

    def _settle(self, s, yes: bool) -> None:
        for qid in [q for q, a in s.answers.items() if a["status"] == "proposed"]:
            (self.iv.confirm if yes else self.iv.reject)(s, qid)
        for qid in list(s.pending):
            self.iv.resolve_contradiction(s, qid, yes)
        self.iv.advance(s)

    def can_finish(self, s) -> bool:
        """Every required question is answered, so the rest may take the usual settings."""
        return s.state != "complete" and all(q.id in s.answers for q in self.iv.catalog.questions if q.required)

    def reply(self, s, text: str, words: dict) -> list:
        """Handle one owner message; the lines to say before the summary or the next question."""
        waiting = self.open(s)
        if waiting and (answer := plain_yes_no(text)) is not None:
            self._settle(s, answer)
            return [words["saved" if answer else "removed"]]
        if not waiting and _norm(text) == _norm(words["usual_reply"]):
            if self.can_finish(s):
                self.iv.use_defaults(s)
            return []  # a required answer is missing: its question is asked again
        q = self.iv.catalog.get(s.current) if s.current else None
        if not waiting and q and _direct(q, text):
            return self._answer(s, text, words)
        r = tell(self.iv, s, text, self.port)
        if r.failed:
            short = 0 < len(_norm(text).split()) <= SHORT
            return [words["ai_down"], *(self._answer(s, text, words) if q and short and not waiting else [])]
        for qid in [x for x in r.understood if _unsendable(s.answers[x])]:
            self.iv.reject(s, qid)
            r.understood.remove(qid)
            r.dropped += 1
        for qid in [x for x in s.pending if _unsendable([s.pending[x], s.said.get(x)])]:
            self.iv.resolve_contradiction(s, qid, False)
            r.changed = [x for x in r.changed if x != qid]
            r.dropped += 1
        lines = [words[k] for k, on in (("flagged", r.suspicious), ("outside", r.other_requests),
                                        ("left_out", r.dropped)) if on]
        return lines or ([] if r.understood or r.changed else [words["nothing"]])

    def _answer(self, s, text: str, words: dict) -> list:
        asked = s.current
        self.iv.answer(s, text)
        if _unsendable(s.answers.get(asked)):  # not kept: a later change of it would show the old value
            del s.answers[asked]
            self.iv.advance(s)
        return [] if s.current != asked else [words["retry"]]

    def summary(self, s, lang: str, words: dict) -> list:
        """What is waiting for a yes, each line with the owner's words, in the order of the questions."""
        lines, currency = [], _currency(s)

        def value(q, values):
            text = _show(q, values, lang)
            return f"{currency}\u00a0{text}" if currency and q.id in MONEY else f"{text}%" if q.id in PERCENT else text
        for q in self.iv.catalog.questions:
            a, new = s.answers.get(q.id), s.pending.get(q.id)
            if new is not None:
                lines.append(words["change"].format(label=NAMES[lang][q.id], old=value(q, a["values"]),
                                                    new=value(q, new)))
            elif a and a["status"] == "proposed":
                lines.append(words["fact"].format(label=NAMES[lang][q.id], value=value(q, a["values"]),
                                                  quote=a.get("quote", "")))
        return ["\n".join([words["understood"], *lines]), words["check"]] if lines else []

    @staticmethod
    def noted(s) -> list:
        """Requests for a person, in the owner's words, once each."""
        return list(dict.fromkeys(f["detail"] for f in s.flags
                                  if f["kind"] == "outside_request" and not _unsendable(f["detail"])))
