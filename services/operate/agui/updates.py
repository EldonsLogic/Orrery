"""Notification and live-update stream for boards, the inbox and HR (OPR-027), on the chat stream's rails.

Same host-resolved tenant, same token verification, same event allow-list and SSE framing as `core.py`; only the
Custom names differ (`UPDATES_CUSTOM_NAMES`, kept out of the chat allow-list). No separate real-time server: a
bounded polling loop over an injected read-only `NotificationFeed` (decision in the OPR-027 log). Served async
(`streaming.py`), an open stream holds no thread while it waits; its cursor is opaque (`cursor.py`). Nothing here
changes state or approves anything. Every notification is re-checked for tenant, surface, audience and shape."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass, field, replace

from . import cursor as cursors
from . import events as ev
from .alerts import Alerts
from .calls import BoundedCalls, CallRefused, NotAsked
from .connects import Connects
from .core import Dependencies, Response, SSE_HEADERS, _bearer, _error_frame, _json_error, _locale, authenticate
from .errors import AuthFailure, DomainFailure, InputRejected
from .notifications import SURFACES, Notification, NotificationFeed, Unresolved, check, message_for
from .ports import RolesUnread
from .steps import Share, Steps
from .streaming import Pause, UpdatesStream
from .tries import Tries

log = logging.getLogger("agui")
PATH = "/v1/agent/updates"
UPDATES_CUSTOM_NAMES = frozenset({"notification.new", "live.update", "live.ping"})
MAX_BODY_BYTES = 4 * 1024
MIN_KEY_BYTES = 32
SEAL_TRIES = 5
MAX_SEQ = 10 ** 30 - 1  # the feed's sequence bound: the largest value a cursor can hold (30 digits)
MAX_UNDECIDED_AUDITS = 20  # audit records one stream writes about items it gave up; all are counted and logged


@dataclass
class UpdatesConfig:
    feed: NotificationFeed
    surface_roles: object  # tenant_id -> {surface: roles it is open to}, asked each time, since role ids are the tenant's
    # own (`rights.FeedRights.surface_roles`); a surface not listed is never served
    cursor_key: bytes  # server secret (at least 32 bytes) binding cursors to tenant, subject, surfaces and roles
    authorize: object = None  # REQUIRED record and field gate: (principal, notification) -> frozenset of param names the
    # principal may see, or None to deny. Called per item with the roles in force now. Without it the endpoint is off.
    product_domain: str = ""  # REQUIRED: a company's address is <company>.<product_domain>, and no other host is looked
    # up. Lower case, no dot before or after it, no port. Without it the endpoint is off.
    cursor_ttl_seconds: int = 86400  # a cursor older than this is refused; the client retries with no cursor
    now: object = time.time  # wall clock for cursor issue times (injectable for tests)
    max_streams_per_subject: int = 3
    max_streams_per_tenant: int = 10  # one tenant (any number of its users) holds at most this many slots
    max_streams_total: int = 30  # per process; the real limit is workers x this. An open stream holds a slot, not a
    # thread: its steps run on the shared `step_workers` pool (`steps.py`)
    initial_backlog: int = 20  # with no cursor, at most this many of the newest items are replayed
    max_drain_reads: int = 20  # reads allowed to reach the head of the feed when there is no cursor
    poll_seconds: float = 2.0
    max_polls: int = 150
    deadline_seconds: float = 300.0
    batch: int = 50
    max_events: int = 500
    step_workers: int = 16  # threads that run the steps of async streams; separate from the pool the chat stream uses
    max_steps_per_tenant: int = 4  # of them one company uses at the same moment, and never all; its further steps wait in
    # a line of their own. So only four companies with slow services at the same moment hold every thread
    max_connects_per_tenant: int = 10  # requests to open a stream that are being answered at the same moment, on threads
    max_connects_total: int = 40  # of their own (`connects.py`): all streams of a company can come back at once, and
    # one company never takes every place
    call_seconds: float = 2.0  # the longest wait for one answer of the verifier, the authorizer or the audit store
    feed_seconds: float = 5.0  # the same for one read of the feed; above the feed's own `read_seconds`
    page_seconds: float = 5.0  # a page that takes longer to check is continued on the next poll
    alive_seconds: float = 10.0  # with no bytes for so long while a step waits in its company's line or for a service, a
    # comment line goes out. The web client gives a stream up after 30 s of silence (`ssePort.ts`)
    undecided_tries: int = 15  # polls that ask about an item nobody could decide, before it is given up. The count goes
    # on when a client reconnects and ends with a decision (`tries.py`); undecided items directly behind a given-up one
    # get one poll each
    on_alert: object = None  # (name, caller_tenant_id) -> None, for the alerting system; never given foreign ids. It
    # runs on a thread of its own and is limited in number (`alerts.py`)
    tenant_mismatch_count: int = 0  # per process, every foreign-tenant item a feed returned (the audit dedupes)
    authorize_failed_count: int = 0  # per process, every `authorize` call that raised (a plain denial is not counted)
    call_refused_count: int = 0  # per process, every call that got no answer in time or was refused at a cap
    given_up_count: int = 0  # per process and stream, every item given up undecided
    connect_refused_count: int = 0  # per process, every connect refused at its company's share or at the total
    _open: dict = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        self._alerts = Alerts(self.on_alert)
        # what a connect asks has limits of its own: anybody can send one, and whatever hangs there takes no place of an
        # open stream. A place for every thread that may ask
        self._calls, self._connecting = BoundedCalls(self.step_workers), BoundedCalls(self.max_connects_per_tenant)
        self.connects = Connects(self.max_connects_per_tenant, self.max_connects_total)
        self.steps, self._tries = Steps(self.max_steps_per_tenant, self.step_workers), Tries()
        self._own_tries = Tries(companies=1024)  # the same count for one person of a company, over the own connections

    def acquire(self, key) -> bool:
        """key is (tenant, subject). Fail closed on any of three caps: subject, tenant, whole process."""
        with self._lock:
            tenant_open = sum(n for (t, _), n in self._open.items() if t == key[0])
            if (self._open.get(key, 0) >= self.max_streams_per_subject or tenant_open >= self.max_streams_per_tenant
                    or sum(self._open.values()) >= self.max_streams_total):
                return False
            self._open[key] = self._open.get(key, 0) + 1
            return True

    def executor(self, tenant_id: str) -> Share:
        return Share(self.steps, tenant_id)

    def tenant_mismatch(self, tenant_id: str) -> None:
        """A feed handed this caller another tenant's item: a fault that must page someone, not only be dropped."""
        with self._lock:
            self.tenant_mismatch_count += 1
        log.error("agui alert name=tenant_mismatch tenant=%s", tenant_id)
        self._alerts.send("tenant_mismatch", tenant_id)

    def authorize_failed(self, tenant_id: str, error: Exception) -> None:
        """The authorizer raised or did not answer: nothing is shown, and an outage must not look like denials.
        Only the error's type is logged; its text may name a record."""
        with self._lock:
            self.authorize_failed_count += 1
        log.error("agui alert name=authorize_failed tenant=%s error=%s", tenant_id, type(error).__name__)
        self._alerts.send("authorize_failed", tenant_id)

    def given_up(self, tenant_id: str) -> None:
        """An item stayed undecided for every try and is now passed over: somebody may have missed a notice."""
        with self._lock:
            self.given_up_count += 1
        log.error("agui alert name=item_given_up tenant=%s", tenant_id)
        self._alerts.send("item_given_up", tenant_id)

    def checks_not_recorded(self, tenant_id: str, person: str, screens, minute: int, count: int, error) -> None:
        """The number of a stream's repeated identity checks may be missing from the audit log: all of it is in this
        line. The hook is told the company only."""
        log.error("agui alert name=checks_not_recorded tenant=%s person=%s screens=%s minute=%s count=%s error=%s",
                  tenant_id, person, ",".join(screens), minute, count, type(error).__name__)
        self._alerts.send("checks_not_recorded", tenant_id)

    def connect_refused(self, host: str) -> None:
        """No place for a connect. Nobody has signed in yet, so the hook is given no name, as in `look_up`."""
        with self._lock:
            self.connect_refused_count += 1
        log.error("agui alert name=connect_refused host=%s", host)
        self._alerts.send("connect_refused", "")

    def ask(self, kind: str, tenant_id: str, seconds: float, fn, *args, calls: BoundedCalls | None = None):
        """An outside call under a time limit (`calls.py`). `CallRefused` is no answer: nothing may be shown on it."""
        try:
            return (calls or self._calls).run((tenant_id, kind), seconds, fn, *args)
        except CallRefused:
            with self._lock:
                self.call_refused_count += 1
            log.error("agui alert name=call_refused tenant=%s kind=%s", tenant_id, kind)
            self._alerts.send("call_refused", tenant_id)
            raise

    def look_up(self, resolve_tenant, host: str):
        """The tenant of a host. The hook is given no name: the host is whatever a stranger typed, and one alert per
        invented name would use up the alerts of everybody."""
        try:
            return self._connecting.run((host, "tenant"), self.call_seconds, resolve_tenant, host)
        except CallRefused:
            with self._lock:
                self.call_refused_count += 1
            log.error("agui alert name=lookup_refused host=%s", host)
            self._alerts.send("lookup_refused", "")
            raise

    def release(self, key) -> None:
        with self._lock:
            n = self._open.get(key, 0) - 1
            if n > 0:
                self._open[key] = n
            else:
                self._open.pop(key, None)


