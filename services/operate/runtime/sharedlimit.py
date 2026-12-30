"""One count for all servers: a rate limiter over a shared counter store (SEC-009, Q-562).
Design: docs/security/chat-rate-limits.md section 7.

While the store answers, it decides and every server sees the same count. When it does not answer in time, or its
answer cannot be true, this server decides alone with its share: every limit divided by the number of servers,
rounded down, so all shares together stay within the limit. Hits admitted alone are owed to the store and handed
over when it is back. A refusal the store gave holds until the time it named, so a flood of refused calls stays off
the store, and one tenant can hold only a few of the calls in flight. A store that fails again and again is left alone
for a moment, so an outage does not hold up every call. Callers see `RateLimiter.admit` and its refusals unchanged. A
host supplies the `CounterStore`; `valkeystore.py` is the one for Valkey (ADR-0156)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import threading
import time
import weakref
from concurrent.futures import Future
from dataclasses import dataclass
from itertools import groupby
from typing import Protocol

from .ratelimit import DEFAULT_RULES, MAX_CLOCK_S, MAX_LIMIT, SWEEP_EVERY, RateLimited, RateLimiter, _num

log = logging.getLogger("ratelimit")
STORE_WAIT_S = 0.25            # the longest one call waits for the store (proposed, not measured)
MAX_STORE_WAIT_S = 5.0
SYNC_EVERY_S = 1.0             # how often owed hits are offered to the store until it has them
STORE_WORKERS = 8              # store calls in flight per server; a store that hangs can hold no more threads
TENANT_WORKERS = 2             # of them for one tenant, so that it leaves the others a way to the store
REST_AFTER = 3                 # so many failures in a row (calls side by side are one), and the store is left alone
REST_S = 1.0                   # for this long; then one call tries it (0: never left alone)
SYNC_HITS = 1000               # about how many owed hits one call hands over
SWEEP_KEYS = 256               # how many counters one call tidies, so that none holds the lock for all of them
MIN_SECRET_BYTES = 32
LOG_EVERY_S = 60


@dataclass(frozen=True)
class Window:
    key: str
    window_s: float
    limit: int


@dataclass(frozen=True)
class Owed:
    """A hit a server admitted while it could not reach the store."""
    key: str
    window_s: float
    hit: str
    age_s: float


@dataclass(frozen=True)
class StoreReply:
    recorded: bool    # the hit is counted in every window (False: in none)
    memory_s: float   # for how long the store has forgotten nothing: 0 after a restart, a failover or a restored copy
    counts: tuple     # per window (hits in it now, seconds until a place is free or 0.0 when there is one)


class StoreFault(Exception):
    """Why an adapter has no answer. `reason` is one fixed word for the log, never an address, a key or the server's own
    words. "busy": the call found no way to a store that may be fine."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class CounterStore(Protocol):
    def take(self, windows: tuple, hit: str, owed: tuple, timeout_s: float) -> StoreReply:
        """One atomic step for all servers, on the store's own clock:
        1. add each `Owed` hit at its age, unless its window is over;
        2. drop the hits that have left their window; a key with no hit left is gone;
        3. add `hit` to every window when each of them has a place free, else to none (no windows: `recorded` is True).
        A hit id the key already holds stays as it is and counts once. The adapter gives up after `timeout_s` itself.
        It never drops a live counter to save memory: a full store raises. A store that may have lost hits (restarted
        empty, failed over to a copy that was behind, restored from a backup) starts `memory_s` at 0 again.
        `tests/runtime/counter_store_contract.py` is this contract as tests, for any adapter."""


class _Own:
    """What this server admitted on one key, oldest first: hit id -> time on this server's clock."""
    __slots__ = ("window_s", "hits", "owed", "full_until")

    def __init__(self, window_s: float):
        self.window_s, self.hits, self.owed = window_s, {}, set()
        self.full_until = 0.0  # the store said: no place before this time

    def prune(self, now: float) -> None:
        over = []
        for hit, t in self.hits.items():
            if t > now - self.window_s:
                break
            over.append(hit)
        for hit in over:
            del self.hits[hit]
            self.owed.discard(hit)


