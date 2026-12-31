"""Loopback demo host for the app's chat and Blueprint screens (WEB-062). Synthetic data only; an AI reads free text only with --ai.

`python3 -m services.studio.apphost` from the repo root. It serves the OPR-020 agent stream over the Discovery interview and the
resulting Blueprint draft and its owner review to one synthetic owner who holds the token printed at start, and the report routes over synthetic
figures (demo_reports.py). It is a developer tool: it is
not the gateway and it refuses to bind beyond loopback. Decisions (approve, ask for changes, reject) are served only after the owner
enrolled an authenticator app at the host's terminal, each with a fresh TOTP step-up through the real identity and MFA services and
their test-only parts (local-only exception, ADR-0133, Q-897)."""
from __future__ import annotations

import argparse
import copy
import getpass
import hmac
import json
import logging
import os
import re
import secrets
import sys
import threading
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import _paths as P
from .server import ENGINE_NAME, LOOPBACK, StudioConfigError

for _sub in ("services/discovery", "services/discovery/templates", "services/operate", "services/blueprint/events"):
    if str(P.REPO / _sub) not in sys.path:
        sys.path.append(str(P.REPO / _sub))

from agui.audit import Auditor  # noqa: E402
from agui.core import Dependencies, authenticate, handle_request  # noqa: E402
from agui.errors import AuthFailure, InputRejected  # noqa: E402
from agui.events import MAX_FIELD_CHARS, sanitize  # noqa: E402
from agui.ports import Principal  # noqa: E402
from agui.request import MAX_BODY_BYTES  # noqa: E402
from instantiate import MAX_NAME, InstantiationError, instantiate, vat_applies  # noqa: E402
from interview import Interviewer, load_catalog  # noqa: E402
from interview.catalog import instantiate_module, without_personal  # noqa: E402
from interview.agent import VAT_NUMBER  # noqa: E402
from interview.apply_answers import apply_answers, usual_settings  # noqa: E402
from interview.extract import MAX_DIGITS, NO, YES, asks, long_number, number_copy, number_spans, plain_yes_no, unclear_number  # noqa: E402
from interview.free_text import REGISTRATION, hide_registration, named_number, number_alone, unfit_number, vat_number_in  # noqa: E402
from interview.number_words import read  # noqa: E402
from quote.pricebook import MARKET_CURRENCY  # noqa: E402

from owner_approval.errors import OwnerApprovalError  # noqa: E402

from .decide import Approvals, StepUp, precheck, request_digest, with_ticket  # noqa: E402
from .digests import content_digest, worked_out_anew  # noqa: E402
from .demo_identity import DemoIdentity, IdentityError  # noqa: E402
from .demo_reports import DemoReports  # noqa: E402
from . import currency, decide, sector  # noqa: E402
from .letters import name_for  # noqa: E402
from .naming import name_in  # noqa: E402
from .origins import MONEY, PERCENT, in_plan, origins, vat_open  # noqa: E402
from .review import for_screen, owner_view  # noqa: E402
from .talk import (NAMES, Talk, _plain_words, _sentence, _short, _show, about_chat, about_vat, again, more_than_number, names_vat_number, no_number,  # noqa: E402
                   not_registered, propose_not_registered, split_own)
from .try_plan import read_amount, try_order  # noqa: E402

_VAT_NUMBER = re.compile(r"(?<!\d)\d{15}(?!\d)")
_LIST = re.compile(r"\d{1,2}(?:(?: ?, ?| (?:and|&|و) ?)\d{1,2}){2,}")  # "1,2 and 3"
log = logging.getLogger("studio.apphost")
DEFAULT_PORT = 8766
APP_ORIGIN = "http://localhost:3000"
TENANT, SUBJECT, OWNER = "tnt_demo_synthetic", "usr_demo_owner", "owner"
TEMPLATE = P.REPO / "services/discovery/templates/trading-distribution/blueprint.template.json"
LABELS = json.loads((Path(__file__).parent / "apphost_labels.json").read_text(encoding="utf-8"))
MIN_TOKEN = 24
VAT_CONFLICT = "vat_number given but vat_registered is false"  # instantiate.check_answers


class SessionExpired(Exception):
    """The owner's session outlived its refresh (12 hours idle, 7 days in all): only a restart and a new enrolment help."""


class NamePort:
    """Stands in for the extraction model: it only finds the company name (`naming`) and splits "English / Arabic", in either order.
    Every other value is left to the deterministic parser. Synthetic demo only."""

    def extract(self, request: dict):
        text = request.get("untrusted_text", "")
        if request.get("question", {}).get("id") != "q_company_name" or sector.greeting(text) or plain_yes_no(text) is not None:
            return None
        if (name := name_in(text)) is None:
            return None
        parts = [x.strip() for x in name.split("/", 1)]
        given = {"en": parts[0], "ar": parts[-1]}
        return {"values": {"name_en": name_for(given, "en"), "name_ar": name_for(given, "ar")}, "confidence": 1.0}


