"""Factor records and the repository contract. A real store implements every
method below as one atomic conditional write (the in-memory fake locks)."""

import threading
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Optional, Protocol

from . import totp


class FactorStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"


@dataclass(frozen=True)
class TotpFactor:
    factor_id: str
    realm: str
    subject_id: str
    sealed_secret: bytes = field(repr=False)  # sealed by the injected SecretBox, never plain
    created_at: int
    status: FactorStatus = FactorStatus.PENDING
    last_counter: int = -1
    bootstrap: bool = False  # pending factor started by an admin ticket (staff first factor)
    algorithm: str = totp.ALGORITHM
    digits: int = totp.DIGITS
    period: int = totp.PERIOD


@dataclass(frozen=True)
class RecoveryRecord:
    code_id: str
    realm: str
    subject_id: str
    salt: bytes = field(repr=False)
    digest: bytes = field(repr=False)
    used: bool = False


@dataclass(frozen=True)
class Attempts:
    allowed: bool
    locked_until: int = 0
    new_lock: bool = False  # this attempt started the lock (F4: notice once per lock)


class FactorRepository(Protocol):
    def put_factor(self, factor: TotpFactor) -> None: ...
    def get_factor(self, factor_id: str) -> Optional[TotpFactor]: ...
    def factors_for(self, realm: str, subject_id: str) -> tuple: ...
    def delete_factor(self, factor_id: str) -> bool: ...

    def remove_factor(self, factor_id: str, realm: str, subject_id: str,
                      keep_one: bool) -> Optional[int]:
        """Atomically delete the subject's factor and return how many ACTIVE
        factors the subject has left. With keep_one, an ACTIVE factor is
        deleted only if another ACTIVE factor of the same subject remains, in
        the same write. None: unknown, not the subject's, or refused."""

    def advance_counter(self, factor_id: str, expected_last: int, new_counter: int) -> bool:
        """Compare-and-set: set last_counter to new_counter only if it is still
        expected_last and new_counter is greater. False means another request won
        (replay or race): the caller must treat the code as invalid."""

    def activate_factor(self, factor_id: str, counter: int) -> Optional[int]:
        """Atomically PENDING -> ACTIVE with last_counter=counter; return the
        subject's ACTIVE factor count after the write (1 = first factor), or
        None if the factor was not pending."""

    def replace_recovery(self, realm: str, subject_id: str, records: tuple) -> None:
        """Replace the whole set atomically (old codes die with the new batch)."""

    def clear_recovery_if_no_active(self, realm: str, subject_id: str) -> bool:
        """Atomically drop the subject's recovery codes only if no ACTIVE factor
        remains (a racing first-factor confirm keeps its new codes)."""

    def recovery_for(self, realm: str, subject_id: str) -> tuple: ...

    def consume_recovery(self, realm: str, subject_id: str, code_id: str) -> bool:
        """Atomically used False -> True for that subject's code; False if
        already used, unknown or another subject's."""

    def begin_attempt(self, key: str, now: int, window: int, max_attempts: int,
                      lockout: int, max_lockout: int, retention: int) -> Attempts:
        """Atomically count one attempt before it is evaluated. Over max_attempts
        inside the window locks the key; a locked key stays refused until then
        and attempts made while locked do not extend it. Each lock of the same
        key doubles the last one (lockout, 2x, 4x, ... capped at max_lockout)
        until clear_attempts; a row idle for `retention` seconds counts as new.
        An escalating key (max_lockout > lockout) also locks once it has counted
        more than 2 x max_attempts attempts since its last lock, however they
        are spread over windows, so guesses paced under max_attempts per window
        still reach the next, doubled lock (F5). `new_lock` is True only on the
        attempt that set the lock, in the same atomic step (F4).
        A refused attempt still writes the row (its last-seen time), so a
        refusal costs the same store write as a counted attempt."""

    def begin_backoff(self, key: str, now: int, free: int, base: int, cap: int,
                      retention: int) -> Attempts:
        """Atomically: refuse while now < the key's next allowed time; else count
        one attempt. After `free` attempts each further one sets the next
        allowed time to now + min(cap, base * 2**(n - free - 1)). Never a lock
        longer than `cap`; a row idle for `retention` seconds counts as new.
        A refusal still writes the row's last-seen time."""

    def release_attempt(self, key: str) -> None:
        """Undo one counted attempt that could not be evaluated (a provider
        outage is not a guess), including the back-off delay it set. Never
        lifts an existing lock."""

    def clear_attempts(self, key: str) -> None:
        """Forget the key entirely (counts, lock strikes, back-off)."""

    def remember_source(self, key: str, now: int) -> None:
        """Record that a sign-in from this (subject, source) succeeded at `now`."""

    def source_proven(self, key: str, now: int, ttl: int) -> bool:
        """True if remember_source ran for this key less than `ttl` seconds ago."""

    def expire_attempts(self, now: int, retention: int, proven_ttl: int) -> int:
        """Delete attempt rows idle for `retention` seconds or more and not
        locked or backing off at `now`, proven-source rows older than
        `proven_ttl` and step-up grants past their expiry; return how many (the
        real store's TTL job)."""

    # N5: a factor change is marked before its write and unmarked after its
    # follow-up (flag and session end); a mark left behind is repaired first.
    def begin_change(self, realm: str, subject_id: str, token: str, now: int) -> None:
        """Record a factor change in progress (written before the factor write)."""

    def pending_changes(self, realm: str, subject_id: str) -> tuple:
        """The subject's unfinished changes as (token, started_at) pairs."""

    def end_change(self, realm: str, subject_id: str, token: str) -> None:
        """Forget one finished change."""

    # F2: single-use, action-bound step-up grants, keyed by the ticket's SHA-256.
    def put_step_up(self, ticket_hash: str, grant) -> None: ...

    def take_step_up(self, ticket_hash: str):
        """Atomically remove and return the grant (None if unknown or taken): a
        grant is returned at most once, whatever the caller does with it."""


