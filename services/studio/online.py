"""The online copy of the interview demo for championship judges (WEB-062, ADR-0141). Made-up data only.

A WSGI app for one gunicorn process (README.md, "Online judge demo", has the command), because the
sealed decisions live in memory; the plans a judge approved, rejected or sent back are remembered by their digest. Judges share one passcode; each browser gets its own space with its own interview, approval,
test phone and AI limit. Nothing is looked up across spaces, and the page never holds a token.

Settings (environment): DEMO_ORIGIN, DEMO_PASSCODE, DEMO_SECRET (32 random characters or more, known to nobody),
DEMO_END_DAY (YYYY-MM-DD; from that day on, UTC, nobody signs in and the AI is not called), DEMO_DB, DEMO_STATIC, DEMO_IP_HEADER (the header in which the host's proxy puts the client address; required on a public
address), ANTHROPIC_API_KEY (without it the interview asks one question at a time) and DEMO_ALERT_URL (where one founder
hears that a limit is reached, see notify.py)."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import mimetypes
import os
import re
import secrets
import select
import socket
import sqlite3
import sys
import threading
import time
import traceback
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from . import _paths as P
from . import online_practice, pace, stand_in_ai
from .apphost import LABELS, OWNER, SUBJECT, VAT_NUMBER, DiscoveryRuntime, SessionExpired, _Approvals
from .decide import refused_on_face
from .demo_ai import RATE, DemoAI, answers_for_us, transport
from .demo_phone import TestPhone
from .notify import Notifier, webhook
from .digests import content_digest, deciding, worked_out_anew
from .online_answers import ASK_BYTES, Answers, Refused, accountant_rows, tool_rows
from .pace import Busy, Gone, Line, Pace, Turns
from .online_store import DAY, Limits, LimitReached, SourceLimitReached, SpendRefused, Store
from .review import PLANNED_DIGEST
from .server import ENGINE_NAME, StudioConfigError

from agui.audit import Auditor  # noqa: E402  (apphost put services/operate on the path)
from agui.core import Dependencies, handle_request  # noqa: E402
from agui.errors import InputRejected  # noqa: E402
from agui.ports import Principal  # noqa: E402
from agui.request import MAX_BODY_BYTES, parse_run_input  # noqa: E402
from privacy.mask import mask  # noqa: E402
from interview.catalog import MAX_TEXT, without_personal  # noqa: E402
from interview.free_text import hide_private  # noqa: E402
from interview.session import Session, SessionInvalid  # noqa: E402

from services.gateway.pricing import compute_call_cost  # noqa: E402
from services.gateway.router import ProviderNotReached, TransportFailure  # noqa: E402

COOKIE = "__Host-seshna-demo"
MIN_PASSCODE, MIN_SECRET, MAX_MESSAGE = 20, 32, 2000
ASSET_DIRS = ("_next", "icons", "fonts", "brand")
NOT_PAGES = (*ASSET_DIRS, "v1", "healthz")  # addresses that are something else; the page list must not name them
MAX_RUNTIMES = 200
MAX_WORLDS = 3  # sealed decisions of one space held in memory, one per plan; every decision also has its mark in the store
MAX_TURNS, MAX_TURNS_TEXT = 100, 40_000  # messages of one conversation that come back, and their characters in all
SPEAKERS = ("owner", "seshna")
SENT_BACK = ("rejected", "changes_requested")  # the flow's states that close a plan for good; the first one wins, as in the flow
TRIES, TRY_WINDOW = 10, 900  # wrong passcodes per address in 15 minutes; then only the right one is still taken
GUESSES = 100  # and after this many the right one is not either, so guesses are no longer answered
# Addresses inside a network: in the visitor's place they name the host's own proxy, the same one for everybody.
INNER = [ipaddress.ip_network(x) for x in ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
                                           "192.168.0.0/16", "::/127", "fc00::/7", "fe80::/10")]
NEXT = {"": ["plan", "approval"], "approved": ["practice", "try", "plan"]}  # the pages worth opening, by what was decided on the plan
# Requests that may wait seconds for the AI, so they have places of their own (pace.py), and how long their bodies may be.
WAIT_FOR_AI = {"/v1/agent/stream": MAX_BODY_BYTES, "/v1/demo/ask": ASK_BYTES}
# What each of them is for `Pace.one`, and the approvals, which wait for their turn.
LONG = {"/v1/agent/stream": "message", "/v1/demo/ask": "question", "/v1/discovery/decision": "approval", "/v1/demo/practice/release": "approval"}
# A practice company on its way: waited for when it is about this many seconds away, otherwise the page asks again after the time it hears, at
# most LATER: how long it takes is a guess, and it may be there sooner. A page gives up a wait of 20 seconds (WAIT_MS in web/app/src/demo/api.ts).
SOON, LATER = 5.0, 5
BODY_SECONDS = 15  # a request body that has not arrived by then is cut off
SIGN_IN_BYTES, OBJECT_BYTES = 1_000, 16_000  # the JSON bodies; a message may be longer (MAX_BODY_BYTES)
REGISTRATION = ("q_cr_number", "q_vat_number")
FRAMING = 1000  # tokens the provider adds around our text
STAND_IN_SECONDS, STAND_IN_OVER = 3600, "the hour of the stand-in is over"  # from the start of the service: long enough for the load runs
ONLINE_LABELS = json.loads((Path(__file__).parent / "online_labels.json").read_text(encoding="utf-8"))
WORDS = {lang: {**LABELS[lang], **ONLINE_LABELS[lang]} for lang in ("en", "ar")}


def log(event: str, **fields) -> None:
    """Event names, counts and error types only: never a message, name, code, cookie or passcode."""
    if getattr(_request, "rehearsal", False):  # no judge did this (rehearsal.py, which logs what came of it)
        return
    print(json.dumps({"t": int(time.time()), "event": event, **fields}), file=sys.stderr, flush=True)


class _TypeAndPlace(logging.Handler):
    """The log of the parts this service shares with the product, written as `log` does: the kind of error and where it happened.
    Its message and the traceback can hold what a judge typed, so they are left out (ADR-0141 item 9)."""

    def emit(self, record: logging.LogRecord) -> None:
        fault = record.exc_info[1] if record.exc_info else None
        place = [(Path(f.f_code.co_filename).name, line) for f, line in traceback.walk_tb(fault.__traceback__)] if fault else []
        log("internal", part=record.name, type=type(fault).__name__ if fault else record.levelname,
            at="{}:{}".format(*(place[-1] if place else (record.filename, record.lineno))))


_request = threading.local()


@contextmanager
def _asked_from(address: str, gone):
    """Around one request, in its thread: `ledger` charges what the AI costs to this address. A chat message has `gone`, which tells
    that its visitor left: it may wait for money that is set aside for others at the moment."""
    _request.address, _request.gone = address, gone
    try:
        yield
    finally:
        _request.address, _request.gone = "", None


def _left(env):
    """Tells whether the visitor closed the page or pressed stop: their end of the connection is closed."""
    conn = env.get("gunicorn.socket")

    def left() -> bool:
        if conn is None:
            return False
        try:
            ready = select.poll()
            ready.register(conn, select.POLLIN)
            return bool(ready.poll(0)) and not conn.recv(1, socket.MSG_PEEK)
        except (OSError, ValueError):
            return True
    return left


def _guessable(passcode: str) -> bool:
    """Few different characters, a piece of five that comes twice, or a run such as abcde, 54321 or aaaaa."""
    text = passcode.lower()
    steps = [ord(b) - ord(a) for a, b in zip(text, text[1:])]
    return (len(set(text)) < 10 or any(text.find(text[i:i + 5], i + 1) > 0 for i in range(len(text) - 4))
            or any(steps[i] in (-1, 0, 1) and len(set(steps[i:i + 4])) == 1 for i in range(len(steps) - 3)))


def ledger(store: Store, sid: str, send, notify, line: Line, closed=lambda: False):
    """The provider transport behind the stored spending limits: the worst case is charged before the call. It is given back
    only for a refusal that surely cost nothing (`demo_ai.transport`). A founder hears of every refusal, and not of an outage.
    `closed`: the judge started again or signed out, so a message that still waits is not sent."""
    def call(route, request, ctx):
        size = len(json.dumps(request.payload, ensure_ascii=False).encode("utf-8")) + FRAMING  # a token is a byte or more
        worst = compute_call_cost(RATE, input_tokens=size, output_tokens=request.max_output_tokens).cost_micro_usd
        try:
            address = getattr(_request, "address", "")
            left = getattr(_request, "gone", None)
            hold = line.hold(address, partial(store.hold, sid, worst, address), left and (lambda: closed() or left()))
        except SpendRefused as exc:
            log("ai_limit", space=sid[:8], limit=exc.limit, soon=exc.soon)
            if exc.limit not in ("space", "") and not exc.soon:  # one judge's own share is no news, nor is a crowd
                notify.limit(exc.limit)
            raise ProviderNotReached("spending limit") from None
        cost = worst  # what a failure costs, unless the provider surely read nothing
        try:
            r = send(route, request, ctx)
            cost = compute_call_cost(RATE, input_tokens=r.input_tokens, output_tokens=r.output_tokens, cached_tokens=r.cached_tokens).cost_micro_usd
            return r
        except ProviderNotReached as exc:
            cost = 0
            log("ai_not_reached", space=sid[:8], why=str(exc))  # one of the few words of demo_ai.transport
            notify.limit({"rate limited": "provider_busy", STAND_IN_OVER: "stand_in"}.get(str(exc), "provider"))
            raise
        except TransportFailure:
            raise
        except Exception as exc:
            log("ai_failed", space=sid[:8], type=type(exc).__name__)
            notify.limit("provider")
            raise
        finally:
            store.settle(hold, cost)
            line.moved()
    return call


class SpaceAI(DemoAI):
    """The AI connection of one space. It serves the made-up companies of this host and no other (ADR-0141 item 5)."""
    companies = re.compile(r"tnt_demo_[0-9a-f]{24}")


class _NoAI:
    model_id, prompt_version = "none", "none"

    def extract(self, request):
        raise RuntimeError("no AI connection")


def _mask_words(kept: dict) -> None:
    """Hides phones and the like in the owner's words beside an answer: the quote and the rest of the sentence around it. When
    one runs from the quote into the rest, the rest is not kept."""
    quote, (before, after) = kept.get("quote", ""), kept.get("around", ("", ""))
    hidden = [mask(x) for x in (before, quote, after)]
    if quote:
        kept["quote"] = hidden[1]
    if "typed" in kept:  # the amounts of a question that is open
        kept["typed"] = [mask(x) for x in kept["typed"]]
    if "around" in kept:
        kept["around"] = [hidden[0], hidden[2]]
        if mask(before + quote + after) != "".join(hidden):
            del kept["around"]


class _Answers:
    """The lock of one judge's answers. A message keeps it while the AI thinks, for seconds. A page that needs it then is
    refused as busy and asks again by itself, so it holds none of the places that all judges share (pace.py)."""

    def __init__(self):
        self._held, self.asking = threading.Lock(), False

    def __enter__(self):
        while self.asking or not self._held.acquire(timeout=0.2):
            if self.asking:
                raise Refused(429, "busy", 2)

    def __exit__(self, *_):
        self._held.release()

    def during(self, send):
        """`send` to the AI, called by the message that has the lock."""
        def ask(*request):
            self.asking = True
            try:
                return send(*request)
            finally:
                self.asking = False
        return ask


class Space(DiscoveryRuntime):
    """One judge's interview, plan, approval and test phone. Built from the stored answers after a restart."""

    labels = WORDS

    def __init__(self, store: Store, sid: str, send, keyed, notify, line: Line):
        self.sid, self.store, self.tenant, self._keyed = sid, store, f"tnt_demo_{sid}", keyed
        self.principal = Principal(tenant_id=self.tenant, subject=SUBJECT, role_ids=(OWNER,))
        self._plan = None  # (the answers, the plan they make as text, what is left for a person), see `_build`
        self._made_in = None  # the decision that plan was made in, if it was one
        self._lacks = (None, "")  # (those answers, what that plan does not cover as text), see `_not_covered`
        lock = _Answers()
        ai = SpaceAI(lock.during(ledger(store, sid, send, notify, line, lambda: self.closed)), self.tenant, SUBJECT, store.limits.space_micro_usd / 1_000_000) if send else _NoAI()
        # For a typed question to the practice company. It reads none of the answers, so it doesn't keep their lock.
        self.choose = SpaceAI(ledger(store, sid, send, notify, line), self.tenant, SUBJECT, store.limits.space_micro_usd / 1_000_000).choose if send else None
        super().__init__(TestPhone(self.tenant, SUBJECT), ai)
        self._lock = lock
        self.busy = threading.Lock()  # one message, decision or restart at a time
        self.picking = threading.Lock()  # one typed question with the AI at a time; it reads nothing of the space, so an approval goes on beside it
        self.picked = None  # (digest of the words, when, the question the AI picked): the same question sent again after "busy" isn't read twice
        self.closed = False  # dropped: a request that still holds this object must not save anything back
        self._writing = threading.Lock()  # so nothing is written between `close` and what deletes the space
        self._token = secrets.token_urlsafe(32)  # between this object and the stream handler only
        self.deps = Dependencies(verifier=self, runtime=self, approvals=_Approvals(), auditor=Auditor([], self),
                                 resolve_tenant=lambda _host: self.tenant)
        # What this judge decided (see `_seen`): it outlives a restart, the sealed log does not. The latest approval, and every
        # plan that was rejected or sent back, so that no later answer can make one of those open to approval again.
        self.approved, self.sent_back = None, {state: [] for state in SENT_BACK}
        self.given = []  # the digests of the plans this judge approved: the stored one, then those of this process
        self.talked = {"turns": [], "older": False}  # what the chat page shows again; replaced whole, never changed in place
        saved, stamp = store.load(sid)
        if isinstance(saved, dict):
            try:
                session = Session.from_dict(saved.get("session"), self.interviewer.catalog)
            except (SessionInvalid, ValueError, TypeError, AttributeError):
                log("saved_answers_refused", space=sid[:8])
            else:
                self._sessions[(self.tenant, SUBJECT)] = (session, saved.get("thread"))
                turns = saved["turns"] if isinstance(saved.get("turns"), list) else []
                self._keep(*(x for x in turns if isinstance(x, list) and len(x) == 2 and x[0] in SPEAKERS and isinstance(x[1], str)),
                           older=saved.get("older") is True)
                self.approved = saved["approved"] if isinstance(saved.get("approved"), str) else None
                digest = saved.get("approvedDigest")
                if self.approved and isinstance(digest, str) and digest.isascii() \
                        and any(hmac.compare_digest(self.approved.encode("utf-8", "surrogatepass"), self._sealed(digest, known).encode()) for known in (True, False)):
                    self.given = [digest]
                for state in SENT_BACK:
                    self.sent_back[state] = [x for x in saved[state] if isinstance(x, str)] if isinstance(saved.get(state), list) else []
                if isinstance(stamp, str):
                    self._stamps[session.id] = stamp

    def _turn(self, ctx) -> list:
        parts = super()._turn(ctx)
        words = self.labels["ar" if ctx.locale == "ar" else "en"]
        if words["done"] in parts and (state := self.decided(self.draft(ctx.principal))):
            parts[parts.index(words["done"])] = words[f"done_{state}"]  # never "approve it" about a plan that was decided on
        return parts

    def run(self, ctx):
        events = list(super().run(ctx))  # what is kept is what was sent: a refused reply went out as a fixed sentence
        self._keep(("owner", without_personal(ctx.user_text)), ("seshna", "".join(e["delta"] for e in events if "delta" in e)))
        with self._lock:  # the page names the latest reply it shows as its thread: only such a message is an answer (`_turn`)
            session, thread = self._sessions[(self.tenant, SUBJECT)]
            if thread is not None:  # None: this reply's question was not shown
                self._sessions[(self.tenant, SUBJECT)] = (session, events[0]["messageId"])
        yield from events

    def _build(self, session) -> tuple:
        """The plan these answers make: every page reads it, so it is made once and kept while the answers stay the same. Kept
        as text, so nobody who gets it can change it. One per space, gone with the space. Each decision makes it anew, once: a
        decision asks for it more than once, and it was then made in this very decision, from the answers as they still are."""
        def answers():
            return json.dumps([session.to_dict(), self._stamps.get(session.id)], sort_keys=True)
        now = deciding()
        if (now and self._made_in is not now) or self._plan is None or self._plan[0] != answers():
            made = super()._build(session)
            if not made[0]:
                return made
            self._plan, self._made_in = (answers(), json.dumps(made[0]), made[3]), now
        _, plan, held = self._plan
        return json.loads(plan), None, "", held

    def _not_covered(self, blueprint: dict, session, p):
        """Kept like the plan, and for the same answers: `draft` has just called `_build`."""
        if self._lacks[0] != self._plan[0]:
            self._lacks = self._plan[0], json.dumps(super()._not_covered(blueprint, session, p))
        return json.loads(self._lacks[1])

    def _world(self, draft: dict):
        world, key = super()._world(draft), self._read(draft)
        with self._lock:
            self._worlds[key] = self._worlds.pop(key, world)  # the latest one last
            for old in list(self._worlds)[:-MAX_WORLDS]:
                del self._worlds[old]
        return world

    def _settled(self, text: str) -> str:
        for words in (self.labels["en"], self.labels["ar"]):
            text = text.replace(words["done"], words["done_before"])
        return text

    def _keep(self, *turns, older: bool = False) -> None:
        """Adds messages to the conversation, phones and the like hidden, and drops the oldest over the limits. One that
        names the engine, as the reply would spell it (escaped), is left out: the page could not be answered with it."""
        said = ((who, mask(hide_private(text) if who == "owner" else text)) for who, text in turns)
        kept = [*self.talked["turns"], *([who, text] for who, text in said if not ENGINE_NAME.search(json.dumps(text)))]
        first, size = len(kept), 0
        while first and len(kept) - first < MAX_TURNS and (size + len(kept[first - 1][1]) <= MAX_TURNS_TEXT or not size):
            first -= 1
            size += len(kept[first][1])
        self.talked = {"turns": kept[first:], "older": older or self.talked["older"] or first > 0}

    def thread(self):
        """The id of the latest reply, which the next message names; None when its question was not shown."""
        return self._sessions.get((self.tenant, SUBJECT), (None, None))[1]

    def next_steps(self) -> list:
        """What the chat offers after its latest message, in order: ids the screen knows as an answer to send or a page
        to open (web/app/src/demo/NextSteps.tsx). A page added later is one more id here and one more row there.
        "say:<label>" is a choice of the question on the screen: the page shows the label and sends it as the answer."""
        with self._lock:
            session, _ = self._sessions.get((self.tenant, SUBJECT), (None, None))
            if session is None:
                return []
            if self.talk.open(session):
                return [] if self.talk.doubted(session) else ["confirm"]  # which amount holds? A yes does not say it
            if session.offers:
                return ["confirm"] if len(next(iter(session.offers.values()))["values"]) == 1 else []
            choices = self._choices(session)
            if self.talk.can_finish(session):
                asks_number = session.current == VAT_NUMBER and self.interviewer.number_needed(session)
                return [*(["no_number"] if asks_number else []), "usual", *choices]
            if choices:
                return choices
        draft = self.draft(self.principal)
        if draft["status"] != "draft":
            return []
        return NEXT.get(self.decided(draft), ["plan"])

    def _choices(self, session) -> list:
        """The choices that the latest reply shows as "Options: ...", for a question that takes one of them. Code reads each label
        as the answer (`talk._direct`), so a pressed button asks no AI."""
        prompt = self.interviewer.prompt(session)
        if prompt is None or not prompt.options or self.interviewer.catalog.get(prompt.qid).type == "multi_choice":
            return []
        shown = self.talked["turns"][-1][1] if self.talked["turns"] else ""
        return [f"say:{label}" for _, label in prompt.options] if self._options(prompt, self.labels[prompt.language]) in shown else []

    def verify(self, token, tenant_id):
        if tenant_id != self.tenant or not hmac.compare_digest(token.encode(), self._token.encode()):
            raise PermissionError("invalid token")
        return self.principal

    @staticmethod
    def _hide(session) -> None:
        """Phones, emails and the like typed as an answer are hidden in the answer itself, so the plan the judge approves
        is the one that comes back after a restart. Registration numbers are what those questions ask for."""
        for rows in ({q: a["values"] for q, a in session.answers.items()}, session.pending):
            for qid, values in rows.items():
                if qid not in REGISTRATION:
                    values.update({k: mask(v)[:MAX_TEXT] for k, v in values.items() if isinstance(v, str)})

    def close(self) -> None:
        with self._writing:
            self.closed = True

    def _write(self, save, *what) -> None:
        with self._writing:
            if not self.closed:
                save(self.sid, *what)

    def _save(self) -> None:
        session, thread = self._sessions.get((self.tenant, SUBJECT), (None, None))
        if session is not None and not self.closed:
            self._hide(session)
            data = json.loads(json.dumps(session.to_dict()))  # a copy; the owner's words are stored with phones and the like masked
            for words in (*data["answers"].values(), *data["said"].values(), *data["offers"].values()):
                _mask_words(words)
            data["doubts"] = {q: [mask(x) for x in typed] for q, typed in data["doubts"].items()}  # an amount as it was typed may be a phone number after all
            for f in data["flags"]:
                f["detail"] = mask(f["detail"])
            self._write(self.store.save, {"session": data, "thread": thread, **self.talked,
                                          "approved": self.approved, "approvedDigest": self.given[-1] if self.given else None,
                                          **self.sent_back}, self._stamps.get(session.id))

    def _seen(self, draft: dict, state: str = "approved") -> str:
        """What the owner read and decided on, sealed with the host's secret for this space: a value written into the
        database by hand, or copied from another space or another decision, is none. A rejection closes the plan at any
        price, the other two hold at the price and the gaps shown, as in the flow."""
        return self._sealed(*self._read(draft), state)

    def _sealed(self, digest: str, known: bool, state: str = "approved") -> str:
        shown = () if state == "rejected" else (PLANNED_DIGEST, "" if known else "kind of business not known")
        return self._keyed({"approved": "approval"}.get(state, state), self.sid, digest, *shown)

    # ----- the practice company (online_practice.py) ----------------------------------------------------------------
    def approved_plan(self):
        """The plan as the answers make it now, when this judge approved exactly that plan; otherwise None."""
        draft = self.draft(self.principal)
        plan = draft["blueprint"] if draft["status"] == "draft" else None
        return plan if plan and self._approved(draft) and self._given(plan) else None

    def _given(self, plan: dict) -> str:
        """The digest that an approval of this judge was given on, when it is the one of `plan`; otherwise "", which the practice
        package refuses."""
        digest = content_digest(plan)
        return next((given for given in self.given if given == digest), "")

    def _practice_seal(self, plan: dict, answer: str) -> str:
        """Ties a stored answer to this space, this plan and the code that made it, keyed with the host's secret."""
        return self._keyed("practice", self.sid, content_digest(plan), online_practice.CODE, answer)

    def _approvals_seal(self, plan: dict, ids: str) -> str:
        """Ties the approved ids to this space and this plan. Newer code still knows them, so they outlive a new version."""
        return self._keyed("practice-approvals", self.sid, content_digest(plan), ids)

    def kept_practice(self, plan: dict):
        """The stored practice company of exactly this plan, or None."""
        answer, seal, _, _ = self.store.practice(self.sid)
        if answer and seal and hmac.compare_digest(seal.encode(), self._practice_seal(plan, answer).encode()):
            return json.loads(answer)
        return None

    def _kept_approvals(self, plan: dict) -> list:
        """The ids this judge approved in the practice company of exactly this plan."""
        _, _, ids, seal = self.store.practice(self.sid)
        if ids and seal and hmac.compare_digest(seal.encode(), self._approvals_seal(plan, ids).encode()):
            return json.loads(ids)
        return []

    def _keep_practice(self, plan: dict, answer: str, approved: list) -> dict:
        ids = json.dumps(approved)
        self._write(self.store.keep_practice, answer, self._practice_seal(plan, answer), ids, self._approvals_seal(plan, ids))
        return json.loads(answer)

    def make_practice(self, plan: dict) -> tuple:
        """(the practice company, "" or the code of a refusal), stored for the next time in place of an earlier one."""
        approved = self._kept_approvals(plan)
        answer, refused = online_practice.make(plan, self._given(plan), approved)
        return self._keep_practice(plan, answer, approved), refused

    def approve_items(self, plan: dict, made: dict, ids: list) -> tuple:
        """(the practice company after a person approved `ids`, "" or the code of a refusal). A refusal changes nothing."""
        approved = online_practice.approved_with(made, ids)
        if approved == made["practice"]["approved"]:
            return made, ""
        answer, refused = online_practice.make(plan, self._given(plan), approved, made["practice"])
        return (json.loads(answer) if refused else self._keep_practice(plan, answer, approved)), refused

    def _live(self, draft: dict) -> str:
        """What the sealed log of this process says of this plan, never in the middle of a decision."""
        with self._deciding_lock:
            with self._lock:
                world = self._worlds.get(self._read(draft))
            return world.state() if world is not None else "awaiting"

    def _kept(self, draft: dict, live: str = ""):
        """What was decided on this very plan before a restart, or None. A changed answer makes another plan, and so does
        a changed price, except for a rejected plan. `live`: what `_live` just said of it."""
        def held(state, seals):
            seal = self._seen(draft, state).encode()
            return any(hmac.compare_digest(x.encode("utf-8", "surrogatepass"), seal) for x in seals)
        if (live or self._live(draft)) != "awaiting":
            return None  # decided in this process: the flow answers itself
        return next((s for s in SENT_BACK if held(s, self.sent_back[s])), None) \
            or ("approved" if self.approved is not None and held("approved", [self.approved]) else None)

    def _approved(self, draft: dict) -> bool:
        live = self._live(draft)
        return live == "approved" or self._kept(draft, live) == "approved"

    def decided(self, draft: dict) -> str:
        """approved, rejected or changes_requested, whether decided in this process or before; "" while it is open."""
        live = self._live(draft)
        state = self._kept(draft, live) or live
        return state if state in ("approved", *SENT_BACK) else ""

    def review(self, p) -> dict:
        draft = self.draft(p)
        out = self._review_of(draft, p)
        kept = self._kept(draft) if out["status"] == "review" else None
        if kept:  # as the flow shows a plan that was decided on: nothing left to decide
            view = {**out["view"], "state": {"value": kept, "labelKey": f"oa.state.{kept}"}, "canDecide": False,
                    "decisions": [{**d, "allowed": False} for d in out["view"]["decisions"]],
                    "blockers": [{"key": b, "labelKey": f"oa.blocker.{b}"} for b in (*(x for x in SENT_BACK if x == kept), "already_decided")]}
            if kept == "approved":
                view.update(buildState="owner_approved", buildStateKey="oa.build.owner_approved")
            out["view"] = view
        return out

    def _decision(self, p, body: dict) -> tuple:
        draft = self.draft(p)
        # Now or before a restart, so the same press sent twice reads this too. A page that shows another plan hears that the plan changed.
        if draft["status"] == "draft" and body.get("seenBlueprintDigest") == content_digest(draft["blueprint"]) and self.decided(draft):
            return 409, {"error": {"code": "OA-007"}}  # the flow's own answer to a second decision
        status, payload = super()._decision(p, body)
        if status == 200 and draft["status"] == "draft":
            state = self._live(draft)
            seal = self._seen(draft, state) if state in ("approved", *SENT_BACK) else None
            if state == "approved":
                self.approved, digest = seal, content_digest(draft["blueprint"])
                self.given = [*(d for d in self.given if d != digest), digest][-MAX_WORLDS:]
                self.store.keep_practice(self.sid)  # a newly approved plan starts with a new practice company, nothing approved in it
            elif seal and seal not in self.sent_back[state]:
                self.sent_back[state].append(seal)
            if seal:
                session, _ = self._sessions[(self.tenant, SUBJECT)]
                # The chat opens on what comes next, and no longer asks for a decision that was made.
                self.talked = {**self.talked, "turns": [[who, self._settled(text)] for who, text in self.talked["turns"]]}
                self._keep(("seshna", self.labels[session.language][f"done_{state}"]))
                self._save()
        return status, payload

    def stream(self, raw: bytes, language: str) -> tuple:
        """(status, headers, body) of one message. The answers are saved before the reply leaves."""
        res = handle_request(self.deps, method="POST", body=raw, host="space",
                             headers={"authorization": f"Bearer {self._token}", "accept-language": language})
        body = b"".join(res.body)
        self._save()
        return res.status, res.headers, body


