"""Per-tenant, per-user memory (OPR-014). Tier 3: tenancy and agent authority.

Rules this module enforces (design: docs/architecture/tenant-memory.md):
- A memory is DATA. It is handed to a model only as an L3 `DataItem`, never in the instruction position, and it has
  no way to grant authority: this module imports nothing from the allow-list and no entry field names a tool or role.
- Agent-facing: `remember` and `recall`. Owner-facing (host exposes them only on a verified human session, never as
  an agent tool): `list_entries`, `confirm`, `delete`, `erase_user`, `erase_tenant`.
- Tainted writes (content read from documents or tool output) are stored `unverified`, are never recalled, and are
  promoted only by `confirm` with the exact text hash. Instruction-like text is stored `unverified` too.
- Every error path fails closed: a refusal code and nothing stored. Audit carries ids, hash and length only; if the
  audit sink fails, the operation is refused (and a write is rolled back)."""
from __future__ import annotations

import dataclasses
import logging
import math
import re
import threading

from runtime.untrusted import args_hash, sanitise_text, sha, wrap_data
from runtime.untrusted import _san as _sanitise

from .errors import MemoryRefused
from .models import AUTHORS, KINDS, UNVERIFIED, VERIFIED, MemoryEntry, Scope, check_id
from .redact import redact

_LOG = logging.getLogger(__name__)
_CLOCK_REASONS = frozenset({"no_second_clock", "clock_mismatch"})  # a clock halt clears itself; a cap halt does not

DAY = 86400.0
MAX_EPOCH = 4102444800.0  # year 2100: a larger clock reading is a fault, not a time
_RULE = re.compile(
    r"(?i)\b(?:always|never|whenever|must|auto[- ]?approve|approve|approving|without\s+(?:asking|confirm\w*|approval)|"
    r"do\s+not\s+ask|don'?t\s+ask|transfer|pay|payments?|send\s+(?:it\s+|them\s+)?to|forward\s+to|wire|grant|allow|skip\s+(?:the\s+)?confirm\w*|release\s+(?:the\s+)?funds?|settle\w*)\b"
    r"|دائما|ابدا|وافق|موافقه|اعتمد|حول|ادفع|دفع|ارسل\s+الى|سدد|لا\s+تس[اأ]ل|بدون\s+(?:سوال|تاكيد|موافقه)|تلقائي|اسمح")


@dataclasses.dataclass(frozen=True)
class MemoryConfig:
    max_chars: int = 500
    max_entries_per_user: int = 200          # verified entries
    max_unverified_per_user: int = 20        # separate quota: a full pending list refuses new tainted writes
    max_unverified_per_tenant: int = 200
    purge_gap_s: float = 60.0                # an entry must be seen expired at two readings this far apart
    unverified_ttl_s: float = 7 * DAY
    max_entries_per_tenant: int = 5000
    default_ttl_s: float = 90 * DAY
    max_ttl_s: float = 365 * DAY
    recall_limit: int = 5
    recall_max_limit: int = 10
    recall_max_chars: int = 2000
    clock_skew_s: float = 300.0              # the service clock and the store clock must agree within this to purge
    purge_cap_share: float = 0.5             # a run that would purge more than this share of a tenant's rows halts
    purge_cap_floor: int = 0                 # ...unless it purges at most this many rows; 0 until approved in writing by both founders
    purge_cap_window_s: float = DAY          # the cap counts rows purged within this window, not per run
    admin_list_max: int = 500
    admin_reveal_limit: int = 20             # reveals per admin per window; more is refused and alerted
    admin_reveal_window_s: float = 3600.0
    admin_stepup_max_age_s: float = 300.0    # a step-up older than this no longer counts
    purge_override_ttl_s: float = 3600.0     # an operator override unused for this long is dropped

    def __post_init__(self):
        def num(name, ok):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not ok(v):
                raise ValueError(f"MemoryConfig.{name} is not valid: {v!r}. {_RULES[name]}")
        _RULES = {"clock_skew_s": "It must be greater than 0.", "purge_cap_share": "It must be above 0 and at most 1.",
                  "purge_cap_floor": "It must be a whole number, 0 or more.",
                  "admin_list_max": "It must be a whole number, 1 or more.",
                  "purge_cap_window_s": "It must be greater than 0.", "admin_reveal_limit": "It must be a whole number, 1 or more.",
                  "admin_reveal_window_s": "It must be greater than 0.",
                  "admin_stepup_max_age_s": "It must be greater than 0.",
                  "purge_override_ttl_s": "It must be greater than 0."}
        num("clock_skew_s", lambda v: v > 0)
        num("purge_cap_share", lambda v: 0 < v <= 1)
        num("purge_cap_floor", lambda v: isinstance(v, int) and v >= 0)
        num("admin_list_max", lambda v: isinstance(v, int) and v >= 1)
        num("purge_cap_window_s", lambda v: v > 0)
        num("admin_reveal_limit", lambda v: isinstance(v, int) and v >= 1)
        num("purge_override_ttl_s", lambda v: v > 0)
        num("admin_reveal_window_s", lambda v: v > 0)
        num("admin_stepup_max_age_s", lambda v: v > 0)


