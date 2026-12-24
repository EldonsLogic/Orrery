"""One count for all servers: a rate limiter over a shared counter store (SEC-009, Q-562).
Design: docs/security/chat-rate-limits.md section 7.

While the store answers, it decides and every server sees the same count. When it does not answer in time, or its
answer cannot be true, this server decides alone with its share: every limit divided by the number of servers,
rounded down, so all shares together stay within the limit. Hits admitted alone are owed to the store and handed
over when it is back. A refusal the store gave holds until the time it named, so a flood of refused calls stays off
the store, and one tenant can hold only a few of the calls in flight. Callers see `RateLimiter.admit` and its refusals
unchanged. A host supplies the `CounterStore`; `valkeystore.py` is the one for Valkey (ADR-0156)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

from .ratelimit import DEFAULT_RULES, MAX_CLOCK_S, MAX_LIMIT, SWEEP_EVERY, RateLimited, RateLimiter, _num

log = logging.getLogger("ratelimit")
STORE_WAIT_S = 0.25            # the longest one call waits for the store (proposed, not measured)
MAX_STORE_WAIT_S = 5.0
SYNC_EVERY_S = 1.0             # how often owed hits are offered to the store until it has them
STORE_WORKERS = 8              # store calls in flight per server; a store that hangs can hold no more threads
TENANT_WORKERS = 2             # of them for one tenant, so that it leaves the others a way to the store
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
        self.hits = {h: t for h, t in self.hits.items() if t > now - self.window_s}
        self.owed.intersection_update(self.hits)


@dataclass(frozen=True)
class _Answer:
    reply: StoreReply | None = None   # None: nothing to use, this server decides
    asked: float = 0.0
    owed: tuple = ()
    busy: bool = False                # there was no slot to ask with


class _Slots:
    """`STORE_WORKERS` store calls at once, at most `TENANT_WORKERS` of them for one tenant. A free slot goes to the
    waiting tenant that was served longest ago, so no number of busy tenants can keep another one out."""

    def __init__(self):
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
    """`servers` is the most servers that can run at once, a deploy with old and new ones side by side included: too
    high a number makes the shares smaller, too low a number lets them add up to more than the limit. It cannot be
    more than the smallest limit, or a share would be nothing. `key_secret` (32 bytes or more, the same on every
    server, used for nothing else) hides tenant and user in the keys. A wrong setup is logged at once and refuses every
    call with `policy_missing`, so it is found on the first day and not in the first outage."""

    def __init__(self, clock, store: CounterStore, servers: int, key_secret: bytes, rules=DEFAULT_RULES,
                 wait_s: float = STORE_WAIT_S, sweep_every: int = SWEEP_EVERY, sync_every_s: float = SYNC_EVERY_S):
        super().__init__(clock, rules, sweep_every)
        wrong = [name for name, right in (
            ("rules", self._valid),
            ("store", callable(getattr(store, "take", None))),
            ("servers", type(servers) is int and 1 <= servers
             and (not self._valid or servers <= min(r.limit for r in self.rules))),
            ("key_secret", isinstance(key_secret, bytes) and len(key_secret) >= MIN_SECRET_BYTES),
            ("wait_s", _num(wait_s) and 0 < wait_s <= MAX_STORE_WAIT_S),
            ("sync_every_s", _num(sync_every_s) and sync_every_s > 0)) if not right]
        if wrong:
            self._valid = False
            log.error("rate limit setup refused: %s", ", ".join(wrong))
        self.store, self.servers, self._secret = store, servers, key_secret
        self.wait_s, self.sync_every_s = wait_s, sync_every_s
        self._own: dict = {}               # key -> _Own
        self._whole_since = -math.inf      # this server's clock when the store's memory began, as last told
        self._logged = -math.inf
        self._timer = None
        self._slots = _Slots()
        self._pool = ThreadPoolExecutor(max_workers=STORE_WORKERS, thread_name_prefix="ratelimit")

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
                    o.full_until = answer.asked + wait
                raise RateLimited(f"{full[0][0].scope}_limit", max(1, math.ceil(full[0][2])))
        self._check_share(rules, own, now, 0.0 if reply is None else reply.memory_s, answer.busy)
        for o in own:
            o.hits[hit] = now
            if reply is None:
                o.owed.add(hit)
        if reply is None:
            self._plan_sync()
        self._calls += 1
        if self._calls % self.sweep_every == 0:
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
        end, tenant = time.monotonic() + self.wait_s, key.split(".")[0]
        if not self._slots.take(tenant, self.wait_s):
            return self._no_answer("busy")
        try:
            asked, owed, known = ready()
            future = self._pool.submit(self._call, tenant, windows, hit, owed)
        except RateLimited:
            self._slots.give(tenant)
            raise
        except Exception as exc:
            self._slots.give(tenant)
            return self._no_answer(type(exc).__name__)
        try:
            reply = future.result(timeout=max(0.0, end - time.monotonic()))
            if self._believable(reply, windows, known, asked):
                return _Answer(reply, asked, owed)
            return self._no_answer("bad_answer")
        except Exception as exc:
            return self._no_answer(exc.reason if isinstance(exc, StoreFault) else type(exc).__name__)

    def _no_answer(self, why: str) -> _Answer:
        with self._lock:
            if not 0 <= self._last - self._logged < LOG_EVERY_S:
                self._logged = self._last
                log.error("rate limit store not usable reason=%s servers=%d: this server counts alone", why,
                          self.servers)
        return _Answer(busy=why == "busy")

    def _call(self, tenant, windows, hit, owed):
        try:
            return self.store.take(windows, hit, owed, self.wait_s)
        except Exception:
            raise
        except BaseException as exc:  # an adapter that is cancelled or exits must not end the caller's thread
            raise RuntimeError(type(exc).__name__) from None
        finally:
            self._slots.give(tenant)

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
            if x.key in self._own:
                self._own[x.key].owed.discard(x.hit)

    def sync(self) -> bool:
        """Hand the store everything this server admitted alone, one key a call. False when it still does not
        answer. Runs by itself every `sync_every_s` while something is owed."""
        with self._lock:
            now, keys = self._now(), []
            for key, o in self._own.items():
                o.prune(now)
                if o.owed:
                    keys.append(Window(key, o.window_s, 0))
        for w in keys:
            answer = self._ask(w.key, (), "", lambda w=w: self._ready((), (w,)))
            if answer.reply is None:
                return False
            with self._lock:
                self._handed_over(answer.owed)
        return True

    def _plan_sync(self) -> None:
        """Start the timer unless one is waiting (the caller holds the lock)."""
        if self._timer is None:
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
            if any(o.owed for o in self._own.values()):
                self._plan_sync()

    # ---- clock and memory ------------------------------------------------------------------------------------
    def _rebase(self, now: float) -> None:
        self._whole_since = min(self._whole_since, now)
        for o in self._own.values():
            o.hits = {h: min(t, now) for h, t in o.hits.items()}
            o.full_until = 0.0  # ask again

    def _sweep(self, now: float) -> None:
        for key, o in list(self._own.items()):
            o.prune(now)
            if not o.hits and o.full_until <= now:
                del self._own[key]
