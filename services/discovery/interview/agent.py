"""The interview state machine. Pure logic; the only outside call is the injected extraction port."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from .catalog import Catalog, Question, ValueRejected, instantiate_module, validate_values
from .extract import (MAX_DOC_TEXT, MAX_OWNER_TEXT, answers_too, clean_untrusted, detect_language, grounded,
                      is_unknown, parse_deterministic)
from .limits import LIMITS
from .session import MAX_QUOTE, Session

MIN_CONFIDENCE = 0.6
VAT_NUMBER = "q_vat_number"
# Defaults that name a rule of the template or country pack rather than a value to send to the instantiator.
SENTINELS = {"country_pack"}


class InterviewError(ValueError):
    """Misuse of the API (wrong question, finished session, over budget). Not an owner-facing message."""


def _cut(words: str) -> str:
    """The owner's words kept beside an answer, on one line; an ellipsis shows where a long message was cut."""
    words = " ".join(words.split())
    return words if len(words) <= MAX_QUOTE else words[:MAX_QUOTE - 1] + "…"


def _said(quote: str, around: tuple) -> dict:
    """What is kept of the owner's words: the quote, and what stands before and after it in their sentence."""
    return {**({"quote": _cut(quote)} if quote else {}), **({"around": list(around)} if around else {})}


class ExtractionPort(Protocol):
    """Injected model port. Receives untrusted text as data in `untrusted_text`; its reply is untrusted."""

    def extract(self, request: dict) -> Any: ...


@dataclass(frozen=True)
class Prompt:
    qid: str
    language: str
    section: str
    text: str
    options: tuple       # ((value, label), ...)
    index: int
    total: int

    def render(self) -> str:
        lines = [f"[{self.section}] {self.text}"]
        lines += [f"- {label}" for _, label in self.options]
        return "\n".join(lines)


@dataclass
class TurnResult:
    prompt: Optional[Prompt]
    accepted: list = field(default_factory=list)     # qids stored this turn
    flags: list = field(default_factory=list)        # flags raised this turn
    complete: bool = False