class _TimedVerifier:
    def __init__(self, cfg, verifier, calls):
        self._cfg, self._verifier, self._calls = cfg, verifier, calls
        # both or neither: a yes that is not recorded by itself must be counted
        self.counts = all(callable(getattr(verifier, name, None)) for name in ("verify_again", "record_count"))

    def verify(self, token: str, tenant_id: str):
        return self._cfg.ask("verify", tenant_id, self._cfg.call_seconds, self._verifier.verify, token, tenant_id,
                             calls=self._calls)

    def verify_again(self, token: str, tenant_id: str):
        again = self._verifier.verify_again if self.counts else self._verifier.verify
        return self._cfg.ask("verify", tenant_id, self._cfg.call_seconds, again, token, tenant_id, calls=self._calls)

    def record_count(self, p, *args) -> None:
        if self.counts:
            self._cfg.ask("count", p.tenant_id, self._cfg.call_seconds, self._verifier.record_count, p, *args,
                          calls=self._calls)


class _Checks:
    """The repeated identity checks of one stream that said yes, in one audit record per person, screen and minute
    (ADR-0097 item 11). A number that cannot be written ends the stream, as a check that cannot be recorded does."""

    def __init__(self, cfg, verifier, p, screens):
        self._cfg, self._verifier, self._p, self._screens = cfg, verifier, p, sorted(screens)
        self._minute = self._count = 0

    def add(self) -> None:
        minute, before = int(self._cfg.now()) // 60 * 60, (self._minute, self._count)
        if minute == self._minute:
            self._count += 1
            return
        self._minute, self._count = minute, 1
        self._write(*before)

    def close(self) -> None:
        try:
            self._write(self._minute, self._count)
        except Exception:  # logged and alerted; the stream is over already
            pass

    def _write(self, minute: int, count: int) -> None:
        if not count:
            return
        try:
            self._verifier.record_count(self._p, self._screens, minute, count)
        except Exception as exc:
            self._cfg.checks_not_recorded(self._p.tenant_id, self._p.subject, self._screens, minute, count, exc)
            raise