class DiscoveryRuntime:
    """One interview per (tenant, user), held in memory. Only the owner role may run it."""

    model_id = "demo-deterministic"  # no model is called; the audit event requires a trace
    prompt_version = "none"
    reports_approvals = True
    labels = LABELS

    def __init__(self, identity=None, ai=None):
        self.interviewer = Interviewer(load_catalog(), NamePort())
        self.lists = Talk(self.interviewer, ai)  # what waits for the owner's yes, with an AI or without
        self.talk = self.lists if ai else None  # None: one question at a time
        if ai:
            self.model_id, self.prompt_version = ai.model_id, ai.prompt_version
        self._sessions: dict = {}  # (tenant, subject) -> (Session, thread_id)
        self._lock = threading.Lock()
        self._replying = threading.Lock()  # a second message waits until the first reply is checked: a refused one hides its question
        # One decision or look at one at a time: the sealed log's read, check and commit must not interleave (threaded server). Always taken
        # before `_lock`, never inside it. A decision looks at the log again on its own way, so the same thread may take it twice.
        self._deciding_lock = threading.RLock()
        self.identity = identity  # DemoIdentity; None (or not enrolled) keeps the review read-only
        self._worlds: dict = {}  # (draft content digest, the kind of business is known) -> Approvals
        self._vat_asked: dict = {}  # interview session id -> the question asked last to settle a VAT conflict
        self._offered: set = set()  # interview session ids whose latest reply says that we took a Yes, and how to take it back
        self.requests = sector.Requests()  # the parts that the plans of this host do not cover
        self._stamps: dict = {}  # interview session id -> the draft's creation time, fixed once (one version per answers)

    def run(self, ctx):
        mid = f"m-{uuid.uuid4().hex}"
        with self._replying:
            parts = self._checked(ctx, mid)
        yield {"type": "TEXT_MESSAGE_START", "messageId": mid, "role": "assistant"}
        yield from parts
        yield {"type": "TEXT_MESSAGE_END", "messageId": mid}

    def _checked(self, ctx, mid: str) -> list:
        """The reply as events that the stream lets through."""
        key = (ctx.principal.tenant_id, ctx.principal.subject)
        with self._lock:
            before = copy.deepcopy(self._sessions.get(key, (None, None))[0])
        try:
            text, own = split_own("\n\n".join(self._turn(ctx)))
        except (AuthFailure, InputRejected):
            raise
        except Exception as exc:  # a fault of ours: the owner gets a sentence, and the interview is as it was before this message
            log.error("chat turn failed: %s", type(exc).__name__, exc_info=exc)  # online only its kind and place are written
            with self._lock:
                self._sessions[key] = (before or self.interviewer.start(uuid.uuid4().hex, "ar" if ctx.locale == "ar" else "en"), None)
            return self._not_shown(key, mid, ctx.locale)
        # The list repeats the owner's sentence for each fact, so it can be longer than one event may be: cut between words.
        parts = [{"type": "TEXT_MESSAGE_CONTENT", "messageId": mid, "delta": m[0],
                  "own": [(a - m.start(), b - m.start()) for a, b in own if a < m.end() and b > m.start()]}
                 for m in re.finditer(rf"(?s).{{1,{MAX_FIELD_CHARS - 1}}}(?:\s|\Z)", text)]
        if any(sanitize(x) is None for x in parts):  # the stream would drop it, and the owner would see nothing
            log.warning("chat reply refused by the stream's check: a fixed sentence goes out")
            return self._not_shown(key, mid, ctx.locale)
        return parts

    def _not_shown(self, key: tuple, mid: str, locale: str) -> list:
        """The sentence in place of a reply that the owner does not get. A yes counts only for what was seen: no list and no amount waits for one any more."""
        with self._lock:
            session = self._sessions[key][0]
            session.offers.clear()
            if self.lists.open(session):
                self.lists._settle(session, False)
            # its question was not seen either: the next message is not an answer, and gets the question again
            self._sessions[key] = (session, None)
        return [{"type": "TEXT_MESSAGE_CONTENT", "messageId": mid, "delta": LABELS["ar" if locale == "ar" else "en"]["not_shown"], "own": []}]

    def _turn(self, ctx) -> list:
        """One owner message in, the paragraphs of the reply out."""
        p = ctx.principal
        if OWNER not in p.role_ids:
            raise AuthFailure(403)
        lang = "ar" if ctx.locale == "ar" else "en"
        words = self.labels[lang]
        text = without_personal(ctx.user_text)  # nothing after this line reads an Emirates ID, and nothing keeps one
        personal = text != ctx.user_text
        beside_id = personal and (more_than_number(text) or not (YES | NO).isdisjoint(_plain_words(text).split()))  # it is not read
        with self._lock:
            key = (p.tenant_id, p.subject)
            session, thread = self._sessions.get(key, (None, None))
            parts, new, opens = [], session is None, thread != ctx.thread_id
            if new:
                session = self.interviewer.start(uuid.uuid4().hex, lang)
            for q in self.interviewer.catalog.questions:
                if q.required:  # nothing can be built without it: it is asked until it is answered
                    session.retries.pop(q.id, None)
            if unclear_number(text) or long_number(text):  # it is never guessed, so its question comes back until it is answered
                session.retries.pop(session.current, None)
            took, business = self._took_registered(session), sector.confirmed(session)
            without_vat = self._yes_without_vat(session)
            asked, unread, offered, beside, chat = session.current, False, session.id in self._offered, False, False
            self._offered.discard(session.id)
            vat, waiting = session.answers.get("q_vat_registered", {}).get("status"), bool(self.lists.open(session))
            amounts, waiting = not waiting and bool(session.offers), waiting or bool(session.offers)  # `amounts`: the question about one is on the screen
            listed, had = VAT_NUMBER in self.lists.open(session), self.lists.listed(session)
            answers = {q: dict(a) for q, a in session.answers.items()}
            fresh = self.talk and not session.answers and not session.offers  # a question about an amount is shown before it is answered
            parts += [words["number_personal"]] if personal else []
            # The first message of a chat that goes on answers no question. The first one of all is read, unless it is only a greeting:
            # by the AI, or else as the company's name. What is found in it waits for a yes.
            if opens and (personal or sector.greeting(text) or not (fresh or new)):
                self.lists.pass_over(session, text if beside_id or not personal else "")
                parts += [words["rest_unread"]] if beside_id and not sector.greeting(text) else []
                parts.append(words["tell" if fresh else "resume"])
                if fresh:
                    self._sessions[key] = (session, ctx.thread_id)
                    return parts
            elif personal:  # what is left answers nothing: "12," is left of "12,784, 1990, ...", which may be an amount
                self.interviewer.begin_turn(session)
                if beside_id:
                    self.lists.pass_over(session, text)
                    parts.append(words[again(self.interviewer.catalog.get(asked)) if asked and not waiting else "rest_unread"])
            elif opens and not self.talk:
                if _short(text):
                    self.lists.by_code(session, text, words)
                parts += [] if self.lists.open(session) else [words["resume"]]
            elif amounts and (told := self.lists.on_offer(session, text, words)) is not None:
                parts += told
            elif waiting and not self.talk:  # a yes, a no and the amount of a limit are read; anything else shows the list again
                parts += self.lists.on_list_by_code(session, text, words) + (self._number_form(session, None, text, words, by_code=False) if amounts else [])
            # "Not registered": No to the VAT question at that question, at the one for the VAT number (with an AI, `Talk` reads it
            # there) and as the reply to our offer to take back the Yes that a VAT number stands for. Beside a Yes, confirmed or
            # taken, it waits for the owner's yes at any other question. At the one for the commercial registration it is about that one.
            elif asked != "q_cr_number" and not_registered(text) and (offered or not waiting and (
                    asked == "q_vat_registered" or took or (not self.talk if asked == "q_vat_number" else vat == "confirmed"))):
                self.interviewer.begin_turn(session)
                propose_not_registered(self.interviewer, session, text)
                if session.answers["q_vat_registered"]["status"] == "proposed" and (offered or asked in ("q_vat_registered", "q_vat_number")):
                    self.interviewer.confirm(session, "q_vat_registered")  # nothing was confirmed before
                self.interviewer.advance(session)
                if "q_vat_registered" not in self.lists.open(session):
                    parts.append(words["vat_no"])
            elif not waiting and self._means_number(session, asked, text) and not (beside := self._says_more(text)):
                parts += self._about_number(session, asked, text, words, lang)
            elif not waiting and (own := sector.own_words(self.interviewer, session, text, words)) is not None:
                parts += own
            elif not self.talk and asked and no_number(self.interviewer.catalog.get(asked), text):
                parts += self.lists.without_number(session, self.interviewer.catalog.get(asked), text, words)
            elif not self.talk and asked in REGISTRATION and any(map(str.isdigit, text)):
                parts += self._numbers(session, text, words, lang)
            elif self.talk:
                parts += self.talk.reply(session, text, words, lang)
                parts += self._number_form(session, asked, text, words, by_code=self.talk.unheard and not waiting)
                unread = self.talk.unheard and not self.talk.open(session) and not session.offers
                if opens and parts == [words["nothing"]]:  # nothing about the business in it: the same as a greeting
                    self._sessions[key] = (session, ctx.thread_id)
                    return [words["tell"]]
                if opens and parts == [words["needed"]]:  # the first question is not on the screen yet
                    parts = [words["how_it_goes"]]
                if parts == [words["nothing"]] and asked and not waiting and about_chat(text):
                    parts, chat = [words["how_it_goes"]], True  # below the question it says how to go on without an answer
            elif not waiting and asked and (told := self.lists.limit_by_code(session, self.interviewer.catalog.get(asked), text, words)) is not None:
                parts += told + (self._number_form(session, asked, text, words, by_code=True) if told else [])
            else:
                unread = asked is None or asked not in self.interviewer.answer(session, text).accepted
                if unread and asked and session.current == asked:
                    parts += [words[again(self.interviewer.catalog.get(asked))], *self._number_form(session, asked, text, words, by_code=True)]
            if unread and vat and asked not in REGISTRATION and self._has_vat(session) and about_vat(text):
                q, a = self.interviewer.catalog.get("q_vat_registered"), session.answers["q_vat_registered"]
                if vat == "confirmed" and a["values"]["vat_registered"]:  # only the owner's yes to a change replaces it
                    parts.append(words["kept"].format(question=q.text[lang], value=_show(q, a["values"], lang)))
                else:  # nothing read these words: the question they are about comes back
                    self.interviewer.ask_again(session, q.id)
                    self.interviewer.advance(session)
            if beside and asked:  # the rest was read; the number that it names is asked for as well
                self.interviewer.ask_again(session, VAT_NUMBER)
                self.interviewer.advance(session)
            parts = self._number_checked(session, listed, parts, words, lang)
            if vat in ("confirmed", "default") and "q_vat_registered" not in session.answers:
                parts.append(words["vat_again"])
            if self._took_registered(session) and not took:
                parts.append(words["vat_assumed"].format(reply=words["unregistered_reply"]))
                self._offered.add(session.id)
            if self._yes_without_vat(session) and not without_vat:
                parts.append(words["no_vat"])
            parts += self._other_currency(session, words)
            if sector.confirmed(session) not in (None, business) and (line := sector.fit(session, words)):
                parts.append(line)
            self._sessions[key] = (session, ctx.thread_id)
            session.language = lang  # the screen language decides, not the language of one answer
            prompt = self.interviewer.prompt(session)
            shown = self.lists.summary(session, lang, words, had)
            if shown:  # nothing else is asked until the owner has checked these
                return parts + self.lists.later(session, words) + shown + ([] if self.talk or self.lists.doubted(session) else [words["say_no"]])
            parts += self.lists.as_before(session, text, answers, words, lang) if not session.offers else []
            if session.offers:
                return parts + [self.lists.ask_limit(session, words, lang)]
            if prompt is None:
                blueprint, refused, error, held = self._build(session)
                if refused:  # ask that question again rather than promise a draft that cannot be built
                    if VAT_CONFLICT in error:
                        self._vat_asked[session.id] = refused
                    session.answers.pop(refused, None)
                    session.retries.pop(refused, None)
                    session.current, session.state = refused, "asking"
                    prompt = self.interviewer.prompt(session)
                    parts.append(words["refused_vat" if VAT_CONFLICT in error else "refused"])
                    if refused == "q_company_name" and "longer than" in error:
                        parts.append(words["refused_name_length"].format(max=MAX_NAME))
                else:
                    parts.append(words["done" if blueprint else "incomplete"])
                    questions = [" ".join([self.interviewer.catalog.get(q).text[lang], self._held_why(session, blueprint, q, words, lang)]).strip()
                                 for q in held if q != sector.SECTOR]  # `sector.fit` said it
                    if questions:
                        parts.append("\n".join([words["held"], *(f"- {q}" for q in questions)]))
                    if blueprint and vat_open(session, blueprint):
                        parts.append(words["vat_open" if vat_applies(blueprint["company"]["country"]) else "no_vat"])
                    if blueprint and self._without_vat_number(session):
                        off = blueprint["compliance"]["eInvoicing"]["mode"] == "none"
                        parts.append(words["number_missing_einvoicing" if off else "number_missing"])
                    noted = self.talk.noted(session) if self.talk else []
                    if noted:
                        parts.append("\n".join([words["noted"], *(f"- {x}" for x in noted)]))
            if prompt is not None:
                finish = self.talk and self.talk.can_finish(session)  # the rest may be skipped, so it is not counted
                needed = prompt.qid == VAT_NUMBER and self.interviewer.number_needed(session)
                parts.append(prompt.text if finish else words["question"].format(number=prompt.index, total=prompt.total, text=prompt.text))
                if prompt.options:
                    parts.append(self._options(prompt, words))
                if needed:
                    parts.append(words["number_why"].format(reply=words["no_number_reply"]))
                elif chat and prompt.qid in REGISTRATION:
                    parts.append(words["number_go_on"].format(reply=words["no_number_reply"]))
                elif chat and not self.interviewer.catalog.get(prompt.qid).required:
                    parts.append(words["unknown_go_on"])
                if finish and not (needed and self._only_open(session, VAT_NUMBER)):
                    parts.append(words["usual_offer"].format(reply=words["usual_reply"]))
        return parts

    @staticmethod
    def _options(prompt, words: dict) -> str:
        return words["options"].format(options=" · ".join(label for _, label in prompt.options))

    def _without_vat_number(self, session) -> bool:
        """The company is registered for VAT, as the owner told us, and we have no VAT number of it."""
        return self.interviewer.registered(session) and self._has_vat(session) and VAT_NUMBER not in session.answers

    def _number_checked(self, session, listed: bool, parts: list, words: dict, lang: str) -> list:
        """`parts` with what became of a VAT number given before the country: one that does not fit it is not called saved, and one that waits for
        the country is still to be checked. `listed`: the number was in the list that this message answers."""
        iv, saved = self.interviewer, words["saved"]
        if session.misfit == "new":
            session.misfit = "told"
            country = iv.country(session)
            line = words["number_misfit"].format(country=_show(iv.catalog.get("q_country"), {"country": country}, lang),
                                                 digits=instantiate_module().number_digits("vat_number", country))
            parts = [words["saved_rest"] if x == saved and listed else x for x in parts]
            return [*parts, " ".join([line, *([words["number_ask_again"]] if iv.number_again(session) else [])])]
        if listed and iv.country(session) is None and session.answers.get(VAT_NUMBER, {}).get("status") == "confirmed":
            return [words["saved_number_later"] if x == saved else x for x in parts]
        return parts

    def _only_open(self, session, qid: str) -> bool:
        """No other question is still to be asked."""
        iv = self.interviewer
        return all(q.id == qid or q.id in session.answers or session.retries.get(q.id, 0) > iv.max_retries for q in iv.catalog.questions)

    def _means_number(self, session, asked, text: str) -> bool:
        """The owner comes back to a VAT number that is missing, at any other question or once the plan is made. Then our last line asks for
        it, so a number on its own is it too, unless it can be the commercial registration that is missing as well."""
        if asked in REGISTRATION or not self._without_vat_number(session):
            return False
        alone = number_alone(text) if asked is None else ""
        if alone and "q_cr_number" not in session.answers and not unfit_number(self.interviewer.catalog.get("q_cr_number"), text, self.interviewer.country(session)):
            return False
        return bool(alone) or names_vat_number(text) or named_number(text, VAT_NUMBER) or bool(vat_number_in(text, True)[0] or _VAT_NUMBER.search(_plain_words(text)))

    def _says_more(self, text: str) -> bool:
        """The message names the number, gives none and says something else too: it is read like any other message."""
        return self.talk is not None and not any(map(str.isdigit, text)) and more_than_number(text)

    def _about_number(self, session, asked, text: str, words: dict, lang: str) -> list:
        """While the interview runs, the question is on the screen again. A plan that is made stays as it is, with its approval and its practice
        company, until the owner says yes to the number itself: words about it hear what is missing (`number_missing`)."""
        if asked:
            self.interviewer.ask_again(session, VAT_NUMBER)
        session.current, session.state = VAT_NUMBER, "asking"  # so that a number in the message is read as its answer
        parts = self._numbers(session, text, words, lang) if any(map(str.isdigit, text)) else []
        if not asked:
            self.interviewer.advance(session)  # the plan is finished again, unless a number waits for a yes
        return parts

    def _numbers(self, session, text: str, words: dict, lang: str) -> list:
        """Reads the number that answers the question for a registration number, with an AI or without."""
        parts = self.lists.reply(session, text, words, lang)
        if not self.talk:  # code reads the number here too; there is no AI to be down, and `_turn` says how to say no
            parts = [x for x in parts if x != words["say_no"] and (x != words["ai_down"] or more_than_number(text))]
        return parts

    def _number_form(self, session, asked, text: str, words: dict, by_code: bool) -> list:
        """How to write a number that was not read: one that is too long to keep, one that can be read in two ways, or (`by_code`) the
        only one in the answer to a number question. Nothing for a name or a registration number, and for a list ("1,2 and 3")."""
        q, copy, unclear = self.interviewer.catalog.get(asked) if asked else None, number_copy(text), unclear_number(text)
        amount = q is not None and q.type in ("integer", "number")
        unread = amount and asked == session.current and asked not in session.answers and not asks(text) and not self.lists.open(session) and not session.offers
        if unread and long_number(text):
            return [words["number_long"].format(digits=MAX_DIGITS)]
        amount = amount and by_code
        if not unclear:
            return [words["number_alone"]] if unread and by_code and len(number_spans(text)) == 1 else []
        lists = [[int(n) for n in re.findall(r"\d+", m[0])] for m in _LIST.finditer(copy) if unclear in m[0]]
        code = (asked in REGISTRATION or sum(map(str.isdigit, unclear)) > 9
                or not amount and unclear not in number_copy(hide_registration(text, asked)))
        named = any(isinstance(v, str) and unclear in number_copy(v) for a in session.answers.values() for v in a["values"].values())
        listed = any(items == list(range(items[0], items[0] + len(items))) for items in lists)
        return [] if code or named or listed else [words["number_form"].format(number=unclear)]

    def _other_currency(self, session, words: dict) -> list:
        """An amount the owner named in another currency is never taken as the company's: its question comes back."""
        own = currency.of_company(session.answers)
        changed = [q for q in MONEY if q in session.pending and currency.another(session.said.get(q, {}), own, session.pending[q][q])]
        for qid in changed:
            self.interviewer.resolve_contradiction(session, qid, False)
        given = [q for q in MONEY if q in session.answers and currency.another(session.answers[q], own, session.answers[q]["values"][q])]
        self.interviewer.ask_again(session, *given)
        self.interviewer.amount_typed(session, *given)
        if given:
            self.interviewer.advance(session)
        offered = [q for q in MONEY if q in session.offers and any(currency.another(session.offers[q], own, p.value, offered=True) for p in read(session.offers[q].get("quote", ""))[1])]
        for qid in offered:
            del session.offers[qid]
        return [words["other_currency"].format(currency=own)] if changed or given or offered else []

    def _held_why(self, session, blueprint: dict, qid: str, words: dict, lang: str) -> str:
        """Why an answer waits for a person. For a limit: the owner's words, and the stricter one the plan uses until then."""
        if qid in (*MONEY, *PERCENT):
            return words["held_limit"].format(said=_sentence(session.answers[qid]), plan=in_plan(self.interviewer.catalog.get(qid), blueprint)[lang])
        return words.get(f"held_why_{qid}", "")

    @staticmethod
    def _has_vat(session) -> bool:
        """The owner's country has VAT, or is not known yet."""
        a = session.answers.get("q_country")
        return not a or a["status"] != "confirmed" or vat_applies(a["values"]["country"])

    def _took_registered(self, session) -> bool:
        """Yes stands for VAT registration only because the owner gave a VAT number (`Interviewer._use_default`)."""
        a = session.answers.get("q_vat_registered")
        return bool(a) and a["status"] == "default" and a["values"]["vat_registered"] is True and self._has_vat(session)

    def _yes_without_vat(self, session) -> bool:
        """The owner said Yes to VAT registration in a country without VAT: the plan does not follow, and the chat says why."""
        a = session.answers.get("q_vat_registered")
        return bool(a) and a["status"] == "confirmed" and a["values"]["vat_registered"] is True and not self._has_vat(session)

    def _build(self, session) -> tuple:
        """(blueprint, question, error, held): (draft, None, "", questions whose answer still needs a person) when it
        builds; (None, question to ask again, the refusal text, ()) when an answer is refused; (None, None, "", ())
        when it cannot be built and no question is named."""
        data = self.interviewer.draft_input(session)
        if not data["ready"]:  # an answer the interview took but the instantiator refuses (e.g. a 150-character name)
            named = [(q, e) for e in data["validation_errors"] if (q := self._question_for(e, session))]
            return (None, *named[0], ()) if named else (None, None, "", ())
        try:
            stamp = self._stamps.setdefault(session.id, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            blueprint = instantiate(TEMPLATE, data["answers"], now=stamp)
        except InstantiationError as exc:
            question = self._question_for(str(exc), session)
            return None, question, str(exc) if question else "", ()
        said = {q: v for q, v in data["interview"].items() if q not in data["defaults_used"]}
        vat = session.answers.get("q_vat_registered")
        if not vat_applies(data["answers"]["country"]):  # an invoice and no VAT report, whatever was answered
            said["q_vat_registered"] = False
        elif vat and vat["status"] == "confirmed":  # its No also names the invoice; a usual setting does not
            said["q_vat_registered"] = vat["values"]["vat_registered"]
        result = apply_answers(blueprint, {**usual_settings(self.interviewer.catalog), **said})
        blueprint, held = result.blueprint, tuple(q for q in result.held if q in said)  # a person sees only what was said
        company = blueprint["company"]
        if not company["locale"].get("currency") and company["country"] in MARKET_CURRENCY:  # the owner named none: the country's own
            company["locale"]["currency"] = MARKET_CURRENCY[company["country"]]
        if said.get(sector.SECTOR) == sector.OTHER:  # in the plan, but only a person can say what such a business needs
            held = (sector.SECTOR, *held)
        text = json.dumps(blueprint, ensure_ascii=False)
        # The company name is the only free text in the draft: no engine name (ADR-0016), and it must encode (no lone
        # surrogate), or the draft could never be sent.
        if ENGINE_NAME.search(text) or any("\ud800" <= ch <= "\udfff" for ch in text):
            return None, "q_company_name", "", ()
        return blueprint, None, "", held

    def _question_for(self, error: str, session):
        """The question to ask again for an instantiator error, or None. A VAT number without VAT registration: the
        number when the owner said no to the registration, else the registration, whose "no" was only the usual one. An
        owner who then gives the number again is asked about the registration, so that "no" can change too."""
        if VAT_CONFLICT in error:
            said_no = session.answers.get("q_vat_registered", {}).get("status") == "confirmed"
            return "q_vat_number" if said_no and self._vat_asked.get(session.id) != "q_vat_number" else "q_vat_registered"
        named = re.search(r"answer '(\w+)'", error)
        return next((q.id for q in self.interviewer.catalog.questions if named and named.group(1) in q.keys), None)

    def _not_covered(self, blueprint: dict, session, p: Principal):
        return sector.not_covered(blueprint, session, self.requests, p)

    def draft(self, p: Principal) -> dict:
        with self._lock:
            session, _ = self._sessions.get((p.tenant_id, p.subject), (None, None))
            if session is None or session.state != "complete":
                return {"status": "incomplete"}
            blueprint, _refused, _error, held = self._build(session)
            if not blueprint:
                return {"status": "incomplete"}
            sent = {"status": "draft", "blueprint": blueprint, "canCorrect": self.talk is not None,
                    "notCovered": self._not_covered(blueprint, session, p),
                    "origins": origins(self.interviewer.catalog, session, blueprint, held)}
        if self._approved(sent):  # outside the lock, see `_deciding_lock`. Beside the plan, never inside it:
            sent["buildState"] = "owner_approved"  # the approval is bound to the plan's digest
        return sent

    def _deciding(self) -> bool:
        return self.identity is not None and self.identity.ready is True

    def _session(self):
        try:
            return self.identity.session()
        except IdentityError:
            raise SessionExpired() from None

    @staticmethod
    def _read(draft: dict) -> tuple:
        """What a decision is about: the plan, and whether the kind of business is known. That changes the gaps, also where the plan stays the same."""
        return content_digest(draft["blueprint"]), sector.told(draft["notCovered"])

    def _world(self, draft: dict) -> Approvals:
        key = self._read(draft)
        with self._lock:
            if key not in self._worlds:
                self._worlds[key] = Approvals(draft["blueprint"], self.identity, known=key[1])
            return self._worlds[key]

    def _approved(self, draft: dict) -> bool:
        with self._deciding_lock:
            with self._lock:
                world = self._worlds.get(self._read(draft))
            return world is not None and world.approved()

    def try_plan(self, p: Principal, body: dict) -> tuple:
        """(status, payload). Who must approve an order or a discount, only on the plan the owner approved: a
        changed answer makes another plan, which has to be approved first. The sources of the plan's lines come from the same
        plan as the answer. Nothing is stored or built."""
        draft = self.draft(p)
        with self._deciding_lock:
            if draft["status"] != "draft" or not self._approved(draft):
                return 409, {"error": {"code": "not_approved"}}
        asked = read_amount(body)
        if asked.refused:
            return 400, {"error": {"code": asked.refused}}
        return 200, {"ok": True, **try_order(draft["blueprint"], asked), **{k: draft[k] for k in ("origins", "canCorrect")}}

    def review(self, p: Principal) -> dict:
        return self._review_of(self.draft(p), p)

    def _review_of(self, draft: dict, p: Principal) -> dict:
        if draft["status"] != "draft":
            return draft
        beside = {"status": "review", **{k: draft[k] for k in ("origins", "canCorrect", "notCovered")}}
        if not self._deciding():
            return {**beside, "view": for_screen(owner_view(draft["blueprint"], p, sector.told(draft["notCovered"])), draft["blueprint"])}
        with self._deciding_lock:
            return {**beside, "view": for_screen(self._world(draft).review(StepUp(self._session())), draft["blueprint"])}

    def decision(self, p: Principal, body: dict) -> tuple:
        """(status, payload). One fresh TOTP step-up per decision: the ticket is minted for exactly this request, checked
        without spending before anything is sealed, spent once by the flow or the machine's gate, and burnt if unused.
        A request the flow would refuse on its face is refused before the code is used, so the owner can correct it.
        Decisions are serialised, so two sent at once are read, checked and sealed one after the other. The plan, its digest and
        the approval record are read and worked out here, never taken from an earlier page."""
        with self._deciding_lock, worked_out_anew():
            return self._decision(p, body)

    def _decision(self, p: Principal, body: dict) -> tuple:
        if not self._deciding():
            return 403, {"error": {"code": "permission_denied"}}
        draft = self.draft(p)
        if draft["status"] != "draft":
            return 409, {"error": {"code": "incomplete"}}
        world = self._world(draft)
        session = self._session()
        refused = precheck(body, world.review(StepUp(session)))
        if refused:
            return 409, {"error": {"code": refused}}
        if body["decision"] == "approve" and (broken := decide.plan_errors(draft["blueprint"])):
            return 409, {"error": self._not_ready(broken)}  # the gate would refuse it after the decision is written
        claims = StepUp(session, target=world.blueprint_id, digest=request_digest(world.blueprint_id, body))
        code = body.get("code")
        try:
            ticket = self.identity.grant(claims.access, code if type(code) is str else "", claims.target, claims.digest)
        except IdentityError as exc:  # the real service's answers: IDN-061 is its attempt lock, anything else a refusal
            return (429, {"error": {"code": "step_up_locked"}}) if exc.code == "IDN-061" else \
                (403, {"error": {"code": "step_up_failed"}})
        try:
            state = world.decide(with_ticket(claims, ticket), body)
        except OwnerApprovalError as exc:
            if exc.code == "OA-015":  # the gate refused it, or nobody can say whether it counted
                return 409, {"error": {"code": "no_effect", "message": self._both("decision_no_effect")}}
            return 409, {"error": {"code": exc.code}}
        finally:
            self.identity.discard(ticket)
        return 200, {"ok": True, "state": state}

    def _both(self, key: str, **values) -> dict:
        return {lang: self.labels[lang][key].format(**{k: v[lang] for k, v in values.items()}) for lang in ("en", "ar")}

    def _not_ready(self, broken: list) -> dict:
        """What the owner reads when the check of the plan refuses it: the answer that is missing and how to give it. `question` is
        its id, for the page that leads there."""
        log.warning("the plan was refused by its check: %s", ", ".join(broken))
        if broken != ["BP-EINV-002"]:
            return {"code": "plan_not_ready", "message": self._both("plan_refused")}
        return {"code": "plan_not_ready", "question": VAT_NUMBER,
                "message": self._both("plan_missing", answer={lang: NAMES[lang][VAT_NUMBER] for lang in ("en", "ar")})}


class _Verifier:
    def __init__(self, token: str):
        self._token = token

    def verify(self, token: str, tenant_id: str) -> Principal:
        if tenant_id != TENANT or not hmac.compare_digest(token.encode(), self._token.encode()):
            raise PermissionError("invalid token")
        return Principal(tenant_id=TENANT, subject=SUBJECT, role_ids=(OWNER,))


class _Approvals:
    def pending(self, principal):
        return ()

    def get(self, principal, approval_id):
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "apphost"
    sys_version = ""
    timeout = 15

    def log_message(self, fmt, *args):  # no bodies, no headers
        pass

    def version_string(self):
        return "apphost"

    def _head(self, status: int, headers) -> None:
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        if self.headers.get("Origin") == self.server.origin:
            self.send_header("Access-Control-Allow-Origin", self.server.origin)
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def _json(self, status: int, payload: dict, retry_after: str = None) -> None:
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        if ENGINE_NAME.search(text):  # fail closed: the engine is invisible
            status, text = 500, '{"error": {"code": "internal_error"}}'
        try:  # before the status line: a lone surrogate from a JSON answer cannot be sent
            data = text.encode("utf-8")
        except UnicodeEncodeError:
            status, data = 500, b'{"error": {"code": "internal_error"}}'
        headers = (("Content-Type", "application/json; charset=utf-8"),)
        if retry_after:  # the app is another origin: name the header so it can read the wait
            headers += (("Retry-After", retry_after), ("Access-Control-Expose-Headers", "Retry-After"))
        self._head(status, headers)
        self.wfile.write(data)

    def _host(self):
        """The synthetic tenant for a loopback Host from the app's own origin; otherwise the request is answered."""
        raw = (self.headers.get("Host") or "").strip()
        name = raw[1:raw.index("]")] if raw.startswith("[") and "]" in raw else raw.rsplit(":", 1)[0]
        if name not in LOOPBACK:
            self._json(421, {"error": {"code": "invalid_request"}})
            return None
        if self.headers.get("Origin") not in (None, self.server.origin):
            self._json(403, {"error": {"code": "forbidden"}})
            return None
        return name

    def do_OPTIONS(self):
        if self._host() is None:
            return
        self._head(204, (("Access-Control-Allow-Methods", "GET, POST"),
                         ("Access-Control-Allow-Headers", "authorization, content-type, accept, accept-language")))

    def _reports(self, host, method: str, body: bytes):
        """The report routes (WEB-006): this host's token and owner checks, then the real service's answer."""
        url = urlsplit(self.path)

        def call(_principal):
            res = self.server.reports.handle(method, url.path, url.query, self.headers.get("Content-Type") or "", body)
            return res.status, json.loads(res.body) if res.body else {}, dict(res.headers).get("retry-after")
        self._owner_call(host, call)

    def do_GET(self):
        host = self._host()
        if host is None:
            return
        if urlsplit(self.path).path == "/v1/reports":
            return self._reports(host, "GET", b"")
        route = {"/v1/discovery/draft": "draft", "/v1/discovery/review": "review"}.get(urlsplit(self.path).path)
        if route is None:
            return self._json(404, {"error": {"code": "not_found"}})
        self._owner_call(host, lambda p: (200, getattr(self.server.deps.runtime, route)(p)))

    def _owner_call(self, host, fn):
        try:
            headers = {k.lower(): v for k, v in self.headers.items()}
            principal = authenticate(self.server.deps, headers, host)
            if OWNER not in principal.role_ids:
                raise AuthFailure(403)
            status, payload, *retry = fn(principal)
        except AuthFailure as exc:  # same code as the stream route (agui.errors.to_error): 401 and 403 alike, no detail
            return self._json(exc.status, {"error": {"code": "permission_denied"}})
        except SessionExpired:  # the screen tells the owner to restart the host
            return self._json(401, {"error": {"code": "session_expired"}})
        except Exception:  # fail closed, no detail on the wire
            return self._json(500, {"error": {"code": "internal_error"}})
        self._json(status, payload, *retry)

    def _body(self):
        """The request body, or None after answering 413."""
        length = (self.headers.get("Content-Length") or "").strip()
        # ASCII digits only and a bounded length: isdigit() alone accepts a superscript two, which int() rejects.
        known = length.isascii() and length.isdigit() and len(length) <= 8
        if not known or int(length) > MAX_BODY_BYTES:
            self.close_connection = True
            left = min(int(length), 4 * MAX_BODY_BYTES) if known else 0  # a bounded amount, as in `server.py`
            while left > 0 and (chunk := self.rfile.read(min(65536, left))):
                left -= len(chunk)
            self._json(413, {"error": {"code": "invalid_request"}})
            return None
        return self.rfile.read(int(length))

    def _write(self, host, raw: bytes, call):
        # a decision, or an order tried, only from the app's own origin (a missing Origin is refused too) on a loopback socket
        if self.headers.get("Origin") != self.server.origin or self.server.server_address[0] not in ("127.0.0.1",):
            return self._json(403, {"error": {"code": "forbidden"}})
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeDecodeError, RecursionError):
            body = None
        if type(body) is not dict:
            return self._json(400, {"error": {"code": "invalid_request"}})
        self._owner_call(host, lambda p: call(p, body))

    def do_POST(self):
        # The body is read before anything is refused: closing on an unread body resets the connection, and the client can
        # lose the answer. Nothing looks into it before the checks.
        raw = self._body()
        if raw is None:
            return
        host = self._host()
        if host is None:
            return
        path = urlsplit(self.path).path
        if path == "/v1/discovery/decision":
            return self._write(host, raw, self.server.deps.runtime.decision)
        if path == "/v1/discovery/try":
            return self._write(host, raw, self.server.deps.runtime.try_plan)
        if path == "/v1/reports/run":
            if self.headers.get("Origin") != self.server.origin:  # a missing Origin is refused too
                return self._json(403, {"error": {"code": "forbidden"}})
            return self._reports(host, "POST", raw)
        if path != "/v1/agent/stream":
            return self._json(404, {"error": {"code": "not_found"}})
        res = handle_request(self.server.deps, method="POST", headers=dict(self.headers.items()), host=host, body=raw)
        self._head(res.status, [(k.title(), v) for k, v in res.headers])
        for chunk in res.body:
            self.wfile.write(chunk)