@dataclass(frozen=True)
class _Answer:
    reply: StoreReply | None = None   # None: nothing to use, this server decides
    asked: float = 0.0
    owed: tuple = ()
    busy: bool = False                # there was no slot to ask with


_COPIED = weakref.WeakSet()  # the limiters and their slots: what `_after_fork` starts again


def _after_fork() -> None:
    """A forked process gets the locks, slots and timers as they were at that moment, but not the threads that would give
    them back. So it starts them again. The counts stay as they are: on the strict side."""
    for one in list(_COPIED):
        one._start()


if hasattr(os, "register_at_fork"):  # a system without `fork` does not have it
    os.register_at_fork(after_in_child=_after_fork)


class _Slots:
    """`STORE_WORKERS` store calls at once, at most `TENANT_WORKERS` of them for one tenant. A free slot goes to the
    waiting tenant that was served longest ago, so no number of busy tenants can keep another one out."""

    def __init__(self):
        self._start()
        _COPIED.add(self)

    def _start(self) -> None:
        self._changed, self._turn = threading.Condition(), 0
        self._used: dict = {}      # tenant digest -> calls in flight
        self._waiting: dict = {}   # tenant digest -> calls that wait, in the order the tenants came
        self._served: dict = {}    # tenant digest -> turn of its last slot, while it waits or has a call in flight

    def take(self, tenant: str, timeout: float) -> bool:
        with self._changed:
            self._waiting[tenant] = self._waiting.get(tenant, 0) + 1
            got = self._changed.wait_for(lambda: self._next() == tenant, timeout)
            self._waiting[tenant] -= 1
            if got:
                self._turn += 1
                self._used[tenant], self._served[tenant] = self._used.get(tenant, 0) + 1, self._turn
            self._tidy(tenant)
            return got

    def give(self, tenant: str) -> None:
        with self._changed:
            self._used[tenant] -= 1
            self._tidy(tenant)

    def _next(self):
        """The tenant the next slot is for, or None."""
        if sum(self._used.values()) >= STORE_WORKERS:
            return None
        ready = [t for t in self._waiting if self._used.get(t, 0) < TENANT_WORKERS]
        return min(ready, key=lambda t: self._served.get(t, 0), default=None)

    def _tidy(self, tenant: str) -> None:
        for calls in (self._used, self._waiting):
            if not calls.get(tenant):
                calls.pop(tenant, None)
        if tenant not in self._used and tenant not in self._waiting:
            self._served.pop(tenant, None)
        self._changed.notify_all()