class _TimedAuditor:
    """The auditor never raises, and a write that takes too long is counted and left behind: it cannot hold a stream."""

    def __init__(self, cfg, auditor, calls):
        self._cfg, self._auditor, self._calls = cfg, auditor, calls

    def _write(self, tenant_id, write, *args) -> bool:
        try:
            return self._cfg.ask("audit", tenant_id, self._cfg.call_seconds, write, *args, calls=self._calls)
        except CallRefused:
            return False

    def denied(self, tenant_id, reason_code) -> bool:
        return self._write(tenant_id, self._auditor.denied, tenant_id, reason_code)

    def run_event(self, p, *args) -> bool:
        return self._write(p.tenant_id, self._auditor.run_event, p, *args)


LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


def _domain_ok(domain) -> bool:
    return isinstance(domain, str) and bool(re.fullmatch(rf"{LABEL}(?:\.{LABEL})*", domain))


def _served(domain: str, host) -> str | None:
    """The one spelling of a company's address, or None for a host we do not serve. Case, one dot at the end and a port
    make no difference. Other than ASCII is refused first: some of those letters turn into ASCII in lower case."""
    text = host.lower() if isinstance(host, str) and host.isascii() else ""
    found = re.fullmatch(rf"({LABEL}\.{re.escape(domain)})\.?(?::[0-9]{{1,5}})?", text)
    return found[1] if found else None