def make_server(host: str = "127.0.0.1", port: int = DEFAULT_PORT, token: str = "", origin: str = APP_ORIGIN,
                identity=None, ai=None):
    if host not in ("127.0.0.1", "localhost"):
        raise StudioConfigError("refusing to bind beyond loopback")
    if len(token) < MIN_TOKEN:
        raise StudioConfigError("the demo token is too short")
    if urlsplit(origin).hostname not in LOOPBACK:
        raise StudioConfigError("the app origin must be a loopback address")
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads, srv.origin = True, origin
    if srv.server_address[0] != "127.0.0.1":  # what the socket really bound, not the name asked for
        srv.server_close()
        raise StudioConfigError("refusing to bind beyond loopback")
    runtime = DiscoveryRuntime(identity, ai)
    srv.reports = DemoReports(TENANT, SUBJECT, OWNER)
    srv.deps = Dependencies(verifier=_Verifier(token), runtime=runtime, approvals=_Approvals(),
                            auditor=Auditor([], runtime),
                            resolve_tenant=lambda h: TENANT if h in LOOPBACK else None)
    return srv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="services.studio.apphost", description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--origin", default=APP_ORIGIN, help="origin of the running web app")
    ap.add_argument("--ai", action="store_true", help="let an AI read free-form answers (made-up data only; it costs money)")
    ap.add_argument("--ai-cap-usd", type=float, default=2.0, help="most the AI may cost until this host stops, by our own estimate (default 2)")
    args = ap.parse_args(argv)
    ai = None
    if args.ai:
        from .demo_ai import MAX_CAP_USD, connect  # only here: the host runs without the AI library
        if not 0 < args.ai_cap_usd <= MAX_CAP_USD:
            ap.error(f"--ai-cap-usd must be above 0 and at most {MAX_CAP_USD:g}")
        ai = connect(TENANT, SUBJECT, args.ai_cap_usd)
    token = os.environ.get("DEMO_TOKEN") or secrets.token_urlsafe(32)
    identity = DemoIdentity(TENANT, SUBJECT)
    srv = make_server(port=args.port, token=token, origin=args.origin, identity=identity, ai=ai)
    if not enrol(identity):
        srv.server_close()
        print("Enrolment failed: the demo host stops. Start it again for a new secret.")
        return 1
    print(f"Demo host on http://127.0.0.1:{srv.server_address[1]} (synthetic data only).")
    if ai:
        print("The AI reads what you type in the chat, with most long numbers taken out. Type made-up details only. "
              f"It stops at about {ai.cap_usd:.2f} US dollars.")
    print(f"Start the app with:\n  NEXT_PUBLIC_SERVICES_URL=http://127.0.0.1:{srv.server_address[1]} "
          f"NEXT_PUBLIC_DEMO_TOKEN={token} pnpm dev")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        if ai:
            print("AI use: {} calls, about {:.3f} US dollars.".format(*ai.spent()))
    return 0