class SharedRateLimiter(RateLimiter):
    """A server here is a process: a host that runs four of them counts as four. `servers` is the most that can run at
    once, a deploy with old and new ones side by side included: too high a number makes the shares smaller, too low a
    number lets them add up to more than the limit. It cannot be more than the smallest limit, or a share would be
    nothing. `key_secret` (32 bytes or more, the same on every server, used for nothing else) hides tenant and user in
    the keys; a server with another one counts apart, and no server can notice. A wrong setup is logged at once and
    refuses every call with `policy_missing`, so it is found on the first day and not in the first outage."""

    def __init__(self, clock, store: CounterStore, servers: int, key_secret: bytes, rules=DEFAULT_RULES,
                 wait_s: float = STORE_WAIT_S, sweep_every: int = SWEEP_EVERY, sync_every_s: float = SYNC_EVERY_S,
                 rest_s: float = REST_S):
        super().__init__(clock, rules, sweep_every)
        wrong = [name for name, right in (
            ("rules", self._valid),
            ("store", callable(getattr(store, "take", None))),
            ("servers", type(servers) is int and 1 <= servers
             and (not self._valid or servers <= min(r.limit for r in self.rules))),
            ("key_secret", isinstance(key_secret, bytes) and len(key_secret) >= MIN_SECRET_BYTES),
            ("wait_s", _num(wait_s) and 0 < wait_s <= MAX_STORE_WAIT_S),
            ("sync_every_s", _num(sync_every_s) and sync_every_s > 0),
            ("rest_s", _num(rest_s) and rest_s >= 0)) if not right]
        if wrong:
            self._valid = False
            log.error("rate limit setup refused: %s", ", ".join(wrong))
        self.store, self.servers, self._secret = store, servers, key_secret
        self.wait_s, self.sync_every_s, self.rest_s = wait_s, sync_every_s, rest_s
        self._own: dict = {}               # key -> _Own
        self._owing: set = set()           # the keys among them with hits owed to the store
        self._to_tidy: list = []           # the keys the sweep has still to look at
        self._whole_since = -math.inf      # this server's clock when the store's memory began, as last told
        self._logged = -math.inf
        self._closed, self._slots = False, _Slots()
        self._faults, self._rest_until = 0, 0.0  # failures in a row, see `_no_answer`; the store rests until this time
        self._judged = -math.inf           # when the last of them, or the last usable answer, came (`time.monotonic`)
        self._only = None                  # the tenant they all belong to (None: more than one)
        self._start()
        _COPIED.add(self)

    def _start(self) -> None:
        self._lock, self._timer = threading.Lock(), None

    def _key(self, rule, tenant_id: str, user_id: str) -> str:
        """`<tenant digest>.<counter digest>`: every key of one call starts with the same tenant digest, so a store
        spread over machines can keep one tenant's counters together."""
        def digest(*parts) -> str:
            return hmac.new(self._secret, json.dumps(parts).encode(), hashlib.sha256).hexdigest()[:32]
        user = user_id if rule.scope == "user" else ""
        return digest(tenant_id) + "." + digest(tenant_id, rule.kind, rule.scope, float(rule.window_s), user)

    # ---- one call --------------------------------------------------------------------------------------------
    def _admit(self, kind, tenant_id, user_id) -> None:
        rules = self._rules_for(kind, tenant_id, user_id)
        try:
            windows = tuple(Window(self._key(r, tenant_id, user_id), float(r.window_s), r.limit) for r in rules)
            hit = secrets.token_hex(8)
            self._ready(rules, windows)
            answer = self._ask(windows[0].key, windows, hit, lambda: self._ready(rules, windows))
            with self._lock:
                self._settle(rules, windows, hit, answer)
        except RateLimited:
            raise
        except Exception as exc:
            raise RateLimited("store_error") from exc

    def _ready(self, rules, windows) -> tuple:
        """What to send and to compare the answer with: (time, owed hits, own hits per window). Raises `RateLimited`
        when the answer is known already, so that call never reaches the store."""
        with self._lock:
            now = self._now()
            own = self._own_of(windows, now)
            self._check_full(rules, own, now)
            self._check_share(rules, own, now, now - self._whole_since)
            return now, self._owed(windows, own, now), [list(o.hits.values()) for o in own]

    def _settle(self, rules, windows, hit, answer) -> None:
        """Record the hit as this server's own or raise `RateLimited`. The caller holds the lock from the check to the
        record, so calls side by side cannot pass the share together, and a refused one takes no place."""
        now = self._now()
        own = self._own_of(windows, now)
        reply = answer.reply
        if reply is None:
            self._check_full(rules, own, now)  # another call may have learned it meanwhile
        else:
            self._whole_since = now - reply.memory_s
            self._handed_over(answer.owed)
            if not reply.recorded:
                full = [(r, o, wait) for r, o, (n, wait) in zip(rules, own, reply.counts) if n >= r.limit]
                for _, o, wait in full:
                    o.full_until = min(answer.asked, now) + wait  # one wrong reading must not last
                raise RateLimited(f"{full[0][0].scope}_limit", max(1, math.ceil(full[0][2])))
        self._check_share(rules, own, now, 0.0 if reply is None else reply.memory_s, answer.busy)
        for w, o in zip(windows, own):
            o.hits[hit] = now
            if reply is None:
                o.owed.add(hit)
                self._owing.add(w.key)
        if reply is None:
            self._plan_sync()
        self._calls += 1
        if self._calls % self.sweep_every == 0 and not self._to_tidy:
            self._to_tidy = list(self._own)
        self._sweep(now)

    @staticmethod
    def _check_full(rules, own, now) -> None:
        """The store's last refusal holds until the time it named: no place can come free before."""
        for r, o in zip(rules, own):
            if o.full_until > now:
                raise RateLimited(f"{r.scope}_limit", max(1, math.ceil(o.full_until - now)))

    def _check_share(self, rules, own, now, memory_s, busy=False) -> None:
        """This server's own limit, for every window the store's memory does not cover (all of them when it is out).
        `busy`: there was no way to a store that may be fine. Below the real limit that is a fault here, and the caller
        is not told to have been too fast."""
        for r, o in zip(rules, own):
            share = r.limit // self.servers
            if memory_s >= o.window_s or len(o.hits) < share:
                continue
            if busy and len(o.hits) < r.limit:
                raise RateLimited("store_error")
            until = list(o.hits.values())[-share] + o.window_s
            raise RateLimited(f"{r.scope}_limit", max(1, math.ceil(until - now)))

    def _own_of(self, windows, now) -> list:
        out = []
        for w in windows:
            o = self._own.setdefault(w.key, _Own(w.window_s))
            o.prune(now)
            out.append(o)
        return out

    # ---- the store -------------------------------------------------------------------------------------------
    def _ask(self, key, windows, hit, ready) -> _Answer:
        """Ask the store for the tenant of `key`, with what `ready` returns once there is a slot. Returns within
        `wait_s`, whatever the store does; the lock is never held while waiting."""
        began, tenant = time.monotonic(), key.split(".")[0]
        if self._leave_alone(began, tenant):
            return _Answer()
        if not self._slots.take(tenant, self.wait_s):
            return self._no_answer("busy", began, tenant)
        try:
            asked, owed, known = ready()
            if self._closed:  # since this call began to wait for its slot
                self._slots.give(tenant)
                return _Answer()
            future = Future()  # a daemon thread: a store that hangs does not keep the process from ending
            threading.Thread(target=self._call, args=(future, tenant, windows, hit, owed, known, asked),
                             daemon=True).start()
        except RateLimited:
            self._slots.give(tenant)
            raise
        except Exception as exc:
            self._slots.give(tenant)
            return self._no_answer(type(exc).__name__, began, tenant)
        try:
            return _Answer(future.result(timeout=max(0.0, began + self.wait_s - time.monotonic())), asked, owed)
        except Exception as exc:
            return self._no_answer(exc.reason if isinstance(exc, StoreFault) else type(exc).__name__, began, tenant)

    def _leave_alone(self, now: float, tenant: str) -> bool:
        """True while the store rests. When that time is over, the first call tries it; the others go on without it
        until that one has an answer. When all failures are of one tenant, they may say nothing about the store: then
        the first call of another tenant need not wait for that time."""
        with self._lock:
            if self._closed:
                return True
            if self._faults < REST_AFTER:
                return False
            if now < self._rest_until and self._only in (None, tenant):
                return True
            self._rest_until = now + self.rest_s
            if self._only != tenant:
                self._only = None
            return False

    def _no_answer(self, why: str, began: float, tenant: str) -> _Answer:
        """It is a failure of the store when nobody got a usable answer since this call began. It adds to the row only
        when it began after the one before had ended: calls side by side, those that wait for a slot or get one late
        included, are one failure, however many they are."""
        with self._lock:
            if self._judged <= began:
                self._only = tenant if self._faults == 0 or self._only == tenant else None
                self._faults, self._judged = self._faults + 1, time.monotonic()
                self._rest_until = self._judged + self.rest_s
            if not 0 <= self._last - self._logged < LOG_EVERY_S:
                self._logged = self._last
                log.error("rate limit store not usable reason=%s servers=%d: this server counts alone", why,
                          self.servers)
        return _Answer(busy=why == "busy")

    def _call(self, future, tenant, windows, hit, owed, known, asked) -> None:
        began, reply, fault = time.monotonic(), None, None
        try:
            reply = self.store.take(windows, hit, owed, self.wait_s)
            if not self._believable(reply, windows, known, asked):  # judged here: a lie does not end a row of faults
                fault = StoreFault("bad_answer")
        except Exception as exc:
            fault = exc
        except BaseException as exc:  # an adapter that is cancelled or exits must not end the caller's thread
            fault = RuntimeError(type(exc).__name__)
        now = time.monotonic()
        if fault is None and now - began <= self.wait_s:
            with self._lock:
                self._judged, self._faults = now, 0
        self._slots.give(tenant)
        future.set_exception(fault) if fault else future.set_result(reply)

    def _believable(self, reply, windows, known, asked) -> bool:
        """An answer that cannot be true is no answer: wrong types, numbers out of range, a verdict its own counts
        contradict, or fewer hits than this server itself put there."""
        if not (type(reply) is StoreReply and type(reply.recorded) is bool and _num(reply.memory_s)
                and 0 <= reply.memory_s <= MAX_CLOCK_S and type(reply.counts) is tuple
                and len(reply.counts) == len(windows)):
            return False
        full = False
        for w, times, (n, wait) in zip(windows, known, reply.counts):
            # Hits about to leave the window may be gone there already. Both calls can have waited, and 1 % is for
            # clocks of unequal speed.
            since = asked - min(w.window_s, reply.memory_s) + 2 * self.wait_s + w.window_s / 100
            least = sum(t > since for t in times) + reply.recorded
            if not (type(n) is int and _num(wait) and least <= n <= 2 * MAX_LIMIT):
                return False
            if reply.recorded:
                if n > w.limit:
                    return False
            elif n >= w.limit:
                if not 0 < wait <= w.window_s + 0.01:
                    return False
                full = True
        return reply.recorded or full

    # ---- after an outage -------------------------------------------------------------------------------------
    @staticmethod
    def _owed(windows, own, now) -> tuple:
        return tuple(Owed(w.key, w.window_s, h, now - o.hits[h]) for w, o in zip(windows, own) for h in o.owed)

    def _handed_over(self, owed) -> None:
        for x in owed:
            o = self._own.get(x.key)
            if o is not None:
                o.owed.discard(x.hit)
            if o is None or not o.owed:
                self._owing.discard(x.key)

    def sync(self) -> bool:
        """Hand the store what this server admitted alone, one call for each tenant. A tenant without an answer is
        passed over; when nobody gets a usable one the store rests, and the others are passed over at once. False while
        something is still owed. Runs by itself every `sync_every_s` until nothing is owed."""
        with self._lock:
            keys = list(self._owing)
        for _, of_tenant in groupby(sorted(keys), lambda key: key.split(".")[0]):
            mine = tuple(of_tenant)
            answer = self._ask(mine[0], (), "", lambda mine=mine: self._still_owed(mine))
            if answer.reply is not None:
                with self._lock:
                    self._handed_over(answer.owed)
        with self._lock:
            return not self._owing

    def _still_owed(self, keys) -> tuple:
        """What `_ready` returns, for a hand-over: as many of these keys as one call takes."""
        with self._lock:
            now, owed = self._now(), []
            for key in keys:
                o = self._own.get(key)
                if o is not None:
                    o.prune(now)
                    owed += [Owed(key, o.window_s, hit, now - o.hits[hit]) for hit in o.owed]
                if o is None or not o.owed:
                    self._owing.discard(key)
                if len(owed) >= SYNC_HITS:
                    break
            return now, tuple(owed), []

    def close(self) -> None:
        """For a host that stops: the store is asked nothing more, so its adapter can be closed after this. A call that
        still comes, or waits for a slot, gets this server's share. A question that is on its way ends by itself."""
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()

    def _plan_sync(self) -> None:
        """Start the timer unless one is waiting (the caller holds the lock)."""
        if self._timer is None and not self._closed:
            self._timer = threading.Timer(self.sync_every_s, self._tick)
            self._timer.daemon = True
            self._timer.start()

    def _tick(self) -> None:
        try:
            self.sync()
        except Exception as exc:  # a broken clock: tried again next time
            log.error("rate limit store sync failed reason=%s", type(exc).__name__)
        with self._lock:
            self._timer = None
            if self._owing:
                self._plan_sync()

    # ---- clock and memory ------------------------------------------------------------------------------------
    def _rebase(self, now: float) -> None:
        self._whole_since = min(self._whole_since, now)
        for o in self._own.values():
            o.hits = {h: min(t, now) for h, t in o.hits.items()}
            o.full_until = 0.0  # ask again

    def _sweep(self, now: float) -> None:
        """Drop counters that hold nothing any more, a slice with each call."""
        for _ in range(min(SWEEP_KEYS, len(self._to_tidy))):
            key = self._to_tidy.pop()
            o = self._own.get(key)
            if o is None:
                continue
            o.prune(now)
            if not o.hits and o.full_until <= now:
                del self._own[key]
                self._owing.discard(key)