def _timed(cfg, deps: Dependencies, calls: BoundedCalls) -> Dependencies:
    """The same dependencies with a time limit on every call made to them, counted in `calls`."""
    def tenant_of(host):
        name = _served(cfg.product_domain, host)
        return cfg.look_up(deps.resolve_tenant, name) if name else None
    return replace(deps, verifier=_TimedVerifier(cfg, deps.verifier, calls),
                   auditor=_TimedAuditor(cfg, deps.auditor, calls), resolve_tenant=tenant_of)


def _binding(p, surfaces) -> list:
    # The roles are sealed in: a role change makes every older cursor invalid, so a newly granted role never
    # replays history an old cursor would have skipped.
    return [p.subject, sorted(surfaces), sorted(map(str, p.role_ids))]


def _sign(cfg, p, surfaces, seq: int) -> str:
    """A token is random text and now and then spells a word the wire gate refuses, which would silently drop its
    frame: seal again (fresh nonce). Bounded; the gate still has the last word."""
    for _ in range(SEAL_TRIES):
        token = cursors.seal(cfg.cursor_key, p.tenant_id, _binding(p, surfaces), seq, int(cfg.now()))
        if not ev.ENGINE_MARKERS.search(token):
            break
    return token


def _parse(body: bytes):
    if not isinstance(body, (bytes, bytearray)) or len(body) > MAX_BODY_BYTES:
        raise InputRejected(413)
    try:
        data = json.loads(body.decode("utf-8") or "{}")
    except (ValueError, RecursionError):
        raise InputRejected(400)
    if not isinstance(data, dict) or set(data) - {"surfaces", "cursor"}:
        raise InputRejected(400)
    s = data.get("surfaces")
    if not isinstance(s, list) or not s or len(s) > len(SURFACES) or not all(x in SURFACES for x in s):
        raise InputRejected(400)
    cursor = data.get("cursor")
    if cursor is not None and not (isinstance(cursor, str) and cursors.PATTERN.match(cursor)):
        raise InputRejected(400)
    return tuple(dict.fromkeys(s)), cursor


def _screens(cfg, tenant_id: str, calls: BoundedCalls | None = None) -> dict:
    return cfg.ask("surfaces", tenant_id, cfg.call_seconds, cfg.surface_roles, tenant_id, calls=calls)


def _permitted(screens: dict, principal, surfaces) -> tuple:
    return tuple(s for s in surfaces if set(principal.role_ids) & set(screens.get(s, ())))