def interactive() -> bool:
    """Both ends are a terminal: piped, logged or driven output (tee, nohup, a preview server) never gets the secret."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def enrol(identity, read=getpass.getpass, show=print, tty=interactive) -> bool:
    """Terminal-only TOTP enrolment of the synthetic owner (ADR-0133): the secret is shown here once and never sent
    anywhere; the code typed back is not echoed. Up to the real service's attempt limit, then False. Without an
    interactive terminal no secret is made or shown."""
    if not tty():
        show("Enrolment needs an interactive terminal (no pipe, log or redirect). Run the demo host in a terminal.")
        return False
    def secret():
        start = identity.begin_enrolment()
        show("Add the demo owner to your authenticator app (synthetic account, this terminal only):")
        show(f"  secret: {start.secret}")
        show(f"  or this otpauth URI: {start.uri}")

    secret()
    for _ in range(5):
        try:
            identity.confirm_enrolment(read("Code from the app: ").strip())
            show("Enrolled. Approve, Ask for changes and Reject now ask for a fresh code from the app.")
            return True
        except IdentityError as exc:
            if exc.code == "IDN-060":
                show("That code did not match. Wait for the next code and try again.")
            elif exc.code == "IDN-061":
                show("Too many codes were tried. Start the demo host again later for a new secret.")
                return False
            elif exc.code == "IDN-062":  # the secret's pending window (10 minutes) ran out: the real service dropped it
                show("That secret expired before a code was confirmed. Here is a new one: replace the old demo account "
                     "in your authenticator app.")
                secret()
            else:
                show(f"Enrolment could not be confirmed ({exc.code}). Start the demo host again for a new secret.")
                return False
        except (EOFError, KeyboardInterrupt):
            return False
    return False


if __name__ == "__main__":
    sys.exit(main())