class Spaces:
    def __init__(self, store: Store, send, keyed, notify):
        self.store, self._send, self._keyed, self._notify, self._line = store, send, keyed, notify, Line()
        self._open: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, sid: str) -> Space:
        with self._lock:
            space = self._open.pop(sid, None) or Space(self.store, sid, self._send, self._keyed, self._notify, self._line)
            self._open[sid] = space
            for old in list(self._open)[:-MAX_RUNTIMES]:
                x = self._open[old]
                if x.picking.acquire(blocking=False):  # never while it is answering; then for good
                    if x.busy.acquire(blocking=False):
                        self._open.pop(old).closed = True
                    else:
                        x.picking.release()
            return space

    def drop(self, sid: str, also=None, only=None) -> None:
        """Forgets the space; `also`, the store's `erase` or `close_space`, runs before any other request can build it again.
        `only`: this one, and not the one that was made in its place."""
        with self._lock:
            if only is not None and self._open.get(sid) is not only:
                return
            space = self._open.pop(sid, None)
            if space is not None:
                space.close()
            if also:
                also(sid)


class Tries:
    """Wrong passcodes per client address."""

    def __init__(self, clock=time.time):
        self._clock, self._seen, self._lock = clock, OrderedDict(), threading.Lock()

    def blocked(self, source: str, most: int = TRIES) -> bool:
        with self._lock:
            count, since = self._seen.get(source, (0, 0))
            return count >= most and self._clock() - since < TRY_WINDOW

    def failed(self, source: str) -> None:
        with self._lock:
            count, since = self._seen.pop(source, (0, self._clock()))
            if self._clock() - since >= TRY_WINDOW:
                count, since = 0, self._clock()
            self._seen[source] = (count + 1, since)
            while len(self._seen) > 10_000:
                self._seen.popitem(last=False)