def _valid_seq(x, least: int = 1) -> bool:
    """ADR-0097 item 5: a sequence is an int from 1 to MAX_SEQ; anything else is dropped as `bad_sequence`. A position
    may also be 0 (`least`)."""
    return isinstance(x, int) and not isinstance(x, bool) and least <= x <= MAX_SEQ


UNDECIDED, NOT_ASKED = object(), object()


def _fields(cfg, principal, n):
    """The record and field grant in force now: a frozenset of param names, None to deny, UNDECIDED when the authorizer
    raised or did not answer, or NOT_ASKED (`calls.NotAsked`). Only a set of names shows anything."""
    try:
        fields = cfg.ask("authorize", principal.tenant_id, cfg.call_seconds, cfg.authorize, principal, n)
    except Exception as exc:
        cfg.authorize_failed(principal.tenant_id, exc)
        return NOT_ASKED if isinstance(exc, NotAsked) else UNDECIDED
    if not isinstance(fields, (set, frozenset)) or not all(isinstance(f, str) for f in fields):
        return None
    return frozenset(fields)


def _audience_ok(n, p) -> bool:
    return p.subject in n.audience_subjects or bool(set(p.role_ids) & set(n.audience_roles))


def _listed(feed, *args) -> list:
    return list(feed.read(*args))  # a lazy feed does its work here, inside the time limit


def _count_foreign(cfg, tenant_id: str, batch) -> None:
    """Counted as read, so items later trimmed from a first backlog are counted too."""
    for n in batch:
        if isinstance(n, Notification) and n.tenant_id != tenant_id:
            cfg.tenant_mismatch(tenant_id)


def _busy() -> Response:
    payload = json.dumps({"error": {"code": "rate_limited", "message_key": "errors.rate_limited"}}).encode()
    return Response(429, (("content-type", "application/json"), ("retry-after", "5")), iter([payload]))


async def answer_updates_request(deps: Dependencies, answer, *, method: str, host: str) -> Response:
    """`answer()`, which is `handle_updates_request` with its arguments, off the event loop and in a place of the
    company's share. What is refused without asking anybody (method, route off, a host we do not serve) takes none."""
    cfg = getattr(deps, "updates", None)
    asks = cfg is not None and method.upper() == "POST" and _domain_ok(cfg.product_domain)
    company = _served(cfg.product_domain, host) if asks else None
    if company is None:
        return answer()
    res = await cfg.connects.answer(company, answer)
    if res is None:
        cfg.connect_refused(company)
        return _busy()
    return res


def handle_updates_request(deps: Dependencies, *, method: str, headers: dict, host: str, body: bytes,
                           sleep=time.sleep, clock=time.monotonic, max_polls: int | None = None,
                           max_events: int | None = None) -> Response:
    headers = {str(k).lower(): v for k, v in (headers or {}).items()}
    locale = _locale(headers)
    if method.upper() != "POST":
        return Response(405, (("allow", "POST"),), iter([b""]))
    cfg = getattr(deps, "updates", None)
    if (cfg is None or not cfg.cursor_key or len(cfg.cursor_key) < MIN_KEY_BYTES
            or not callable(getattr(cfg, "authorize", None)) or not callable(cfg.surface_roles)
            or not _domain_ok(cfg.product_domain)):
        return Response(404, (("content-type", "application/json"),), iter([b'{"error":{"code":"not_found"}}']))
    streaming, deps = _timed(cfg, deps, cfg._calls), _timed(cfg, deps, cfg._connecting)
    try:
        principal = authenticate(deps, headers, host)
        surfaces, cursor = _parse(body)
        allowed = _permitted(_screens(cfg, principal.tenant_id, cfg._connecting), principal, surfaces)
        if not allowed:
            deps.auditor.denied(principal.tenant_id, "surface_not_permitted")
            raise AuthFailure(403)
        start = None  # no position yet. 0 is one: nothing was there, or the very first item still waits
        if cursor:
            opened = cursors.unseal(cfg.cursor_key, principal.tenant_id, _binding(principal, allowed), cursor)
            if opened is None:
                raise InputRejected(400)
            start, issued = opened
            age = int(cfg.now()) - issued
            if age > cfg.cursor_ttl_seconds or age < -60:
                raise InputRejected(400)
    except (AuthFailure, InputRejected) as exc:
        return _json_error(exc, locale)
    except Exception as exc:  # fail closed
        return _json_error(exc, locale)
    key = (principal.tenant_id, principal.subject)
    if not cfg.acquire(key):
        return _busy()
    gen = _stream(streaming, cfg, principal, allowed, start, locale, headers, clock,
                  max_polls if max_polls is not None else cfg.max_polls,
                  max_events if max_events is not None else cfg.max_events)
    return Response(200, SSE_HEADERS, UpdatesStream(gen, lambda: cfg.release(key), sleep,
                                                    lambda: cfg.executor(principal.tenant_id), cfg.alive_seconds))