class Interviewer:
    def __init__(self, catalog: Catalog, port: Optional[ExtractionPort] = None, max_turns: int = 300,
                 max_port_calls: int = 100, max_retries: int = 2) -> None:
        self.catalog, self.port = catalog, port
        self.max_turns, self.max_port_calls, self.max_retries = max_turns, max_port_calls, max_retries

    # ------------------------------------------------------------------ lifecycle
    def start(self, session_id: str, language: str = "en") -> Session:
        if language not in ("ar", "en"):
            raise InterviewError("language must be ar or en")
        s = Session(session_id, language)
        self._advance(s)
        return s

    def prompt(self, s: Session) -> Optional[Prompt]:
        q = self.catalog.get(s.current) if s.current else None
        if q is None:
            return None
        lang = s.language
        opts = tuple((v, labels.get(lang) or labels.get("en", str(v))) for v, labels in q.options)
        return Prompt(q.id, lang, q.section_title.get(lang, q.section), q.text.get(lang) or q.text["en"], opts,
                      self.catalog.ids().index(q.id) + 1, len(self.catalog.questions))

    def begin_turn(self, s: Session, qid: Optional[str] = None) -> None:
        if s.turns >= self.max_turns:
            s.flag("budget", qid, "turn limit reached")
            raise InterviewError("turn limit reached")
        s.turns += 1

    def advance(self, s: Session) -> None:
        """Re-check the answers against each other and move to the next open question."""
        self._cross_checks(s)
        self._advance(s)

    def _advance(self, s: Session) -> None:
        for q in self.catalog.questions:
            if q.id == "q_vat_number" and self._no_vat(s):
                s.retries.pop(q.id, None)  # so it is asked once the No becomes a Yes, whatever happened before
                continue
            if q.id not in s.answers and s.retries.get(q.id, 0) <= self.max_retries:
                s.current, s.state = q.id, "asking"
                return
        s.current, s.state = None, "complete"

    def _no_vat(self, s: Session) -> bool:
        """There is no VAT number to ask for: the owner's own No, or a country where we found no VAT."""
        return (self._val(s, "q_vat_registered", "vat_registered") is False
                or not instantiate_module().vat_applies(self._val(s, "q_country", "country")))

    def country(self, s: Session) -> Optional[str]:
        """The country the owner gave, or None: it decides how long a VAT number is."""
        return self._val(s, "q_country", "country")

    @staticmethod
    def registered(s: Session) -> bool:
        """Yes to VAT registration: the owner's own, or the one that stands because they gave a VAT number (`_use_default`)."""
        a = s.answers.get("q_vat_registered")
        return bool(a) and a["status"] != "proposed" and a["values"]["vat_registered"] is True

    def number_again(self, s: Session) -> bool:
        """The owner's VAT number did not fit their country (`_cross_checks`), and the plan still has a place for the right one."""
        return bool(s.misfit) and VAT_NUMBER not in s.answers and not self._no_vat(s)

    def number_needed(self, s: Session) -> bool:
        """The company is registered for VAT, its country's e-invoicing needs the VAT number, and there is none yet."""
        return (VAT_NUMBER not in s.answers and self.registered(s)
                and instantiate_module().number_first(self._val(s, "q_country", "country")))

    def takes_number(self, s: Session) -> bool:
        """A registration number still has a place: the question for one is to come, or the plan lacks the VAT number."""
        to_come = {q for q in ("q_cr_number", VAT_NUMBER) if q not in s.answers and s.retries.get(q, 0) <= self.max_retries}
        vat = VAT_NUMBER not in s.answers and not self._no_vat(s) and (VAT_NUMBER in to_come or self.registered(s))
        return vat or "q_cr_number" in to_come

    # ------------------------------------------------------------------ owner turn
    def answer(self, s: Session, owner_text: str, qid: Optional[str] = None, sure: bool = True) -> TurnResult:
        """Process one owner message for the current question, or for `qid` (a correction). What code or a sure model reads counts
        at once; the owner sees it again on the plan page and the approval page. What the model is not sure of waits for a yes.
        With `sure=False` all of it is kept with the owner's words and waits for a yes."""
        qid = qid or s.current
        q = self.catalog.get(qid) if qid else None
        if q is None:
            raise InterviewError("no question to answer")
        self.begin_turn(s, qid)
        mark = len(s.flags)
        text, hits = clean_untrusted(owner_text, MAX_OWNER_TEXT)
        if hits:
            s.flag("injection_suspected", qid, "instruction-like text in owner message: "
                   + ",".join(sorted({h[0] for h in hits})))
        s.language = detect_language(text, s.language)
        accepted: list = []
        if not text.strip():
            self._fail(s, q, "empty answer")
        elif is_unknown(text) and answers_too(text):
            self._fail(s, q, "an answer beside \"I don't know\"")
        elif is_unknown(text):
            self._use_default(s, q, accepted)
        else:
            values, confident = parse_deterministic(q, text), True
            try:
                values = validate_values(q, values) if values is not None else None
            except ValueRejected as e:
                s.flag("extraction_rejected", q.id, f"value rejected: {e}")
                values = None
                self._fail(s, q, "out of range")
                self._cross_checks(s)
                self._advance(s)
                return TurnResult(self.prompt(s), accepted, s.flags[mark:], s.state == "complete")
            if values is None:
                values, confident = self._ask_port(s, q, text, "owner")
            if values is not None and not grounded(q, values, text):
                s.flag("ungrounded", q.id, "model value not found in the owner's text; discarded")
                values = None
            if values is None:
                self._fail(s, q, "not understood")
            else:
                if not confident:
                    s.flag("uncertain", q.id, "low confidence; the owner must confirm")
                if self._store(s, q, values, "owner", "confirmed" if confident and sure else "proposed", None, text.strip()):
                    accepted.append(q.id)
        self._cross_checks(s)
        self._advance(s)
        return TurnResult(self.prompt(s), accepted, s.flags[mark:], s.state == "complete")

    def _fail(self, s: Session, q: Question, why: str) -> None:
        s.retries[q.id] = s.retries.get(q.id, 0) + 1
        s.flag("extraction_rejected", q.id, why)

    def _use_default(self, s: Session, q: Question, accepted: list) -> None:
        s.flag("uncertain", q.id, "owner does not know")
        if q.default is None:  # a required question is asked again, then left open; any other one is left open at once
            s.retries[q.id] = s.retries.get(q.id, 0) + 1 if q.required else self.max_retries + 1
            return
        key, usual = q.keys[0], q.default
        if q.id == "q_vat_registered" and (self._val(s, "q_vat_number", "vat_number") is not None or s.misfit):
            usual = True  # a company that has a VAT number is registered, also when the one it gave has to be asked for again
        if len(q.keys) == 1 and q.id not in s.answers:
            s.answers[q.id] = {"values": {key: usual}, "source": "template", "status": "default"}
            accepted.append(q.id)

    def use_defaults(self, s: Session) -> None:
        """The owner takes the usual setting for every open optional question; one with no usual setting stays open. A VAT number that
        the plan needs, or that did not fit the country, is asked for first, and so is a limit that the owner typed an amount for
        (`amount_typed`): only at its own question does this reply settle it too."""
        ask = (s.current != VAT_NUMBER and s.retries.get(VAT_NUMBER, 0) <= self.max_retries
               and (self.number_needed(s) or self.number_again(s)))
        typed = [x for x in s.unread if x != s.current and s.retries.get(x, 0) <= self.max_retries]  # asked for first, in the same way
        for q in self.catalog.questions:
            if q.id not in s.answers and not q.required and not (ask and q.id == VAT_NUMBER) and q.id not in typed:
                self._use_default(s, q, [])
                if q.id not in s.answers:
                    s.retries[q.id] = self.max_retries + 1
        self.advance(s)

    # ------------------------------------------------------------------ model port
    def _call(self, s: Session, request: dict) -> Any:
        return self.call_port(s, self.port, request)

    def call_port(self, s: Session, port: Optional[ExtractionPort], request: dict) -> Any:
        if port is None:
            return None
        if s.port_calls >= self.max_port_calls:
            s.flag("budget", None, "model call limit reached")
            return None
        s.port_calls += 1
        try:
            return port.extract(request)
        except Exception as e:  # noqa: BLE001 - any port failure fails closed
            s.flag("extraction_rejected", request.get("question", {}).get("id"), f"model port error: {type(e).__name__}")
            return None

    @staticmethod
    def _qview(q: Question) -> dict:
        return {"id": q.id, "type": q.type, "answer_keys": list(q.keys), "options": q.option_values()}

    def _ask_port(self, s: Session, q: Question, text: str, source: str) -> tuple:
        """(values or None, confident). Anything malformed returns (None, True) after a flag."""
        reply = self._call(s, {"task": "extract_answer", "question": self._qview(q), "language": s.language,
                               "source": source, "untrusted_text": text})
        return self._check_reply(s, q, reply)

    def _check_reply(self, s: Session, q: Question, reply: Any) -> tuple:
        if reply is None:
            return None, True
        try:
            if (not isinstance(reply, dict) or not set(reply) <= {"values", "confidence", "unsure"}
                    or "values" not in reply):
                raise ValueRejected("reply shape")
            conf, unsure = reply.get("confidence", 1.0), reply.get("unsure", False)
            if (isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1
                    or not isinstance(unsure, bool)):
                raise ValueRejected("confidence or unsure")
            values = validate_values(q, reply["values"])
        except ValueRejected as e:
            s.flag("extraction_rejected", q.id, f"model output rejected: {e}")
            return None, True
        return values, not unsure and conf >= MIN_CONFIDENCE

    # ------------------------------------------------------------------ documents
    def ingest_document(self, s: Session, text: str, name: str = "document") -> TurnResult:
        """Owner-supplied document text. Values found become `proposed`; the owner confirms each one."""
        mark = len(s.flags)
        clean, hits = clean_untrusted(text, MAX_DOC_TEXT)
        label = clean_untrusted(name, 80)[0][:80] or "document"
        if hits:
            s.flag("injection_suspected", None, f"instruction-like text in {label}: "
                   + ",".join(sorted({h[0] for h in hits})))
        todo = list(self.catalog.questions)
        reply = self._call(s, {"task": "extract_document", "language": s.language, "source": "document",
                               "document_name": label, "untrusted_text": clean,
                               "questions": [self._qview(q) for q in todo]}) if clean.strip() and todo else None
        accepted: list = []
        found = reply.get("answers") if isinstance(reply, dict) and set(reply) == {"answers"} else None
        if reply is not None and not isinstance(found, dict):
            s.flag("extraction_rejected", None, "model output rejected: document reply shape")
            found = {}
        for qid, item in (found or {}).items():
            q = self.catalog.get(qid) if isinstance(qid, str) else None
            if q is None or q not in todo:
                s.flag("extraction_rejected", None, "model answered a question that was not asked")
                continue
            values, _ = self._check_reply(s, q, item)
            if values is not None and not grounded(q, values, clean):
                s.flag("ungrounded", q.id, "document value not found in the document; discarded")
                values = None
            if values is not None and self._store(s, q, values, "document", "proposed", label):
                accepted.append(q.id)
        self._cross_checks(s)
        self._advance(s)
        return TurnResult(self.prompt(s), accepted, s.flags[mark:], s.state == "complete")

    # ------------------------------------------------------------------ storing and review
    def _store(self, s: Session, q: Question, values: dict, source: str, status: str, doc: Optional[str],
               quote: str = "", around: tuple = ()) -> bool:
        s.offers.pop(q.id, None)  # the owner said it plainly: there is nothing left to ask
        s.doubts.pop(q.id, None)
        old = s.answers.get(q.id)
        if old and old["status"] == "confirmed" and old["values"] != values:
            s.pending[q.id] = values
            s.said.pop(q.id, None)
            if quote:
                s.said[q.id] = _said(quote, around)
            s.flag("contradiction", q.id, f"new {source} value differs from the confirmed one; kept the old")
            return False
        if old and old["status"] == "confirmed" and old["values"] == values:
            if source == "owner" and s.pending.pop(q.id, None) is not None:  # the owner went back to the confirmed value
                s.said.pop(q.id, None)
                if quote:
                    old.pop("around", None)
                    old.update(_said(quote, around))
            return False
        s.answers[q.id] = {"values": values, "source": source, "status": status, **({"doc": doc} if doc else {}),
                           **_said(quote, around)}
        s.unread = [x for x in s.unread if x != q.id]
        self._asked_anew(s, q.id)
        return True

    def _asked_anew(self, s: Session, qid: str) -> None:
        """Earlier failed answers no longer count. A question that the owner left open stays so, also when they take back what they said
        later: a finished plan is not opened by that."""
        if s.retries.get(qid, 0) <= self.max_retries:
            s.retries.pop(qid, None)

    def propose(self, s: Session, q: Question, values: dict, quote: str, around: tuple = ()) -> bool:
        """Store one fact from a free-form message, with the owner's words, until the owner confirms it."""
        if q.id == "q_country":
            self._other_country(s, values["country"])
        return self._store(s, q, values, "owner", "proposed", None, quote, around)

    def _other_country(self, s: Session, country: str) -> None:
        """The owner corrects the country. A registration number that still waits for a yes was given for the one before, whatever its length: it is
        not confirmed with the new one, and its question is open again. (A confirmed one is looked at when the new country is confirmed.)"""
        before = s.pending.get("q_country") or s.answers.get("q_country", {}).get("values")
        if not before or before["country"] == country:
            return
        for qid in (VAT_NUMBER, "q_cr_number"):
            waits = s.pending.pop(qid, None) is not None
            s.said.pop(qid, None)
            if s.answers.get(qid, {}).get("status") == "proposed":
                self.ask_again(s, qid)
                waits = True
            if waits and qid == VAT_NUMBER and VAT_NUMBER not in s.answers:
                s.misfit = "told"  # the company is registered somewhere, and the chat says what became of the number (`tell`)

    def confirm(self, s: Session, qid: str) -> None:
        a = s.answers.get(qid)
        if not a or a["status"] != "proposed":
            raise InterviewError("nothing proposed for that question")
        a["status"] = "confirmed"
        self._cross_checks(s)

    def reject(self, s: Session, qid: str) -> None:
        a = s.answers.get(qid)
        if not a or a["status"] != "proposed":
            raise InterviewError("nothing proposed for that question")
        del s.answers[qid]
        s.doubts.pop(qid, None)
        self._asked_anew(s, qid)
        self.amount_typed(s, qid)
        self._advance(s)

    def amount_typed(self, s: Session, *qids: str) -> None:
        """The owner typed an amount for these limits that is not kept. Unless another one of theirs stands, the question is asked, also in
        place of a usual setting, but for one in a finished plan: that stays as it is until a yes."""
        for qid in qids:
            if qid in LIMITS and (qid not in s.answers or s.answers[qid]["status"] == "default" and s.state != "complete"):
                self.ask_again(s, qid)
                s.unread = [x for x in LIMITS if x in (*s.unread, qid)]

    @staticmethod
    def ask_again(s: Session, *qids: str) -> None:
        """These answers no longer hold: their questions are open again, from the next `advance` on."""
        for qid in qids:
            s.answers.pop(qid, None)
            s.retries.pop(qid, None)

    def resolve_contradiction(self, s: Session, qid: str, keep_new: bool) -> None:
        if qid not in s.pending:
            raise InterviewError("no open contradiction for that question")
        new, words = s.pending.pop(qid), s.said.pop(qid, None)
        s.doubts.pop(qid, None)
        if keep_new:
            s.answers[qid] = {"values": new, "source": "owner", "status": "confirmed", **(words or {})}
            if qid == "q_country" and instantiate_module().vat_applies(new["country"]):  # what was said about VAT was for the old country
                if self._val(s, "q_vat_registered", "vat_registered") is False:
                    s.misfit = ""  # their own No stood beside that number; else it still says that the company is registered somewhere
                elif (number := self._val(s, VAT_NUMBER, "vat_number")) and VAT_NUMBER not in s.pending:  # one that fitted says so too
                    s.misfit = "told" if instantiate_module().number_fits("vat_number", number, new["country"]) else "new"
                self.ask_again(s, *(x for x in ("q_vat_registered", "q_vat_number") if s.answers.get(x, {}).get("status") != "proposed"))
            self._cross_checks(s)

    def _val(self, s: Session, qid: str, key: Optional[str] = None) -> Any:
        a = s.answers.get(qid)
        if not a or a["status"] != "confirmed":
            return None
        return a["values"].get(key or qid)

    def _cross_checks(self, s: Session) -> None:
        number, country, rules_of = self._val(s, VAT_NUMBER, "vat_number"), self.country(s), instantiate_module()
        if number and country and rules_of.vat_applies(country) and not rules_of.number_fits("vat_number", number, country):
            self.ask_again(s, VAT_NUMBER)  # it came before the country, and a plan there needs one of another length
            s.misfit = "new"
        rules = [
            ("vat_number given but the company is not VAT registered", self._val(s, "q_vat_registered", "vat_registered") is False
             and (self._val(s, "q_vat_number", "vat_number") is not None or bool(s.misfit)), "q_vat_number"),
            ("sales approver is the accountant but there is no finance department",
             self._val(s, "q_sales_approver") == "accountant" and self._val(s, "q_finance_department") is False,
             "q_sales_approver"),
        ]
        for detail, hit, qid in rules:
            if hit and not any(f["kind"] == "cross_check" and f["detail"] == detail[:200] for f in s.flags):
                s.flag("cross_check", qid, detail)

    # ------------------------------------------------------------------ output
    def draft_input(self, s: Session) -> dict:
        """Blueprint-draft input for the template instantiator. A proposal for a human; never a Blueprint."""
        answers, interview, proposed, defaults = {}, {}, {}, []
        for q in self.catalog.questions:
            a = s.answers.get(q.id)
            if not a:
                continue
            if a["status"] == "proposed":
                proposed[q.id] = {"values": a["values"], "source": a["source"], **({"doc": a["doc"]} if "doc" in a else {})}
                continue
            if a["status"] == "default":
                defaults.append(q.id)
            if q.fills_by == "instantiate":
                answers.update({k: v for k, v in a["values"].items() if not (isinstance(v, str) and v in SENTINELS)})
            else:
                interview[q.id] = a["values"][q.id]
        errors, rules = [], instantiate_module()
        if not rules.vat_applies(answers.get("country")):  # the answers stay as given; the plan has no registration and no number
            answers["vat_registered"] = False
            answers.pop("vat_number", None)
        try:
            rules.check_answers(dict(answers))
        except Exception as e:  # noqa: BLE001 - InstantiationError from a script loaded by path
            errors.append(str(e))
        missing = [q.id for q in self.catalog.questions if q.required and q.id not in s.answers]
        ready = not (errors or missing or proposed or s.pending)
        return {"status": "draft", "requires_owner_approval": True, "template": dict(self.catalog.template),
                "answers": answers, "interview": interview, "proposed": proposed, "defaults_used": defaults,
                "open_contradictions": sorted(s.pending), "unanswered_required": missing,
                "validation_errors": errors, "flags": [dict(f) for f in s.flags], "ready": ready}