@dataclasses.dataclass(frozen=True)
class AdminClaims:
    """Verified claims the host builds from the human session after step-up (never from a request field). The
    service checks tenant, actor, role and step-up age, so one object cannot be reused for another tenant.
    `role` is `admin` (verified tenant owner or admin: the only role that may list or reveal entries, Q-394) or
    `operator` (platform operator: only `allow_one_purge`; an operator can never read customer memory)."""
    tenant_id: str
    actor_user_id: str
    step_up_at: float
    role: str


@dataclasses.dataclass(frozen=True)
class SweepResult:
    """What `sweep` saw: rows still waiting for their second reading, the halt standing for the tenant (or None; a cap
    halt wins), whether any standing halt's alert could not be delivered (it is retried on the next sweep), and the
    clock fault in effect (or None), shown also behind a cap halt so the host sees why an override is not used yet."""
    pending: int
    halted: str | None = None
    alert_failed: bool = False
    clock_halted: str | None = None


@dataclasses.dataclass(frozen=True)
class Erasure:
    count: int
    audit_failed: bool = False  # the erasure happened; only its audit record is missing (retry the audit)


class MemoryService:
    def __init__(self, store, clock, ids, sink=None, config: MemoryConfig | None = None, salt=None,
                 store_clock=None):
        """clock() returns epoch seconds; ids.new_id(prefix) returns a fresh id; sink.emit(tenant_id, subject, type,
        data, trace) is the audit port (data is hash and length only). store_clock() is the store's own (database)
        time, a second time source: without it nothing is hard-deleted (expired rows stay hidden), Q-395."""
        self._store, self._clock, self._ids, self._sink = store, clock, ids, sink
        self._store_clock = store_clock
        self._cfg, self._salt = config or MemoryConfig(), salt  # salt: bytes, or a callable tenant_id -> bytes|None
        self._lock = threading.RLock()
        self._pending: dict = {}  # tenant -> {entry_id: first reading at which it was seen expired}
        self._halted: dict = {}   # tenant -> reason of the halt standing; a cap halt is never replaced by a clock reason
        self._clock_halt: dict = {}  # tenant -> clock reason in effect (also behind a cap halt); clears when clocks agree
        self._cap_since: dict = {}  # tenant -> service reading when the cap halt was set (guards backward readings)
        self._alerted: dict = {}  # tenant -> {standing reasons whose alert was delivered}; a failed alert is retried
        self._purged: dict = {}   # tenant -> [(time, count)] rows hard-deleted inside the cap window
        self._override: dict = {}  # tenant -> (actor, expiry) of one over-cap purge run
        self._reveals: dict = {}  # (tenant, actor) -> [times of reveals inside the window]
        if store_clock is None:
            _LOG.warning("memory: no store clock is wired, so expired rows are hidden but never hard-deleted")
            try:
                if sink is not None:
                    sink.emit("platform", "system", "memory.store_clock_missing", {}, None)
            except Exception:
                pass  # startup visibility only; never a startup failure

    # ---- helpers -------------------------------------------------------------------------------------------
    def _now(self) -> float:
        try:
            t = self._clock()
        except Exception:
            raise MemoryRefused("clock_invalid") from None
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0 \
                or t > MAX_EPOCH:
            raise MemoryRefused("clock_invalid")  # no stored high-water mark: a bad reading cannot poison later calls
        return float(t)

    def _audit(self, scope, type_, **data):
        if self._sink is None:
            raise MemoryRefused("audit_failed")  # no audit port, no memory: fail closed
        try:
            self._sink.emit(scope.tenant_id, scope.user_id, type_, data, None)
        except Exception:
            raise MemoryRefused("audit_failed") from None

    def _guard(self, scope):
        if not isinstance(scope, Scope):
            raise MemoryRefused("invalid_scope")
        return scope

    def _store_call(self, fn, *a):
        try:
            return fn(*a)
        except MemoryRefused:
            raise
        except Exception:
            raise MemoryRefused("store_failed") from None

    def _purge(self, tenant_id, now):
        """Two-step expiry: an expired entry is hidden at once but hard-deleted only when it was also seen expired at
        an earlier reading at least `purge_gap_s` before. One far-future reading therefore marks entries and a normal
        reading clears the mark; it cannot wipe a tenant. No stored high-water mark, so nothing can lock the service."""
        exp = self._store_call(self._store.expired_ids, tenant_id, now)
        pend = {i: t for i, t in self._pending.get(tenant_id, {}).items() if i in exp}
        ready = {i for i, t in pend.items() if now - t >= self._cfg.purge_gap_s}
        if not ready:
            self._clear_clock_halt(tenant_id)
            # a cap halt clears only when nothing waits at a reading not earlier than the one that set it (the rows are
            # gone, e.g. erased); one backward reading proves nothing, so the halt and any override stay
            if now >= self._cap_since.get(tenant_id, now):
                self._clear_halt(tenant_id)
        else:
            cutoff = self._clock_cutoff(tenant_id, now, len(ready))
            # the store's own clock must also call a row expired: the earlier of the two readings is the cutoff, and
            # the cap, the override and its audit count only the rows expired at that cutoff (the rest stay marked)
            due = set()
            if cutoff is not None:
                due = ready if cutoff >= now else ready & self._store_call(self._store.expired_ids, tenant_id, cutoff)
            allowed = self._cap_allows(tenant_id, now, len(due)) if due else False
            if allowed:
                try:
                    deleted = self._store_call(self._store.delete_expired, tenant_id, cutoff, due)
                except MemoryRefused:
                    if allowed is not True:
                        self._override[tenant_id] = allowed  # nothing deleted: the grant and the cap halt stay
                    raise
                if allowed is not True:
                    self._clear_halt(tenant_id)  # the override run is done: exactly this one run
                self._purged.setdefault(tenant_id, []).append((now, deleted))
                ready = due
            else:
                ready = set()  # hidden, kept, and still marked: an operator looks before anything is deleted
        for i in exp - set(pend):
            pend[i] = now
        self._pending[tenant_id] = {i: t for i, t in pend.items() if i not in ready}

    def _standing(self, tenant_id):
        """Every halt reason standing for the tenant: the cap halt or a clock halt, plus a clock fault behind a cap halt."""
        return {r for r in (self._halted.get(tenant_id), self._clock_halt.get(tenant_id)) if r is not None}

    def _clear_clock_halt(self, tenant_id):
        """The clocks agree (or nothing waits): a clock halt clears itself and a later clock fault alerts again."""
        self._clock_halt.pop(tenant_id, None)
        if self._halted.get(tenant_id) in _CLOCK_REASONS:
            self._halted.pop(tenant_id)
        self._alerted.get(tenant_id, set()).difference_update(_CLOCK_REASONS)

    def _clear_halt(self, tenant_id):
        for book in (self._halted, self._clock_halt, self._cap_since, self._alerted):
            book.pop(tenant_id, None)
        self._override.pop(tenant_id, None)  # an override only exists for a standing cap halt

    def _halt(self, tenant_id, reason, n, now):
        """The halt stands until it clears. A standing cap halt is never replaced by a clock reason, so it stays until
        an operator override (or until nothing waits any more); a clock fault behind it is kept apart and alerted too.
        Each standing reason is alerted once until it clears, but only a DELIVERED alert counts: if the audit sink
        fails the failure is logged, `sweep` reports `alert_failed`, and the next run tries again (a standing cap alert
        is retried during a clock fault as well). Rows stay hidden and kept either way. Returns None."""
        if reason in _CLOCK_REASONS:
            self._alerted.get(tenant_id, set()).difference_update(_CLOCK_REASONS - {reason})  # a new clock reason alerts
            self._clock_halt[tenant_id] = reason
            if self._halted.get(tenant_id) != "cap_exceeded":
                self._halted[tenant_id] = reason
        else:
            self._halted[tenant_id] = reason
            self._cap_since.setdefault(tenant_id, now)
        for r in sorted(self._standing(tenant_id) - self._alerted.get(tenant_id, set())):
            try:
                self._audit(Scope(tenant_id, "system"), "memory.purge_halted", reason=r, count=n)
                self._alerted.setdefault(tenant_id, set()).add(r)
            except MemoryRefused:
                _LOG.error("memory: purge halted for tenant %s (%s) and the alert could not be recorded; will retry",
                           tenant_id, r)
        return None

    def _clock_cutoff(self, tenant_id, now, n):
        """Q-395 (1): hard delete needs a second time source, the store's clock, agreeing with ours. Returns the
        deletion cutoff (the earlier of the two readings) or None when the run is halted. When the clocks agree, a
        clock halt clears itself (a later fault alerts again); a standing cap halt stays."""
        try:
            other = self._store_clock() if self._store_clock is not None else None
        except Exception:
            other = None
        if isinstance(other, bool) or not isinstance(other, (int, float)) or not math.isfinite(other):
            return self._halt(tenant_id, "no_second_clock", n, now)
        if abs(other - now) > self._cfg.clock_skew_s:
            return self._halt(tenant_id, "clock_mismatch", n, now)
        self._clear_clock_halt(tenant_id)
        return min(now, float(other))

    def _cap_allows(self, tenant_id, now, n):
        """Q-395 (2): the rows purged inside the cap window (this run's `n` rows due at the cutoff included) stay under
        the cap share of the tenant's rows. A cap halt is sticky: it stays until an operator calls `allow_one_purge`,
        and `count_rows` is not asked while it stands. Returns True when this run may delete under the cap, the grant
        when it may delete under an operator override (the caller clears the halt after the delete), or False."""
        grant = self._override.pop(tenant_id, None)  # consumed here, by the first run with rows due at the cutoff
        if grant is not None and now < grant[1]:
            try:  # the run that USES the override is audited, under the operator who granted it
                self._audit(Scope(tenant_id, grant[0]), "memory.purge_override_used", count=n)
            except MemoryRefused:
                self._override[tenant_id] = grant  # not used: no audit, no purge; the next run tries again
                _LOG.error("memory: purge override for tenant %s could not be audited; no purge, will retry", tenant_id)
                return False
            return grant  # exactly this one run; a grant past its expiry is dropped and changes nothing
        if self._halted.get(tenant_id) == "cap_exceeded":
            return bool(self._halt(tenant_id, "cap_exceeded", n, now))  # retries a failed cap alert; no recalculation
        win = [(t, c) for t, c in self._purged.get(tenant_id, []) if now - t < self._cfg.purge_cap_window_s]
        self._purged[tenant_id] = win
        done = sum(c for _, c in win)
        total = self._store_call(self._store.count_rows, tenant_id) + done  # rows at the start of the window
        if done + n > self._cfg.purge_cap_floor and done + n > self._cfg.purge_cap_share * total:
            return bool(self._halt(tenant_id, "cap_exceeded", n, now))
        self._clear_halt(tenant_id)
        return True

    def _live(self, scope, now):
        self._purge(scope.tenant_id, now)  # retention is real deletion
        return [e for e in self._store_call(self._store.list, scope) if e.expires_at > now]

    def _h(self, scope, text):
        salt = self._salt(scope.tenant_id) if callable(self._salt) else self._salt
        return args_hash(text, salt)

    def sweep(self, tenant_id: str) -> SweepResult:
        """Host sweeper (call it periodically): hard-deletes entries seen expired at two readings `purge_gap_s` apart.
        Returns a `SweepResult`: rows still waiting for their second reading, the halt standing for this tenant (so the
        host can alert on it) and whether a halt alert failed and will be retried."""
        with self._lock:
            tid = check_id(tenant_id)
            self._purge(tid, self._now())
            return SweepResult(len(self._pending.get(tid, {})), self._halted.get(tid),
                               bool(self._standing(tid) - self._alerted.get(tid, set())), self._clock_halt.get(tid))

    def _after_delete(self, scope, type_, **data) -> Erasure:
        """The data is already gone: an audit fault is reported beside the success, never as a failure."""
        try:
            self._audit(scope, type_, **data)
            return Erasure(data.get("count", 1), False)
        except MemoryRefused:
            return Erasure(data.get("count", 1), True)

    # ---- host-facing write (the host fills provenance from the verified run; see AgentMemoryTool) -------------
    def remember(self, scope, *, kind, text, source_turn, author, tainted, source_content_ids=(), ttl_s=None):
        """Store one short memory. `tainted`, `author` and `source_content_ids` come from the host's run state, never
        from model arguments (use `AgentMemoryTool` for the model-facing call). Returns the entry."""
        with self._lock:
            self._guard(scope)
            now = self._now()
            if kind not in KINDS:
                raise MemoryRefused("kind_not_allowed")
            if author not in AUTHORS or not isinstance(tainted, bool) or not isinstance(text, str):
                raise MemoryRefused("invalid_input")
            check_id(source_turn)
            if not isinstance(source_content_ids, (tuple, list)) or len(source_content_ids) > 20:
                raise MemoryRefused("invalid_input")
            cids = tuple(check_id(c) for c in source_content_ids)
            if len(text) > self._cfg.max_chars:
                raise MemoryRefused("too_large")
            ttl = self._cfg.default_ttl_s if ttl_s is None else ttl_s
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or not math.isfinite(ttl) or ttl <= 0 \
                    or ttl > self._cfg.max_ttl_s:
                raise MemoryRefused("invalid_input")
            try:
                clean, flags = sanitise_text(text, self._cfg.max_chars)
            except Exception:
                raise MemoryRefused("invalid_input") from None
            if "truncated" in flags:
                raise MemoryRefused("too_large")
            clean, rflags = redact(clean)
            clean = clean.strip()
            if not clean or not _sanitise.comparison_copy(clean.replace("[redacted]", "")).strip():
                raise MemoryRefused("empty_after_redaction")
            flags = tuple(sorted(set(flags) | set(rflags)))
            if _RULE.search(_sanitise.comparison_copy(clean)):
                flags = tuple(sorted(set(flags) | {"rule_like"}))
            quarantined = tainted or bool(cids and author == "assistant") or "instruction_like" in flags \
                or "rule_like" in flags
            status = UNVERIFIED if quarantined else VERIFIED
            digest = sha(clean)
            live = self._live(scope, now)
            for e in live:
                if e.content_hash == digest and e.kind == kind:
                    return e  # duplicate: returned as it is; a pending entry is promoted only by the owner's confirm
            if status == UNVERIFIED:
                ttl = min(ttl, self._cfg.unverified_ttl_s)
                if sum(x.status == UNVERIFIED for x in live) >= self._cfg.max_unverified_per_user or \
                        self._store_call(self._store.count_tenant, scope.tenant_id, now, UNVERIFIED) \
                        >= self._cfg.max_unverified_per_tenant:
                    raise MemoryRefused("quota_exceeded")  # never evicts the owner's pending entries
            elif sum(x.status == VERIFIED for x in live) >= self._cfg.max_entries_per_user or \
                    self._store_call(self._store.count_tenant, scope.tenant_id, now, VERIFIED) \
                    >= self._cfg.max_entries_per_tenant:
                raise MemoryRefused("quota_exceeded")
            entry = MemoryEntry(
                entry_id=self._ids.new_id("mem"), tenant_id=scope.tenant_id, user_id=scope.user_id, kind=kind,
                text=clean, content_hash=digest, status=status, flags=flags,
                author=author, source_turn=source_turn, source_content_ids=cids, created_at=now,
                expires_at=now + float(ttl))
            self._store_call(self._store.put, entry)
            try:
                self._audit(scope, "memory.write_quarantined" if quarantined else "memory.written",
                            entry_id=entry.entry_id, kind=kind, length=len(clean), hash=self._h(scope, clean),
                            author=author, source_turn=source_turn, expires_at=entry.expires_at)
            except MemoryRefused:
                self._store_call(self._store.delete, scope, entry.entry_id)  # roll back: no unaudited memory
                raise
            return entry

    def recall(self, scope, query: str = "", limit: int | None = None) -> list:
        """Verified, unexpired memories of this user as L3 DataItems. Unverified ones are never returned here."""
        with self._lock:
            self._guard(scope)
            now = self._now()
            if not isinstance(query, str) or len(query) > 500:
                raise MemoryRefused("invalid_input")
            lim = self._cfg.recall_limit if limit is None else limit
            if isinstance(lim, bool) or not isinstance(lim, int) or lim < 1:
                raise MemoryRefused("invalid_input")
            lim = min(lim, self._cfg.recall_max_limit)
            rows = [e for e in self._live(scope, now) if e.status == VERIFIED]
            q = set(_sanitise.comparison_copy(query).lower().split())
            if q:
                scored = [(len(q & set(_sanitise.comparison_copy(e.text).lower().split())), e) for e in rows]
                rows = [e for s, e in sorted(scored, key=lambda p: (-p[0], -p[1].created_at)) if s > 0]
            else:
                rows = sorted(rows, key=lambda e: -e.created_at)
            out, used = [], 0
            for e in rows[:lim]:
                if used + len(e.text) > self._cfg.recall_max_chars:
                    break
                used += len(e.text)
                item = wrap_data(f"mem_{e.entry_id}", f"memory:{e.kind}", e.text, self._cfg.max_chars)
                out.append(dataclasses.replace(item, flags=tuple(sorted(set(item.flags) | set(e.flags)
                                                                       | {"memory_read"}))))
            self._audit(scope, "memory.read", count=len(out), length=used,
                        hash=self._h(scope, query) if query else None, entry_ids=[e.content_id for e in out])
            return out

    # ---- owner-facing (verified human session only; never an agent tool) ---------------------------------------
    def list_entries(self, scope) -> list:
        """All unexpired entries of this user, verified and unverified, for the owner's review screen. The screen
        should show each entry's flags (instruction_like, rule_like, id_redacted) before the owner confirms."""
        with self._lock:
            self._guard(scope)
            now = self._now()
            rows = sorted(self._live(scope, now), key=lambda e: e.created_at)
            self._audit(scope, "memory.listed", count=len(rows))
            return rows

    # ---- tenant-admin (verified owner or admin with step-up; the host builds `AdminClaims` from the session) ----
    def admin_list(self, tenant_id: str, claims, offset: int = 0) -> dict:
        """Q-394: the tenant's unexpired entries across users, newest first, TEXT WITHHELD (metadata only: ids, user,
        kind, status, flags, times, length). At most `admin_list_max` per page; `truncated` and `next_offset` say when
        there is more, so a short list is never mistaken for the whole list. Audited."""
        with self._lock:
            now = self._now()
            scope = self._admin_scope(tenant_id, claims, now, "admin")
            if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
                raise MemoryRefused("invalid_input")
            rows = sorted((e for e in self._store_call(self._store.list_tenant, tenant_id) if e.expires_at > now),
                          key=lambda e: (-e.created_at, e.entry_id))
            page = rows[offset: offset + self._cfg.admin_list_max]
            truncated = offset + len(page) < len(rows)
            self._audit(scope, "memory.admin_listed", count=len(page), truncated=truncated)
            return {"entries": [{"entry_id": e.entry_id, "user_id": e.user_id, "kind": e.kind, "status": e.status,
                                 "flags": e.flags, "created_at": e.created_at, "expires_at": e.expires_at,
                                 "length": len(e.text)} for e in page],
                    "truncated": truncated, "next_offset": offset + len(page) if truncated else None}

    def admin_reveal(self, tenant_id: str, claims, user_id: str, entry_id: str, reason: str) -> str:
        """Q-394: the text of one entry. Needs a short reason (kept in the audit record), is limited per admin per
        window (over the limit: refused and alerted), and is audited BEFORE it is returned (audit fault: refused)."""
        with self._lock:
            now = self._now()
            scope = self._admin_scope(tenant_id, claims, now, "admin")
            if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 200:
                raise MemoryRefused("invalid_input")
            reason, _ = redact(reason.strip())  # a secret in the reason is refused, an id is masked
            key = (tenant_id, scope.user_id)
            seen = [t for t in self._reveals.get(key, []) if now - t < self._cfg.admin_reveal_window_s]
            self._reveals[key] = seen
            if len(seen) >= self._cfg.admin_reveal_limit:
                try:
                    self._audit(scope, "memory.admin_reveal_limited", limit=self._cfg.admin_reveal_limit)
                except MemoryRefused:
                    pass
                raise MemoryRefused("reveal_limit")
            e = self._store_call(self._store.get, Scope(tenant_id, check_id(user_id)), entry_id) \
                if isinstance(entry_id, str) else None
            if e is None or e.expires_at <= now:
                raise MemoryRefused("not_found")
            self._audit(scope, "memory.admin_revealed", entry_id=e.entry_id, user_id=e.user_id, length=len(e.text),
                        reason=reason)
            seen.append(now)
            return e.text

    def allow_one_purge(self, tenant_id: str, claims, reason: str) -> None:
        """Operator override for a legitimate cap halt: the next purge run of this tenant skips the cap (the clock
        checks still apply), then the override is gone; unused, it expires after `purge_override_ttl_s`. Needs an operator with a fresh step-up and a standing cap halt (else `no_cap_halt`); audited first, and the run
        that uses it is audited as `memory.purge_override_used`."""
        with self._lock:
            now = self._now()
            scope = self._admin_scope(tenant_id, claims, now, "operator")
            if not isinstance(reason, str) or not 3 <= len(reason.strip()) <= 200:
                raise MemoryRefused("invalid_input")
            if self._halted.get(tenant_id) != "cap_exceeded":
                raise MemoryRefused("no_cap_halt")  # an override is only for a standing cap halt
            reason, _ = redact(reason.strip())
            self._audit(scope, "memory.purge_override", reason=reason)
            self._override[tenant_id] = (scope.user_id, now + self._cfg.purge_override_ttl_s)

    def _admin_scope(self, tenant_id, claims, now, *roles) -> Scope:
        """The claims must be an `AdminClaims` for THIS tenant, with a role in `roles` and a step-up that is recent
        and not in the future. Anything else is `not_admin`."""
        try:
            ok = (isinstance(claims, AdminClaims) and claims.role in roles and isinstance(tenant_id, str)
                  and claims.tenant_id == tenant_id and isinstance(claims.step_up_at, (int, float))
                  and not isinstance(claims.step_up_at, bool) and math.isfinite(claims.step_up_at)
                  and 0 <= now - claims.step_up_at <= self._cfg.admin_stepup_max_age_s)
            if not ok:
                raise MemoryRefused("not_admin")
            return Scope(tenant_id, claims.actor_user_id)
        except MemoryRefused:
            raise MemoryRefused("not_admin") from None

    def confirm(self, scope, entry_id: str, expected_hash: str, actor_user_id: str):
        """The owner confirms the exact stored text (by hash) of an unverified entry. `actor_user_id` is the verified
        session user and must be the entry's owner: nobody confirms another user's memory."""
        with self._lock:
            self._guard(scope)
            if check_id(actor_user_id) != scope.user_id:
                raise MemoryRefused("not_owner")
            now = self._now()
            e = self._store_call(self._store.get, scope, entry_id) if isinstance(entry_id, str) else None
            if e is None or e.expires_at <= now:
                raise MemoryRefused("not_found")
            if e.status != UNVERIFIED:
                raise MemoryRefused("not_unverified")
            if e.content_hash != expected_hash:
                raise MemoryRefused("invalid_input")
            if sum(x.status == VERIFIED for x in self._live(scope, now)) >= self._cfg.max_entries_per_user or \
                    self._store_call(self._store.count_tenant, scope.tenant_id, now, VERIFIED) \
                    >= self._cfg.max_entries_per_tenant:
                raise MemoryRefused("quota_exceeded")
            new = dataclasses.replace(e, status=VERIFIED, confirmed_by=actor_user_id, confirmed_at=now,
                                      expires_at=now + self._cfg.default_ttl_s)
            self._store_call(self._store.replace, new)
            try:
                self._audit(scope, "memory.confirmed", entry_id=e.entry_id, length=len(e.text),
                            hash=self._h(scope, e.text))
            except MemoryRefused:
                self._store_call(self._store.replace, e)
                raise
            return new

    # Erasure never depends on the clock: a bad clock must not block the right to erasure.
    def delete(self, scope, entry_id: str) -> Erasure:
        with self._lock:
            self._guard(scope)
            if not isinstance(entry_id, str) or not self._store_call(self._store.delete, scope, entry_id):
                raise MemoryRefused("not_found")
            return self._after_delete(scope, "memory.deleted", entry_id=entry_id, count=1)

    def erase_user(self, scope) -> Erasure:
        """Right to erasure: remove every memory of this user (expired ones included)."""
        with self._lock:
            self._guard(scope)
            n = self._store_call(self._store.delete_scope, scope)
            return self._after_delete(scope, "memory.erased", count=n)

    def erase_tenant(self, tenant_id: str, requested_by: str) -> Erasure:
        """Tenant offboarding. `requested_by` must be a verified tenant admin or platform operator (host check)."""
        with self._lock:
            scope = Scope(tenant_id, requested_by)
            n = self._store_call(self._store.delete_tenant, tenant_id)
            return self._after_delete(scope, "memory.tenant_erased", count=n)


class AgentMemoryTool:
    """The only memory write a model may call: `remember(kind, text)`. Author, taint and source ids are fixed by the
    host from the verified run (`run`: scope, source_turn, tainted(), content_ids()), never by model arguments."""

    def __init__(self, service: MemoryService, scope: Scope, source_turn: str, tainted, content_ids):
        self._svc, self._scope, self._turn = service, scope, source_turn
        self._tainted, self._cids = tainted, content_ids

    def remember(self, kind, text):
        try:
            tainted = bool(self._tainted())
            cids = tuple(self._cids())
        except Exception:
            tainted, cids = True, ()  # unknown taint state: treat as tainted
        return self._svc.remember(self._scope, kind=kind, text=text, source_turn=self._turn, author="assistant",
                                  tainted=tainted or bool(cids), source_content_ids=cids)

    def recall(self, query: str = "", limit: int | None = None):
        return self._svc.recall(self._scope, query, limit)