def _frame(out):
    f = ev.sanitize(out, UPDATES_CUSTOM_NAMES)
    return ev.sse_frame(f) if f else None


def _stream(deps, cfg, p, surfaces, seq, locale, headers, clock, max_polls, max_events):
    run_id = uuid.uuid4().hex
    deps.auditor.run_event(p, run_id, "started")
    yield ev.sse_frame(ev.run_started(f"updates_{run_id}", run_id))
    deadline, sent, denied = clock() + cfg.deadline_seconds, 0, set()
    requested, person = frozenset(surfaces), (p.tenant_id, p.subject)
    checks = _Checks(cfg, deps.verifier, p, requested)
    held_item, tries, in_run, given_up = None, None, False, 0  # the item this stream waits at and the polls that asked
    # about it in vain; whether the item before was given up; how many were

    def read(call, *args):
        return cfg.ask("feed", p.tenant_id, cfg.feed_seconds, call, *args)

    def try_later(item: int, asked: bool) -> bool:
        """`item` could not be decided. True: stay before it and ask again on the next poll."""
        nonlocal held_item, tries
        if item != held_item:  # in a run the tries are used up but for one, else a long run would hold for hours
            held_item, tries = item, cfg.undecided_tries - 1 if in_run else None
        tries = max(counts.add(who, item, tries, asked, clock(), cfg.poll_seconds)
                    for counts, who in ((cfg._tries, p.tenant_id), (cfg._own_tries, person)))
        return not asked or tries < cfg.undecided_tries  # never given up on a question that was not put

    def decided(item: int, told: bool) -> None:
        """`item` is decided for this person: the count ends. For the company too when the authorizer said so (`told`), or
        when the item waited here."""
        cfg._own_tries.answered(person, item)
        if told or item == held_item:
            cfg._tries.answered(p.tenant_id, item)

    def current():
        """The identity and roles in force right now; a changed identity or a withdrawn surface ends the stream."""
        try:
            fresh = deps.verifier.verify_again(_bearer(headers), p.tenant_id)
        except CallRefused:  # not a sign-out: the stream ends as failed, and the client comes back with its cursor
            raise
        except RolesUnread:
            checks.add()
            raise AuthFailure(401)
        except Exception:
            raise AuthFailure(401)
        checks.add()
        if (fresh.tenant_id, fresh.subject, fresh.session_id) != (p.tenant_id, p.subject, p.session_id):
            raise AuthFailure(401)
        allowed = frozenset(_permitted(screens, fresh, requested))
        if not allowed:  # permission to every requested surface was withdrawn: end, do not idle on a slot
            deps.auditor.denied(p.tenant_id, "surface_not_permitted")
            raise AuthFailure(403)
        return fresh, allowed

    try:
        for poll in range(max_polls):
            if clock() > deadline:
                break
            # once per poll: it changes only when a new Blueprint revision is applied, and the authorizer reads the
            # definitions again for every item. The person's roles are asked for in `current`, every time.
            screens = _screens(cfg, p.tenant_id)
            fresh, allowed = current()  # the roles in force now, not those from connect time
            emitted, scanned = False, 0
            read_page = getattr(cfg.feed, "read_page", None)  # a feed that skips events says how far it scanned
            if read_page is not None:
                page, scanned = read(read_page, fresh, sorted(allowed), None if seq is None else str(seq),
                                     cfg.initial_backlog if seq is None else cfg.batch)
                items = list(page)
                _count_foreign(cfg, p.tenant_id, items)
                if seq is None:
                    items = items[-cfg.initial_backlog:]
            elif seq is not None:
                items = read(_listed, cfg.feed, fresh, sorted(allowed), str(seq), cfg.batch)
                _count_foreign(cfg, p.tenant_id, items)
            else:  # no position yet: read to the head and keep only the newest few, whatever the feed's cursor=None means
                items, at = [], None
                for _ in range(cfg.max_drain_reads):
                    batch = read(_listed, cfg.feed, fresh, sorted(allowed), at, cfg.batch)
                    if not batch:
                        break
                    _count_foreign(cfg, p.tenant_id, batch)
                    items = (items + batch)[-cfg.initial_backlog:]
                    valid = [x for x in (getattr(b, "seq", None) for b in batch) if _valid_seq(x)]
                    if not valid:  # the position only moves over validated sequences; bad ones are dropped below
                        if len(batch) < cfg.batch:
                            break
                        if "bad_sequence" not in denied:  # audit the bad sequences before failing closed
                            denied.add("bad_sequence")
                            deps.auditor.denied(p.tenant_id, "bad_sequence")
                        raise DomainFailure("limit")  # a full batch with no valid position: the head cannot be reached
                    last = valid[-1]
                    if at is not None and last <= int(at):
                        raise DomainFailure("limit")
                    at = str(last)
                    if len(batch) < cfg.batch:
                        break
                else:
                    raise DomainFailure("limit")  # the head was not reached: fail closed, replay nothing
            if seq is None:  # from here on there is a position, also when the first item has to wait: reading the newest
                # few again would push it out as soon as newer ones arrive
                at = next((n.seq - 1 for n in items if _valid_seq(getattr(n, "seq", None))), scanned)
                seq = at if _valid_seq(at, 0) else None
            if held_item is not None and seq < held_item:  # it waits; if this page goes past it, it is for nobody here
                past = next((n.seq - 1 for n in items if _valid_seq(getattr(n, "seq", None))), scanned)
                if _valid_seq(past) and past >= held_item:
                    decided(held_item, False)
            first, began, held = seq, clock(), False
            for n in items:
                if clock() - began > cfg.page_seconds:  # the rest waits: the heartbeat below saves how far this got
                    held = True
                    break
                nseq = getattr(n, "seq", None)
                if not _valid_seq(nseq):
                    if "bad_sequence" not in denied:  # skip it: ending the stream would repeat on every reconnect
                        denied.add("bad_sequence")
                        deps.auditor.denied(p.tenant_id, "bad_sequence")
                    continue
                if nseq <= seq:
                    raise DomainFailure("limit")  # a feed that goes backwards is a fault, not data
                before, seq = seq, nseq  # past dropped items too (no stall); the heartbeat signs this, so no resume retries them
                fresh, allowed = current()  # re-verified per item: a revocation mid-batch stops the rest of it
                asked, told = getattr(n, "asked", True), False
                try:  # one item that cannot be checked or framed is dropped, never allowed to end the stream
                    reason, value = ("undecided", None) if isinstance(n, Unresolved) else check(n, p.tenant_id, allowed)
                    if reason == "ok" and not _audience_ok(n, fresh):
                        reason = "audience_mismatch"
                    if reason == "ok":  # current record and field authorization, per principal, not just per role
                        fields = _fields(cfg, fresh, n)
                        if fields is UNDECIDED or fields is NOT_ASKED:
                            reason, asked = "undecided", fields is UNDECIDED
                        else:
                            in_run, told = False, True  # an answer: the next item without one gets all its tries
                            if fields is None:
                                reason = "record_not_authorized"
                            else:
                                value["params"] = {k: v for k, v in value["params"].items() if k in fields}
                    frames = None
                    if reason == "ok":
                        cur = _sign(cfg, fresh, sorted(allowed), nseq)
                        msg = message_for(value["titleKey"], locale, value["params"])
                        note = ev.custom("notification.new", dict(value, message=msg, cursor=cur))
                        live = ev.custom("live.update", {"surface": value["surface"], "change": value["change"],
                                                         "refType": value["refType"], "refId": value["refId"],
                                                         "cursor": cur})
                        frames = [_frame(note), _frame(live)]
                        if None in frames:  # the wire gate refused it (an engine word): say so once, not silently
                            reason = "engine_marker"
                except Exception:
                    reason, frames = "malformed", None
                if reason not in ("ok", "undecided"):
                    decided(nseq, told)
                item_sent = 0
                for f in frames if reason == "ok" else ():
                    # before every frame, the first included: the record grant again, and last the identity. The grant
                    # takes time; roles or a session withdrawn meanwhile end the stream, and a grant that was revoked
                    # or narrowed stops the rest of this item
                    now_fields = _fields(cfg, fresh, n)
                    unsure = now_fields is UNDECIDED or now_fields is NOT_ASKED
                    if not unsure:  # here and not after the frames: the stream can end at each of them, or at the next line
                        decided(nseq, True)
                    again, now_allowed = current()
                    if now_allowed != allowed or set(map(str, again.role_ids)) != set(map(str, fresh.role_ids)):
                        raise AuthFailure(401)
                    if unsure or now_fields is None or not fields <= now_fields:
                        # an item shown in part is not asked about again: its first frame carried the cursor past it
                        reason = "undecided" if unsure and not item_sent else "record_not_authorized"
                        asked = now_fields is not NOT_ASKED
                        break
                    yield f
                    sent += 1
                    item_sent += 1
                if reason == "undecided":
                    held = True  # what is behind it waits for the next poll: one question a poll while a service is down
                    if try_later(nseq, asked):  # neither shown nor passed over: this item waits too
                        seq = before
                        break
                    in_run, given_up = True, given_up + 1
                    cfg.given_up(p.tenant_id)
                    if given_up <= MAX_UNDECIDED_AUDITS:
                        deps.auditor.denied(p.tenant_id, reason)
                    break
                if reason != "ok" and reason not in denied:  # once per reason per stream, own tenant, no foreign ids
                    denied.add(reason)
                    deps.auditor.denied(p.tenant_id, reason)
                if not item_sent:  # nothing of this item was shown; the position still moves past it
                    continue
                emitted = True  # the first frame already carried this position's cursor
                if sent >= max_events:
                    break
            if sent >= max_events:
                break
            if not held and _valid_seq(scanned) and scanned > seq:
                seq = scanned
            if items and seq == first and not held:  # every item had a bad seq: reading on would see the same batch forever
                raise DomainFailure("limit")
            in_run = in_run and held  # a poll that ran into nothing undecided ends the run
            if not emitted and seq is not None:
                # the heartbeat carries the scanned position (sealed, so the client cannot read it), so a reconnect
                # resumes past what this connection already scanned instead of re-reading it (ADR-0097 item 4)
                f = _frame(ev.custom("live.ping", {"cursor": _sign(cfg, fresh, sorted(allowed), seq)}))
                if f:
                    yield f
            if poll < max_polls - 1:
                yield Pause(cfg.poll_seconds)
    except GeneratorExit:
        raise
    except Exception as exc:
        yield _error_frame(exc, locale, p, run_id, deps)
        return
    finally:
        checks.close()
    deps.auditor.run_event(p, run_id, "completed")
    yield ev.sse_frame(ev.run_finished(f"updates_{run_id}", run_id))