def _cut(conn) -> None:
    try:
        conn.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass  # already closed


REASONS = {200: "OK", 204: "No Content", 302: "Found", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden",
           404: "Not Found", 405: "Method Not Allowed", 409: "Conflict", 413: "Content Too Large",
           421: "Misdirected Request", 429: "Too Many Requests", 500: "Internal Server Error",
           503: "Service Unavailable"}


def in_background(job) -> None:
    threading.Thread(target=job, daemon=True).start()


def end_of(day: str) -> float:
    """The moment the demo ends: the start of `day` in UTC, on the server's clock."""
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
            return datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:  # no such day
        pass
    raise StudioConfigError("DEMO_END_DAY must be a day written YYYY-MM-DD: from that day on nobody signs in")


class App(Answers):
    """`later` gets work that nobody waits for (`_ahead`); without it that work is not done."""

    def __init__(self, *, origin: str, passcode: str, secret: str, end_day: str, store: Store, static: Path, send=None, ip_header: str = "",
                 clock=time.time, alert=None, later=lambda job: None, stand_in: bool = False):
        self._stand_in = stand_in  # the AI is `stand_in_ai.py`: a load run costs nothing
        url = urlsplit(origin)
        local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")
        if not (url.scheme == "https" or local) or not url.netloc or origin != f"{url.scheme}://{url.netloc}":
            raise StudioConfigError("DEMO_ORIGIN must be an https origin without a path")
        if len(passcode) < MIN_PASSCODE:
            raise StudioConfigError(f"DEMO_PASSCODE needs at least {MIN_PASSCODE} characters")
        if passcode != passcode.strip():
            raise StudioConfigError("DEMO_PASSCODE has a blank or a line end around it: nobody could sign in with it")
        if _guessable(passcode):
            raise StudioConfigError("DEMO_PASSCODE is too easy to guess: make a random one with openssl rand -hex 16")
        if ip_header and not re.fullmatch(r"[A-Za-z0-9-]+", ip_header):
            raise StudioConfigError("DEMO_IP_HEADER must be one header name")
        if len(secret) < MIN_SECRET:
            raise StudioConfigError(f"DEMO_SECRET needs at least {MIN_SECRET} characters")
        if len(set(secret)) < 8 or secret == passcode:
            raise StudioConfigError("DEMO_SECRET must be a random value of its own")
        self._ends = end_of(end_day)
        self.origin, self.host, self._secret = origin, url.netloc, secret.encode("utf-8")
        self._passcode = hashlib.sha256(passcode.encode("utf-8")).digest()
        self.store, self.static = store, Path(static).resolve()
        store.gate = self._keyed("passcode", passcode)
        if not (self.static / "demo" / "index.html").is_file():
            raise StudioConfigError("DEMO_STATIC has no demo page: build the screens first")
        self.notify = Notifier(store, alert, log)
        self.spaces, self.tries, self._clock = Spaces(store, send, self._keyed, self.notify), Tries(clock), clock
        self._ip_key = "HTTP_" + ip_header.upper().replace("-", "_") if ip_header else ""
        self._purged = 0.0
        self._csp, self._pages = page_policy(), demo_pages()
        # What makes a company, what approves (the plan, or items in the company), what only reads a company. None waits behind another.
        self._line, self._approvals, self._reads = online_practice.Line(), Turns(), online_practice.Line()
        self.pace, self._log, self._later, self._making = Pace(), log, later, online_practice.Ahead()

    # ----- WSGI --------------------------------------------------------------------------------------------------
    def __call__(self, env, start_response):
        try:
            status, headers, body = self._route(env)
        except Refused as r:
            said = ONLINE_LABELS["refused"].get("making" if r.making else r.code)  # plain words for the pages that show them
            status, headers, body = self._json(r.status, {"error": {"code": r.code, **({"message": said} if said else {}), **({"making": True} if r.making else {})}})
            if r.retry_after:
                headers.append(("Retry-After", str(r.retry_after)))
        except Exception as exc:  # fail closed, no detail on the wire
            log("error", type=type(exc).__name__)
            if isinstance(exc, sqlite3.Error):  # on a read-only disk, for example, every message ends here, before the AI is asked
                self.notify.limit("store")
            status, headers, body = self._json(500, {"error": {"code": "internal_error"}})
        headers += [("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"),
                    ("Referrer-Policy", "no-referrer"), ("X-Robots-Tag", "noindex, nofollow"),
                    ("Strict-Transport-Security", "max-age=31536000")]
        start_response(f"{status} {REASONS.get(status, 'Error')}", headers)
        return [b"" if env.get("REQUEST_METHOD") == "HEAD" else body]

    def _json(self, status: int, payload: dict, extra=()) -> tuple:
        text = json.dumps(payload, ensure_ascii=True, allow_nan=False)
        if ENGINE_NAME.search(text):  # fail closed: the engine is invisible (ADR-0016)
            log("engine_name_blocked")
            status, text = 500, '{"error": {"code": "internal_error"}}'
        return status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store"), *extra], \
            text.encode("ascii")

    def _route(self, env) -> tuple:
        method, path = env.get("REQUEST_METHOD", ""), env.get("PATH_INFO") or "/"
        self._purge()
        if path == "/healthz":  # the platform asks by its own host name
            self.store.practice("")  # whether the database answers: one look by its key, whatever it holds
            return self._json(200, {"ok": True, **({"aiStandIn": True} if self._stand_in else {})})  # the load run asks before it sends anything
        if env.get("HTTP_HOST") != self.host:
            raise Refused(421, "invalid_request")
        if not path.startswith("/v1/"):
            if method not in ("GET", "HEAD"):
                raise Refused(405, "invalid_request")
            return self._page(path)
        route = {("POST", "/v1/demo/sign-in"): self._sign_in, ("GET", "/v1/demo/session"): self._session,
                 ("GET", "/v1/demo/conversation"): self._conversation, ("GET", "/v1/demo/next"): self._next,
                 **{("GET", f"/v1/demo/{part}"): partial(self._practice, part) for part in online_practice.PARTS},
                 ("POST", "/v1/demo/practice/release"): self._release,
                 ("GET", "/v1/demo/reminders"): self._reminders, ("POST", "/v1/demo/ask"): self._ask,
                 ("GET", "/v1/demo/tools"): partial(self._of_plan, tool_rows), ("GET", "/v1/demo/accountant"): partial(self._of_plan, accountant_rows),
                 ("POST", "/v1/demo/search"): self._find, ("GET", "/v1/demo/company"): self._company,
                 ("GET", "/v1/demo/phone"): self._phone, ("POST", "/v1/demo/restart"): self._restart,
                 ("POST", "/v1/demo/sign-out"): self._sign_out,
                 ("POST", "/v1/agent/stream"): self._stream, ("POST", "/v1/discovery/decision"): self._decision,
                 ("POST", "/v1/discovery/try"): self._try,
                 ("GET", "/v1/discovery/draft"): self._draft, ("GET", "/v1/discovery/review"): self._review,
                 }.get((method, path))
        if route is None:
            raise Refused(404, "not_found")
        # another site's page can neither send a request here nor learn anything from one
        if env.get("HTTP_ORIGIN", self.origin if method == "GET" else None) != self.origin \
                or env.get("HTTP_SEC_FETCH_SITE", "same-origin") != "same-origin":
            raise Refused(403, "forbidden")
        # 401, so every page that is still open leads to the sign-in page, which says it; deleting one's words goes on working
        if path != "/v1/demo/sign-out" and self._clock() >= self._ends:
            raise Refused(401, "ended")
        if path in ("/v1/demo/sign-in", "/v1/demo/session", "/v1/demo/sign-out"):  # no space is opened and no plan is made
            return route(env)
        sid = self._sid(env)
        if sid is None:
            raise Refused(401, "signed_out")
        if method == "POST":  # places are few, so one is taken when the whole request is here
            env["wsgi.input"] = BytesIO(self._body(env, WAIT_FOR_AI.get(path, OBJECT_BYTES)))
        try:
            with self.pace.one(sid, self._source(env), long=LONG.get(path, "")), \
                    _asked_from(self._today(self._source(env)), _left(env) if path == "/v1/agent/stream" else None):
                said = route(env)
        except Busy:
            raise Refused(429, "busy", 2) from None
        if self._sid(env) != sid:  # signed out while this was worked out: nobody gets the answer
            raise Refused(401, "signed_out")
        if path != "/v1/demo/restart" and (space := env.get("demo.space")) and space.closed:  # started again: it is about what was deleted
            raise Refused(429, "busy", 2)
        return said

    def _purge(self) -> None:
        now = self._clock()
        if now - self._purged >= 3600:
            self._purged = now
            for sid in self.store.purge():
                self.spaces.drop(sid)

    # ----- request parts -----------------------------------------------------------------------------------------
    def _body(self, env, most: int = MAX_BODY_BYTES) -> bytes:
        length = (env.get("CONTENT_LENGTH") or "").strip()
        if not (length.isascii() and length.isdigit() and len(length) <= 8) or int(length) > most:
            raise Refused(413, "invalid_request")
        conn = env.get("gunicorn.socket")  # no server setting ends a thread that waits for a body, so the connection is cut
        cut = threading.Timer(BODY_SECONDS, _cut, (conn,)) if conn is not None else None
        if cut:
            cut.daemon = True
            cut.start()
        try:
            with self.pace.arriving(self._source(env), env.get("PATH_INFO") != "/v1/demo/sign-in"):
                raw = env["wsgi.input"].read(int(length))
        except Busy:
            raise Refused(429, "busy", 2) from None
        except OSError:
            raise Refused(400, "invalid_request") from None
        finally:
            if cut:
                cut.cancel()
        if len(raw) != int(length):
            raise Refused(400, "invalid_request")
        return raw

    def _keyed(self, *parts: str) -> str:
        return hmac.new(self._secret, "\0".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()

    @staticmethod
    def _says_json(env) -> None:
        if (env.get("CONTENT_TYPE") or "").split(";")[0].strip().lower() != "application/json":
            raise Refused(400, "invalid_request")

    def _object(self, env, most: int = OBJECT_BYTES) -> dict:
        self._says_json(env)
        try:
            body = json.loads(self._body(env, most))
        except (ValueError, RecursionError):
            body = None
        if type(body) is not dict:
            raise Refused(400, "invalid_request")
        return body

    def _token(self, env) -> str | None:
        found = [v for k, _, v in (c.strip().partition("=") for c in env.get("HTTP_COOKIE", "").split(";")) if k == COOKIE]
        return found[0] if len(found) == 1 else None

    def _sid(self, env):
        token = self._token(env)
        return None if token is None else self.store.space_of(token)

    def _space(self, env) -> Space:
        sid = self._sid(env)
        if sid is None:
            raise Refused(401, "signed_out")
        space = self.spaces.get(sid)
        if self._sid(env) != sid:  # signed out since the line above: the space must not live on, and nothing be written to it
            self.spaces.drop(sid)
            raise Refused(401, "signed_out")
        env["demo.space"] = space  # `_route` looks at it once more before it answers
        return space

    def _source(self, env) -> str:
        """The visitor's address: the last entry of the host's header (the one its proxy added; a visitor can invent the
        ones before it), or the connection's when no header is set (this computer only). Without a readable outside address
        nobody signs in: all visitors would share one visitor's limits, and nobody would notice."""
        raw = env.get(self._ip_key, "").rpartition(",")[2] if self._ip_key else env.get("REMOTE_ADDR", "")
        try:
            ip = ipaddress.ip_address(raw.strip())
        except ValueError:
            ip = None
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip is None or (self._ip_key and any(ip in net for net in INNER)):
            log("visitor_address_unreadable", header_sent=self._ip_key in env)
            self.notify.limit("address")
            raise Refused(503, "unavailable")
        return str(ipaddress.ip_network(f"{ip}/48", strict=False)) if ip.version == 6 else str(ip)

    def _today(self, source: str) -> str:
        """The digest under which this address is counted today. Tomorrow it has another one."""
        return self._keyed("source", str(int(self._clock()) // DAY), source)

    # ----- routes ------------------------------------------------------------------------------------------------
    def _sign_in(self, env) -> tuple:
        source = self._source(env)
        given = self._object(env, SIGN_IN_BYTES).get("passcode")
        if self.tries.blocked(source, GUESSES):
            raise Refused(429, "too_many_tries", TRY_WINDOW)
        good = type(given) is str and len(given) <= 200 and hmac.compare_digest(
            hashlib.sha256(given.strip().encode("utf-8", "surrogatepass")).digest(), self._passcode)
        if not good:  # a few wrong ones never lock out a judge at the same address who has the right one
            blocked = self.tries.blocked(source)
            self.tries.failed(source)
            if blocked:
                raise Refused(429, "too_many_tries", TRY_WINDOW)
            log("sign_in_refused")
            raise Refused(403, "wrong_passcode")
        if self._sid(env):
            return self._signed_in(self._token(env))
        try:
            sid, token = self.store.open_space(self._today(source))
        except SourceLimitReached:
            log("source_limit")
            self.notify.limit("source")
            raise Refused(503, "full_here") from None
        except LimitReached:
            log("space_limit")
            self.notify.limit("spaces")
            raise Refused(503, "full_today") from None
        log("space_opened", space=sid[:8])
        return self._signed_in(token)

    def _signed_in(self, token: str) -> tuple:
        """The cookie lasts as long as the stored words: `keep_days` from now, set again at every visit. If it ended before
        them, Sign out would say that it is done while the words were still there."""
        cookie = f"{COOKIE}={token}; Path=/; Max-Age={self.store.limits.keep_days * DAY}; Secure; HttpOnly; SameSite=Strict"
        return self._json(200, {"signedIn": True}, [("Set-Cookie", cookie)])

    def _session(self, env) -> tuple:
        """Every page asks this when it opens."""
        return self._signed_in(self._token(env)) if self._sid(env) else self._json(200, {"signedIn": False})

    def _conversation(self, env) -> tuple:
        space = self._space(env)
        thread, talked = space.thread(), space.talked  # in this order: a reply that lands in between is shown, not named
        return self._json(200, {"turns": [{"role": who, "text": text} for who, text in talked["turns"]], "older": talked["older"], "thread": thread})

    def _next(self, env) -> tuple:
        steps = self._space(env).next_steps()
        return self._json(200, {"next": [s for s in steps if s != "practice" or ("practice",) in self._pages]})

    def _hold(self, space: Space) -> None:
        if not space.busy.acquire(blocking=False):
            raise Refused(429, "busy", 2)
        if space.closed:  # started again, or put away, while this request was on its way
            space.busy.release()
            raise Refused(429, "busy", 2)

    def _stream(self, env) -> tuple:
        space, raw = self._space(env), self._body(env)
        self._says_json(env)
        try:
            text = parse_run_input(raw).user_text
        except InputRejected as exc:
            raise Refused(exc.status, "invalid_request") from None
        if len(text) > MAX_MESSAGE:
            raise Refused(413, "message_too_long")
        self._hold(space)
        try:
            self._count(space, chat=True)
            began, cost = time.monotonic(), self.store.spent(space.sid)
            status, headers, body = space.stream(raw, env.get("HTTP_ACCEPT_LANGUAGE", ""))
            log("message", space=space.sid[:8], status=status, ms=round((time.monotonic() - began) * 1000),
                micro_usd=self.store.spent(space.sid) - cost)
        except Gone:  # nobody reads this answer; the space is made again from what was stored before the message
            log("left_while_waiting", space=space.sid[:8])
            self.spaces.drop(space.sid, only=space)
            raise (Refused(401, "signed_out") if self._sid(env) is None else Refused(429, "busy", 2)) from None
        finally:
            space.busy.release()
        if ENGINE_NAME.search(body.decode("utf-8", "replace")):
            log("engine_name_blocked")
            raise Refused(500, "internal_error")
        return status, [(k.title(), v) for k, v in headers if k.lower() != "cache-control"] + [("Cache-Control", "no-store")], body

    def _fresh(self, env, call):
        """`call(space)`. When the test phone's session has ended, the space is rebuilt once from its stored answers."""
        space = self._space(env)
        try:
            return call(space)
        except SessionExpired:
            self.spaces.drop(space.sid)
            return call(self._space(env))

    def _draft(self, env) -> tuple:
        space = self._space(env)
        return self._json(200, space.draft(space.principal))

    def _review(self, env) -> tuple:
        return self._json(200, self._fresh(env, lambda s: s.review(s.principal)))

    def _phone(self, env) -> tuple:
        return self._json(200, self._space(env).identity.code())

    def _decision(self, env) -> tuple:
        self._paced(self._space(env), env, "approves")  # signed in before the body is read
        body = self._object(env)
        if code := refused_on_face(body):  # before it takes a place in the line of the approvals
            return self._json(409, {"error": {"code": code}})

        def decide(space):
            with self._approving(space, env):
                status, payload = space.decision(space.principal, body)
            log("decision", space=space.sid[:8], status=status)
            if status == 200 and body.get("decision") == "approve":
                self._later(partial(self._ahead, space))
            return status, payload
        return self._json(*self._fresh(env, decide))

    def _try(self, env) -> tuple:
        space = self._space(env)
        return self._json(*space.try_plan(space.principal, self._object(env)))

    @staticmethod
    def _approved_plan(space: Space) -> dict:
        plan = space.approved_plan()
        if plan is None:
            raise Refused(409, "not_approved")
        return plan

    @contextmanager
    def _approving(self, space: Space, env):
        """This judge's turn to approve. They may have waited seconds for it, so everything it stands on is read inside, and nothing
        before it. Who waits too long, closes the page or starts again has approved nothing."""
        self._hold(space)
        try:
            with self._approvals.mine(_left(env), self._source(env)):
                if space.closed:
                    raise Refused(429, "busy", 2)
                yield
        except Busy as exc:
            log("approval_not_heard", space=space.sid[:8], why=str(exc))
            raise Refused(429, "busy", 2) from None
        finally:
            space.busy.release()

    @contextmanager
    def _turn(self, space: Space, line=None, left=lambda: False):
        """One calculation at a time for all judges, and one place in the line for one judge. Who started again, or `left`, while they
        waited has no turn: it is looked at when the turn has come."""
        try:
            with (line or self._line).place() as turn:
                self._hold(space)
                try:
                    with turn:
                        if space.closed or left():
                            raise Refused(429, "busy", 2)
                        yield
                finally:
                    space.busy.release()
        except online_practice.Full:
            log("practice_line_full")
            raise Refused(429, "busy", 2) from None

    def _practice(self, part: str, env) -> tuple:
        """One part of the practice company of the plan this judge approved: from the stored one, or from a new one."""
        space = self._space(env)
        made = self._kept(space)
        if made is None:
            with self._turn(space):
                plan = self._approved_plan(space)  # read again: this request may have waited behind a decision
                made = space.kept_practice(plan) or self._build(space, plan)
        return self._json(409, made) if made.get("ok") is False else self._json(200, made[part])

    def _kept(self, space: Space):
        """The stored company of the plan this judge approved, or None: this request has to make it. The one that is made ahead for them is
        waited for when it is nearly there, in a place of the line. Otherwise the page hears after how many seconds it asks again by itself."""
        made = space.kept_practice(self._approved_plan(space))
        if made is not None:
            return made
        try:
            with self._line.place():
                left = self._making.ready(space.sid, SOON)
        except online_practice.Full:
            left = self._making.ready(space.sid, 0)
        if left:
            log("practice_not_ready", space=space.sid[:8], seconds=round(left, 1))
            raise Refused(429, "busy", min(LATER, max(1, round(left))), making=True)
        return space.kept_practice(self._approved_plan(space))

    def _ahead(self, space: Space) -> None:
        """Makes the practice company while the judge reads that the plan is approved, so a room that opens it at one moment
        finds it made. It takes no place in the line, and one at a time waits for its turn, so a visitor whose company nobody makes ahead
        waits behind one of these at most. If anything is in the way, the first visit makes it."""
        try:
            with self._making.mine(space.sid, self._approvals.quiet), self._line.turn:
                self._hold(space)
                try:
                    plan = self._approved_plan(space)
                    if space.kept_practice(plan) is None:
                        self._build(space, plan)
                finally:
                    space.busy.release()
        except Refused as exc:
            log("practice_ahead_skipped", space=space.sid[:8], why=exc.code)
        except Exception as exc:  # noqa: BLE001 - nobody waits for this answer
            log("practice_ahead_failed", space=space.sid[:8], type=type(exc).__name__)

    def _build(self, space: Space, plan: dict) -> dict:
        self._count(space)  # so nobody can keep the service building all day
        began = time.monotonic()
        made, refused = space.make_practice(plan)
        log("practice", space=space.sid[:8], refused=refused, ms=round((time.monotonic() - began) * 1000))
        return made

    def _release(self, env) -> tuple:
        """The judge, in the place of the plan's approvers, approves items that wait in their own practice company. The browser
        names ids and the plan they were shown for, and nothing else; what an id is, and what its approval changes, comes from the
        company's own month. The numbers repeat from plan to plan, so a list of an earlier plan approves nothing."""
        space = self._space(env)  # signed in before the body is read
        self._paced(space, env, "approves")
        body = self._object(env)
        ids = body.get("ids")
        if set(body) != {"ids", "planDigest"} or type(body["planDigest"]) is not str or type(ids) is not list or not 0 < len(ids) <= online_practice.MOST_IDS or any(type(i) is not str for i in ids):
            raise Refused(400, "invalid_request")
        gone, until = _left(env), time.monotonic() + pace.TURN_SECONDS
        with self._approving(space, env), worked_out_anew():
            done = self._approve(space, body, make=False)
        if done is None:  # no company is kept yet, so this one waits with the others who make one
            with self._turn(space, left=lambda: gone() or time.monotonic() >= until), worked_out_anew():
                done = self._approve(space, body, make=True)
        return done

    def _approve(self, space: Space, body: dict, make: bool):
        """The answer to an approval, on this judge's turn: all that it stands on is read here. None: the company must be made first."""
        plan, ids = self._approved_plan(space), body["ids"]
        if body["planDigest"] != content_digest(plan):
            raise Refused(409, "not_waiting")
        made = space.kept_practice(plan)
        if made is None and not make:
            return None
        made = made or self._build(space, plan)
        if made.get("ok") is False:
            return self._json(409, made)
        self._count(space)
        began = time.monotonic()
        try:
            made, refused = space.approve_items(plan, made, ids)
        except online_practice.NotWaiting:
            raise Refused(409, "not_waiting") from None
        log("practice_release", space=space.sid[:8], items=len(ids), refused=refused, ms=round((time.monotonic() - began) * 1000))
        if refused:
            return self._json(409, made)
        return self._json(200, {"approved": len(made["practice"]["approved"]), "waiting": len(made["practice"]["held"])})

    def _count(self, space: Space, chat: bool = False) -> None:
        try:
            self.store.count_message(space.sid, chat)
        except LimitReached:
            log("message_limit", space=space.sid[:8])
            raise Refused(429, "daily_limit", 300) from None

    def _restart(self, env) -> tuple:
        """Works at once, also while a message or a question waits for the AI: what comes back later is not kept."""
        space = self._space(env)
        self.spaces.drop(space.sid, self.store.erase)
        log("restarted", space=space.sid[:8])
        return self._json(200, {"ok": True})

    def _sign_out(self, env) -> tuple:
        """Ends the session for good, so the next person at this computer finds nothing: no cookie opens the space again, and
        what was made in it is deleted, since nobody could reach it any more. No limit and no running request holds it up; what
        such a request brings back is neither sent (`_route`) nor kept (`Space._write`)."""
        sid = self._sid(env)
        if sid is None:
            raise Refused(401, "signed_out")
        self.spaces.drop(sid, self.store.close_space)
        log("signed_out", space=sid[:8])
        return self._json(200, {"signedIn": False}, [("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict")])

    # ----- the screens -------------------------------------------------------------------------------------------
    def _page(self, path: str) -> tuple:
        if any(ord(c) < 32 or ord(c) == 127 for c in path):  # a line break must not reach a header
            raise Refused(404, "not_found")
        parts = path.split("/")[1:]
        top = parts[0]
        page = any(tuple(parts[:len(p)]) == p for p in self._pages)
        inside = page or (top in ASSET_DIRS and len(parts) > 1) or path == "/manifest.webmanifest"
        if inside and not any(p in (".", "..") or "\\" in p or "\0" in p or p.startswith(".") for p in parts):
            if path.endswith("/") or "." not in parts[-1]:
                if not path.endswith("/"):
                    return 302, [("Location", path + "/"), ("Cache-Control", "no-store")], b""
                parts = [*parts[:-1], "index.html"]
            file = self.static.joinpath(*parts).resolve()
            if file.is_relative_to(self.static) and file.is_file():
                kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                if kind.startswith("text/") or kind == "application/javascript":
                    kind += "; charset=utf-8"
                keep = "public, max-age=31536000, immutable" if path.startswith("/_next/static/") else "no-cache"
                return 200, [("Content-Type", kind), ("Cache-Control", keep), ("Content-Security-Policy", self._csp),
                             ("X-Frame-Options", "DENY")], file.read_bytes()
            if not page:
                raise Refused(404, "not_found")
        return 302, [("Location", "/demo/"), ("Cache-Control", "no-store")], b""


def page_policy() -> str:
    """The Content-Security-Policy the screens already ship with (web/app/vercel.json), so the two cannot drift."""
    rules = json.loads((P.REPO / "web" / "app" / "vercel.json").read_text(encoding="utf-8"))["headers"]
    found = [h["value"] for r in rules if "fonts.googleapis" not in json.dumps(r) for h in r["headers"]
             if h["key"] == "Content-Security-Policy"]
    if len(found) != 1:
        raise StudioConfigError("one page policy expected in web/app/vercel.json")
    return found[0]


def demo_pages() -> tuple:
    """The addresses of the screens, each as its segments, from the one list the menu uses too. An address opens a screen
    and everything below it. A list that is missing or wrong in any entry stops the start: nothing is guessed or left open."""
    try:
        rows = json.loads((P.REPO / "web" / "app" / "demo-pages.json").read_text(encoding="utf-8"))
        good = isinstance(rows, list) and all(
            isinstance(x, dict) and type(x.get("ready")) is bool and isinstance(x.get("path"), str)
            and re.fullmatch(r"[a-z0-9-]+(/[a-z0-9-]+)*", x["path"]) and x["path"].split("/")[0] not in NOT_PAGES for x in rows)
    except (OSError, ValueError):
        good = False
    pages = tuple(tuple(x["path"].split("/")) for x in rows if x["ready"]) if good else ()
    if ("demo",) not in pages:  # every other address leads to the sign-in page
        raise StudioConfigError("web/app/demo-pages.json is missing or not a list of pages with the sign-in page (demo) ready")
    return pages


def for_an_hour(send):
    """The stand-in for the AI, left on by mistake, stops by itself: the interview goes on without the AI, and a founder is told (`ledger`).
    The service can't refuse it on the public address, because the load run goes through that address."""
    until = time.monotonic() + STAND_IN_SECONDS

    def ask(*request):
        if time.monotonic() >= until:
            raise ProviderNotReached(STAND_IN_OVER)
        return send(*request)
    return ask


def create_app() -> App:
    env = os.environ
    missing = [k for k in ("DEMO_ORIGIN", "DEMO_PASSCODE", "DEMO_SECRET", "DEMO_END_DAY", "DEMO_DB", "DEMO_STATIC") if not env.get(k)]
    if missing:
        raise StudioConfigError("missing settings: " + ", ".join(missing))
    if env["DEMO_ORIGIN"].startswith("https:") and not env.get("DEMO_IP_HEADER"):
        raise StudioConfigError("DEMO_IP_HEADER is required on a public address: every limit per visitor depends on it")
    elsewhere = env.get("ANTHROPIC_BASE_URL", "")
    if elsewhere and env.get("ANTHROPIC_API_KEY") != stand_in_ai.KEY:
        raise StudioConfigError("ANTHROPIC_BASE_URL is set, so the AI's key and the judges' words would go to that address. It is for a load run with the "
                                f"stand-in, together with ANTHROPIC_API_KEY={stand_in_ai.KEY}: take it away (README, \"The load run\")")
    logging.root.handlers = [_TypeAndPlace()]
    send = None
    if env.get("ANTHROPIC_API_KEY") and time.time() < end_of(env["DEMO_END_DAY"]):  # after the end the key may be gone
        import anthropic  # only with a key: the interview also runs without the AI library
        from .demo_ai import PROVIDER, TIMEOUT_S
        client = anthropic.Anthropic(base_url=elsewhere or PROVIDER, max_retries=0, timeout=TIMEOUT_S)
        good, why = answers_for_us(client, anthropic)
        if good is False:
            raise StudioConfigError(f"ANTHROPIC_API_KEY or the model is refused by the provider ({why})")
        if good is None:  # their outage, not our mistake: the interview goes on without the AI until they are back
            log("ai_unchecked", type=why)
        send = for_an_hour(transport(client, anthropic)) if elsewhere else transport(client, anthropic)
    if time.time() < end_of(env["DEMO_END_DAY"]):  # afterwards nobody signs in
        from .rehearsal import rehearse  # it imports this module
        log("rehearsed", **rehearse(Path(env["DEMO_STATIC"])))
    app = App(origin=env["DEMO_ORIGIN"], passcode=env["DEMO_PASSCODE"], secret=env["DEMO_SECRET"], end_day=env["DEMO_END_DAY"],
              store=Store(env["DEMO_DB"], Limits()), static=Path(env["DEMO_STATIC"]), send=send, ip_header=env.get("DEMO_IP_HEADER", ""),
              alert=webhook(env["DEMO_ALERT_URL"]) if env.get("DEMO_ALERT_URL") else None, later=in_background,
              stand_in=bool(send and elsewhere))
    log("started", end_day=env["DEMO_END_DAY"], ai=send is not None, ai_stand_in=bool(send and elsewhere), alert=bool(env.get("DEMO_ALERT_URL")), ip_header=env.get("DEMO_IP_HEADER", ""),
        spaces=app.store.count())  # 0 after a restart: the database is not on the lasting disk
    return app
