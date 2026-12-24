"""One count for all servers: a rate limiter over a shared counter store (SEC-009, Q-562).
Design: docs/security/chat-rate-limits.md section 7.

While the store answers, it decides and every server sees the same count. When it does not answer in time, or its
answer cannot be true, this server decides alone with its share: every limit divided by the number of servers,
rounded down, so all shares together stay within the limit. Hits admitted alone are owed to the store and handed
over when it is back. Callers see `RateLimiter.admit` and its refusals unchanged. No cache product is chosen here: a
host supplies the `CounterStore`."""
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
MAX_SERVERS = 1000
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
    memory_s: float   # for how long the store has forgotten nothing; a store that restarts empty starts at 0
    counts: tuple     # per window (hits in it now, seconds until a place is free or 0.0 when there is one)


class CounterStore(Protocol):
    def take(self, windows: tuple, hit: str, owed: tuple, timeout_s: float) -> StoreReply:
        """One atomic step for all servers, on the store's own clock:
        1. add each `Owed` hit at its age, unless its window is over;
        2. drop the hits that have left their window; a key with no hit left is gone;
        3. add `hit` to every window when each of them has a place free, else to none (no windows: `recorded` is True).
        A hit id the key already holds stays as it is and counts once. The adapter gives up after `timeout_s` itself.
        It never drops a live counter to save memory: a full store raises."""


class _Own:
    """What this server admitted on one key, oldest first: hit id -> time on this server's clock."""
    __slots__ = ("window_s", "hits", "owed")

    def __init__(self, window_s: float):
        self.window_s, self.hits, self.owed = window_s, {}, set()

    def prune(self, now: float) -> None:
        self.hits = {h: t for h, t in self.hits.items() if t > now - self.window_s}
        self.owed.intersection_update(self.hits)


class SharedRateLimiter(RateLimiter):
    """`servers` is the most servers that can run at once, a deploy with old and new ones side by side included: too
    high a number makes the shares smaller, too low a number lets them add up to more than the limit. `key_secret`
    (32 bytes or more, the same on every server, used for nothing else) hides tenant and user in the keys. An unknown
    or wrong server count, secret, wait or store refuses every call with `policy_missing`, so it is found on the first
    call and not in the first outage."""

    def __init__(self, clock, store: CounterStore, servers: int, key_secret: bytes, rules=DEFAULT_RULES,
                 wait_s: float = STORE_WAIT_S, sweep_every: int = SWEEP_EVERY, sync_every_s: float = SYNC_EVERY_S):
        super().__init__(clock, rules, sweep_every)
        self._valid = (self._valid and callable(getattr(store, "take", None))
                       and type(servers) is int and 1 <= servers <= MAX_SERVERS
                       and isinstance(key_secret, bytes) and len(key_secret) >= MIN_SECRET_BYTES
                       and _num(wait_s) and 0 < wait_s <= MAX_STORE_WAIT_S and _num(sync_every_s) and sync_every_s > 0)
        self.store, self.servers, self._secret = store, servers, key_secret
        self.wait_s, self.sync_every_s = wait_s, sync_every_s
        self._own: dict = {}               # key -> _Own
        self._whole_since = -math.inf      # this server's clock when the store's memory began, as last told
        self._logged = -math.inf
        self._timer = None
        self._free = threading.BoundedSemaphore(STORE_WORKERS)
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
            with self._lock:
                asked = self._now()
                own = self._own_of(windows, asked)
                self._check_share(rules, own, asked, asked - self._whole_since)
                owed = self._owed(windows, own, asked)
                known = [list(o.hits.values()) for o in own]
            reply = self._ask(windows, hit, owed, known, asked)
            with self._lock:
                self._settle(rules, windows, hit, owed, reply)
        except RateLimited:
            raise
        except Exception as exc:
            raise RateLimited("store_error") from exc

    def _settle(self, rules, windows, hit, owed, reply) -> None:
        """Record the hit as this server's own or raise `RateLimited`. The caller holds the lock from the check to the
        record, so calls side by side cannot pass the share together, and a refused one takes no place."""
        now = self._now()
        own = self._own_of(windows, now)
        if reply is not None:
            self._whole_since = now - reply.memory_s
            self._handed_over(owed)
            if not reply.recorded:
                r, wait = next((r, wait) for r, (n, wait) in zip(rules, reply.counts) if n >= r.limit)
                raise RateLimited(f"{r.scope}_limit", max(1, math.ceil(wait)))
        self._check_share(rules, own, now, 0.0 if reply is None else reply.memory_s)
        for o in own:
            o.hits[hit] = now
            if reply is None:
                o.owed.add(hit)
        if reply is None:
            self._plan_sync()
        self._calls += 1
        if self._calls % self.sweep_every == 0:
            self._sweep(now)

    def _check_share(self, rules, own, now, memory_s) -> None:
        """This server's own limit, for every window the store's memory does not cover (all of them when it is out)."""
        for r, o in zip(rules, own):
            if memory_s >= o.window_s:
                continue
            share = r.limit // self.servers
            if share < 1:  # fewer places than servers: no server can have one
                raise RateLimited("store_error")
            if len(o.hits) >= share:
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
    def _ask(self, windows, hit, owed, known, asked):
        """The store's answer, or None when there is none to use. Returns within `wait_s`, whatever the store does;
        the lock is never held here."""
        end, why = time.monotonic() + self.wait_s, "busy"
        if self._free.acquire(timeout=self.wait_s):
            try:
                future = self._pool.submit(self._call, windows, hit, owed)
            except Exception as exc:
                self._free.release()
                why = type(exc).__name__
            else:
                try:
                    reply = future.result(timeout=max(0.0, end - time.monotonic()))
                    if self._believable(reply, windows, known, asked):
                        return reply
                    why = "bad_answer"
                except Exception as exc:
                    why = type(exc).__name__
        with self._lock:
            if not 0 <= self._last - self._logged < LOG_EVERY_S:
                self._logged = self._last
                log.error("rate limit store not usable reason=%s servers=%d: this server counts alone", why,
                          self.servers)
        return None

    def _call(self, windows, hit, owed):
        try:
            return self.store.take(windows, hit, owed, self.wait_s)
        except Exception:
            raise
        except BaseException as exc:  # an adapter that is cancelled or exits must not end the caller's thread
            raise RuntimeError(type(exc).__name__) from None
        finally:
            self._free.release()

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
            keys = [k for k, o in self._own.items() if o.owed]
        for key in keys:
            with self._lock:
                if key not in self._own:
                    continue
                now, one = self._now(), (Window(key, self._own[key].window_s, 1),)
                owed = self._owed(one, self._own_of(one, now), now)
            if owed:
                if self._ask((), "", owed, (), now) is None:
                    return False
                with self._lock:
                    self._handed_over(owed)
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

    def _sweep(self, now: float) -> None:
        for key, o in list(self._own.items()):
            o.prune(now)
            if not o.hits:
                del self._own[key]
