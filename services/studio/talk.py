"""The free-form side of the demo interview (WEB-062): the owner talks, the host lists what it understood with the
owner's own words, and nothing counts until the owner says yes. Without an AI connection this module is not used."""
from __future__ import annotations

import json

from interview.extract import _norm, is_unknown, parse_deterministic, plain_yes_no
from interview.free_text import read_by_code, tell

from .server import ENGINE_NAME

SHORT = 8  # words: longer text is a description, never one answer (a paragraph is not a company name)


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
        for qid in [x for x in r.understood if _unsendable(s.answers[x])]:
            self.iv.reject(s, qid)
            r.understood.remove(qid)
            r.dropped += 1
        for qid in [x for x in r.changed if _unsendable(s.pending[x])]:
            self.iv.resolve_contradiction(s, qid, False)
            r.changed.remove(qid)
            r.dropped += 1
        if r.failed:  # a number that code read is waiting for a yes: then the message is not also an answer
            alone = q and not waiting and not self.open(s) and 0 < len(_norm(text).split()) <= SHORT
            return [words["ai_down"], *(self._answer(s, text, words) if alone else [])]
        lines = [words[k] for k, on in (("flagged", r.suspicious), ("outside", r.other_requests),
                                        ("hidden_number", r.hidden), ("left_out", r.dropped)) if on]
        return lines or ([] if r.understood or r.changed else [words["nothing"]])

    def _answer(self, s, text: str, words: dict) -> list:
        asked = s.current
        took = asked in self.iv.answer(s, text).accepted
        return [] if took or s.current != asked else [words["retry"]]

    def summary(self, s, lang: str, words: dict) -> list:
        """What is waiting for a yes, in the order of the questions, each new fact with the owner's words. A choice or a
        yes/no that code could not read in those words asks the owner to check it; a changed one always does, because
        its words are not kept."""
        lines = []
        for q in self.iv.catalog.questions:
            a, new = s.answers.get(q.id), s.pending.get(q.id)
            if new is not None:
                line = words["change" if read_by_code(q, new, "") else "change_unread"]
                lines.append(line.format(question=q.text[lang], old=_show(q, a["values"], lang), new=_show(q, new, lang)))
            elif a and a["status"] == "proposed":
                quote = a.get("quote", "")
                line = words["fact" if read_by_code(q, a["values"], quote) else "fact_unread"]
                lines.append(line.format(question=q.text[lang], value=_show(q, a["values"], lang), quote=quote))
        return ["\n".join([words["understood"], *lines]), words["check"]] if lines else []

    @staticmethod
    def noted(s) -> list:
        """Requests for a person, in the owner's words, once each."""
        return list(dict.fromkeys(f["detail"] for f in s.flags
                                  if f["kind"] == "outside_request" and not _unsendable(f["detail"])))