@dataclass
class _Row:
    count: int
    start: int
    locked: int = 0
    strikes: int = 0
    total: int = 0
    next_at: int = 0
    prev_next_at: int = 0
    last: int = 0


class InMemoryFactorRepository:
    def __init__(self):
        self._lock = threading.RLock()
        self._factors: dict = {}
        self._recovery: dict = {}  # (realm, subject) -> tuple of RecoveryRecord
        self._attempts: dict = {}  # key -> _Row
        self._proven: dict = {}  # (subject, source) key -> last successful sign-in
        self._changes: dict = {}  # (realm, subject) -> {token: started_at}
        self._grants: dict = {}  # ticket hash -> StepUpGrant

    def _active_count(self, realm, subject_id):
        return sum(1 for f in self._factors.values() if f.realm == realm
                   and f.subject_id == subject_id and f.status is FactorStatus.ACTIVE)

    def put_factor(self, factor):
        with self._lock:
            self._factors[factor.factor_id] = factor

    def get_factor(self, factor_id):
        with self._lock:
            return self._factors.get(factor_id)

    def factors_for(self, realm, subject_id):
        with self._lock:
            return tuple(f for f in self._factors.values()
                         if f.realm == realm and f.subject_id == subject_id)

    def delete_factor(self, factor_id):
        with self._lock:
            return self._factors.pop(factor_id, None) is not None

    def remove_factor(self, factor_id, realm, subject_id, keep_one):
        with self._lock:
            f = self._factors.get(factor_id)
            if f is None or f.realm != realm or f.subject_id != subject_id:
                return None
            left = self._active_count(realm, subject_id)
            if f.status is FactorStatus.ACTIVE:
                left -= 1
                if keep_one and left < 1:
                    return None
            del self._factors[factor_id]
            return left

    def advance_counter(self, factor_id, expected_last, new_counter):
        with self._lock:
            f = self._factors.get(factor_id)
            if f is None or f.last_counter != expected_last or new_counter <= f.last_counter:
                return False
            self._factors[factor_id] = replace(f, last_counter=new_counter)
            return True

    def activate_factor(self, factor_id, counter):
        with self._lock:
            f = self._factors.get(factor_id)
            if f is None or f.status is not FactorStatus.PENDING:
                return None
            self._factors[factor_id] = replace(f, status=FactorStatus.ACTIVE, last_counter=counter)
            return self._active_count(f.realm, f.subject_id)

    def replace_recovery(self, realm, subject_id, records):
        with self._lock:
            self._recovery[(realm, subject_id)] = tuple(records)

    def clear_recovery_if_no_active(self, realm, subject_id):
        with self._lock:
            if self._active_count(realm, subject_id):
                return False
            self._recovery.pop((realm, subject_id), None)
            return True

    def recovery_for(self, realm, subject_id):
        with self._lock:
            return self._recovery.get((realm, subject_id), ())

    def consume_recovery(self, realm, subject_id, code_id):
        with self._lock:
            records = self._recovery.get((realm, subject_id), ())
            for i, r in enumerate(records):
                if r.code_id == code_id:
                    if r.used:
                        return False
                    self._recovery[(realm, subject_id)] = (
                        records[:i] + (replace(r, used=True),) + records[i + 1:])
                    return True
            return False

    def _row(self, key, now, retention):
        r = self._attempts.get(key)
        if r is None or (now - r.last >= retention and r.locked <= now and r.next_at <= now):
            r = self._attempts[key] = _Row(0, now)
        return r

    def begin_attempt(self, key, now, window, max_attempts, lockout, max_lockout, retention):
        with self._lock:
            r = self._row(key, now, retention)
            if r.locked > now:
                r.last = now
                return Attempts(False, r.locked)
            if r.locked:  # lockout over: a fresh run towards the next lock
                r.count, r.start, r.locked, r.total = 0, now, 0, 0
            elif now - r.start >= window:  # window rolled
                r.count, r.start = 0, now
            r.count, r.total, r.last = r.count + 1, r.total + 1, now
            if r.count > max_attempts or (max_lockout > lockout
                                          and r.total > 2 * max_attempts):
                r.locked = now + min(max_lockout, lockout * 2 ** min(r.strikes, 32))
                r.strikes += 1
                return Attempts(False, r.locked, new_lock=True)
            return Attempts(True, 0)

    def begin_backoff(self, key, now, free, base, cap, retention):
        with self._lock:
            r = self._row(key, now, retention)
            if r.next_at > now:
                r.last = now
                return Attempts(False, r.next_at)
            r.count, r.last, r.prev_next_at = r.count + 1, now, r.next_at
            if r.count > free:
                r.next_at = now + min(cap, base * 2 ** min(r.count - free - 1, 32))
            return Attempts(True, 0)

    def release_attempt(self, key):
        with self._lock:
            r = self._attempts.get(key)
            if r is not None and not r.locked and r.count > 0:
                r.count, r.total = r.count - 1, max(0, r.total - 1)
                r.next_at = r.prev_next_at

    def clear_attempts(self, key):
        with self._lock:
            self._attempts.pop(key, None)

    def remember_source(self, key, now):
        with self._lock:
            self._proven[key] = now

    def source_proven(self, key, now, ttl):
        with self._lock:
            at = self._proven.get(key)
            return at is not None and 0 <= now - at < ttl

    def expire_attempts(self, now, retention, proven_ttl):
        with self._lock:
            old = [k for k, r in self._attempts.items()
                   if now - r.last >= retention and r.locked <= now and r.next_at <= now]
            for k in old:
                del self._attempts[k]
            gone = [k for k, at in self._proven.items() if now - at >= proven_ttl]
            for k in gone:
                del self._proven[k]
            spent = [k for k, g in self._grants.items() if g.expires_at <= now]
            for k in spent:
                del self._grants[k]
            return len(old) + len(gone) + len(spent)

    def begin_change(self, realm, subject_id, token, now):
        with self._lock:
            self._changes.setdefault((realm, subject_id), {})[token] = now

    def pending_changes(self, realm, subject_id):
        with self._lock:
            return tuple(self._changes.get((realm, subject_id), {}).items())

    def end_change(self, realm, subject_id, token):
        with self._lock:
            marks = self._changes.get((realm, subject_id), {})
            marks.pop(token, None)
            if not marks:
                self._changes.pop((realm, subject_id), None)

    def put_step_up(self, ticket_hash, grant):
        with self._lock:
            self._grants[ticket_hash] = grant

    def take_step_up(self, ticket_hash):
        with self._lock:
            return self._grants.pop(ticket_hash, None)
