"""ERP-029 deterministic reconciliation of admitted business-action outcomes.

Every request the ERP-023 enforcer admitted ends as applied, failed or unknown. A
recorded applied or failed outcome is final. A recorded unknown outcome, or a missing
one (crash or outcome-write failure), is resolved only by an exact engine read-back
by the admitted idempotency key; nothing here retries an effect or releases a claim.
Each run appends its transitions to a keyed hash chain in one transaction, or refuses
and writes nothing; every error fails closed.

Q-558 (a): the stuck threshold is set per action and must be at least twice the handler
deadline. Q-558 (c) and Q-428: each entry records the id of the key that sealed it, and a
retired key verifies only the entries up to the last one it sealed.

Section 7 item 6: an injected external head anchor (`journal_head_anchor`) must vouch for
the journal's newest `(sequence, mac)`; a shorter, longer, rewritten or unanchored journal is
refused. There is no default anchor store, so a reconciler without one cannot be built. The
anchor is written in two phases (pending before COMMIT, promoted after it), so a failed COMMIT
does not block the journal; `journal_head_anchor` states the rule and its residuals.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import hmac
from hashlib import sha256
import logging
from pathlib import Path
import sqlite3
import threading
from types import MappingProxyType
from typing import Callable

from .action_policy_enforcer import canonical_json
from .action_policy_store import ActionAudit, ActionOutcome, ActionPolicyStore, valid_instant
from .journal_head_anchor import AnchorState, JournalHead, JournalHeadAnchor, MAX_STORE_CALL_SECONDS, valid_state

logger = logging.getLogger(__name__)

_TERMINAL = ("applied", "failed")
_REASONS = frozenset({
    "recorded", "readback", "readback_pending", "readback_invalid", "readback_mismatch",
    "reader_error", "admission_unbound", "handler_in_flight", "outcome_conflict", "conflict_hold",
})
_COLUMNS = ("sequence", "tenant_id", "request_id", "state", "reason", "stuck", "timestamp", "key_id", "mac")
_SEQUENCE_CHECK = "CHECK (sequence > 0)"
DB_BUSY_TIMEOUT_SECONDS = 5.0  # How long each statement, COMMIT included, waits for a lock.
_COMMIT_ATTEMPTS = 3  # A COMMIT refused with SQLITE_BUSY keeps its transaction open and is retried.
if not MAX_STORE_CALL_SECONDS < DB_BUSY_TIMEOUT_SECONDS:  # Anchor calls run under the write lock.
    raise ImportError("The anchor store call limit must be shorter than the database busy wait")


@dataclass(frozen=True)
class EngineReadback:
    """What the engine holds for one idempotency key, echoing the exact key it read.

    `applied`: a durable effect exists and carries the bound request and payload hash.
    `not_applied`: no effect exists and the engine guarantees none can commit later.
    `pending`: anything else; the outcome stays unknown.
    """

    tenant_id: str
    submitter_id: str
    idempotency_key: str
    state: str
    request_id: str | None = None
    payload_hash: str | None = None


@dataclass(frozen=True)
class ReconciledOutcome:
    tenant_id: str
    request_id: str
    state: str
    reason: str
    stuck: bool


@dataclass(frozen=True)
class _Entry:
    state: str
    reason: str
    stuck: bool
    timestamp: datetime


@dataclass(frozen=True)
class RetiredJournalKey:
    """A key retired by rotation, with the last entry it sealed (Q-428).

    At rotation the host stops every reconciler, verifies the journal and records the
    `last_sequence` and `last_mac` of the last entry this key sealed (the head, if this key
    sealed it; a key that sealed nothing is not supplied), per database, and keeps them with
    the key, outside the database. No call returns the seal yet: the host runs one last
    `reconcile()` on the old key (it verifies first and must not be refused), stops, and reads
    the head row from the journal; a verify-and-seal helper comes with the key service.
    Verification refuses any entry under this key after `last_sequence`, and refuses the
    journal unless the entry at `last_sequence` has this key id and exactly this MAC. The
    key never appears in `repr`.
    """

    key: bytes = field(repr=False)
    last_sequence: int
    last_mac: str


class ReconciliationRefused(Exception):
    """The run stopped before writing anything it could not prove."""

    def __init__(self, reason: str, request_ids: tuple[str, ...] = ()):
        super().__init__(reason)
        self.request_ids = request_ids


def _same_head(anchored: JournalHead | None, head: JournalHead | None) -> bool:
    if anchored is None or head is None:
        return anchored is head
    return anchored.sequence == head.sequence and hmac.compare_digest(anchored.mac.encode(), head.mac.encode())


def _identifier(value: object) -> bool:
    return type(value) is str and 0 < len(value) <= 256 and bool(value.strip())


def _journal_key(value: object) -> bool:
    return type(value) is bytes and len(value) >= 32


def _retired_key(value: object) -> bool:
    return (type(value) is RetiredJournalKey and _journal_key(value.key)
            and type(value.last_sequence) is int and value.last_sequence > 0
            and type(value.last_mac) is str and len(value.last_mac) == 64
            and all(c in "0123456789abcdef" for c in value.last_mac))


class ActionOutcomeReconciler:
    """Reconcile one tenant's admitted actions against an injected, read-only engine view."""

    def __init__(
        self, path: str | Path, *, tenant_id: str,
        read_engine_state: Callable[[str, str, str], EngineReadback],
        journal_key: bytes, journal_key_id: str, clock: Callable[[], datetime],
        stuck_after: Mapping[str, timedelta], handler_deadline: timedelta,
        retired_journal_keys: Mapping[str, RetiredJournalKey] | None = None,
        head_anchor: JournalHeadAnchor | None = None,
    ):
        """`stuck_after` maps each action id to its stuck threshold (Q-558 (a)).

        `journal_key` seals new entries under `journal_key_id`; `retired_journal_keys`
        (key id to key and its last sealed entry) only verify entries sealed before a
        rotation (Q-428). Every key must have different bytes. `head_anchor` is the external
        store of the journal's newest entry, shared by every reconciler on this database;
        it is required (no default store).
        """
        if not _identifier(tenant_id):
            raise ValueError("Reconciliation requires a bound tenant")
        if not _journal_key(journal_key) or not _identifier(journal_key_id):
            raise ValueError("Reconciliation requires a journal key of at least 32 bytes and its key id")
        # Copy every mapping before checking it, so the caller cannot change it once accepted.
        retired = {} if retired_journal_keys is None else (
            dict(retired_journal_keys) if isinstance(retired_journal_keys, Mapping) else None)
        if retired is None or not all(
                _identifier(kid) and kid != journal_key_id and _retired_key(seal) for kid, seal in retired.items()):
            raise ValueError("Reconciliation requires retired journal keys of at least 32 bytes under other key ids, "
                             "each with its last sealed entry")
        if len({journal_key, *(seal.key for seal in retired.values())}) != len(retired) + 1:
            raise ValueError("Reconciliation requires a different key for each key id")
        if type(handler_deadline) is not timedelta or handler_deadline <= timedelta(0):
            raise ValueError("Reconciliation requires a positive handler deadline")
        thresholds = dict(stuck_after) if isinstance(stuck_after, Mapping) else None
        if not thresholds or not all(
                _identifier(action) and type(after) is timedelta for action, after in thresholds.items()):
            raise ValueError("Reconciliation requires a stuck threshold for each action")
        try:
            floor = 2 * handler_deadline
        except OverflowError:
            raise ValueError("Reconciliation requires a handler deadline it can double") from None
        if any(after < floor for after in thresholds.values()):
            raise ValueError("Reconciliation requires each stuck threshold to be at least twice the handler deadline")
        if not callable(read_engine_state) or not callable(clock):
            raise ValueError("Reconciliation requires an engine reader and a clock")
        if not isinstance(head_anchor, JournalHeadAnchor):
            raise ValueError("Reconciliation requires an external journal head anchor store")
        self._store = ActionPolicyStore(path)  # Refuses non-durable storage.
        self._uri = Path(path).resolve().as_uri() + "?mode=rw"
        self._tenant = tenant_id
        self._read = read_engine_state
        self._key_id = journal_key_id
        self._keys = MappingProxyType({**{kid: seal.key for kid, seal in retired.items()}, journal_key_id: journal_key})
        self._seals = MappingProxyType({kid: (seal.last_sequence, seal.last_mac) for kid, seal in retired.items()})
        self._clock = clock
        self._anchor = head_anchor
        self._stuck_after = MappingProxyType(thresholds)
        self._handler_deadline = handler_deadline
        self._lock = threading.Lock()  # One run at a time per instance.
        with sqlite3.connect(self._uri, uri=True) as db:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS action_outcome_reconciliation (
                    sequence INTEGER PRIMARY KEY {_SEQUENCE_CHECK},
                    tenant_id TEXT NOT NULL, request_id TEXT NOT NULL,
                    state TEXT NOT NULL CHECK (state IN ('applied', 'failed', 'unknown')),
                    reason TEXT NOT NULL,
                    stuck INTEGER NOT NULL CHECK (stuck IN (0, 1) AND (stuck = 0 OR state = 'unknown')),
                    timestamp TEXT NOT NULL, key_id TEXT NOT NULL, mac TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS action_outcome_reconciliation_terminal
                ON action_outcome_reconciliation (tenant_id, request_id)
                WHERE state IN ('applied', 'failed');
                CREATE UNIQUE INDEX IF NOT EXISTS action_outcome_reconciliation_conflict
                ON action_outcome_reconciliation (tenant_id, request_id)
                WHERE reason = 'outcome_conflict';
                CREATE TRIGGER IF NOT EXISTS action_outcome_reconciliation_no_update
                BEFORE UPDATE ON action_outcome_reconciliation
                BEGIN SELECT RAISE(ABORT, 'Append-only reconciliation'); END;
                CREATE TRIGGER IF NOT EXISTS action_outcome_reconciliation_no_delete
                BEFORE DELETE ON action_outcome_reconciliation
                BEGIN SELECT RAISE(ABORT, 'Append-only reconciliation'); END;
                CREATE TRIGGER IF NOT EXISTS action_outcome_reconciliation_no_replace
                BEFORE INSERT ON action_outcome_reconciliation
                WHEN EXISTS (SELECT 1 FROM action_outcome_reconciliation WHERE sequence = NEW.sequence)
                BEGIN SELECT RAISE(ABORT, 'Append-only reconciliation'); END;
            """)
            # No in-place migration: a journal with another layout (an earlier draft) is refused.
            columns = tuple(row[1] for row in db.execute("PRAGMA table_info(action_outcome_reconciliation)"))
            sql = db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' "
                             "AND name = 'action_outcome_reconciliation'").fetchone()[0]
        db.close()
        if columns != _COLUMNS or _SEQUENCE_CHECK not in sql:
            raise ValueError("Reconciliation journal has an unexpected schema")
        self._reset()

    def reconcile(self, request_ids: tuple[str, ...] | None = None) -> tuple[ReconciledOutcome, ...]:
        """Reconcile this tenant's admissions, or the named ones, in admission order.

        All entries of a run commit together; a refusal writes nothing.
        """
        with self._lock:
            try:
                now = self._clock()
            except Exception:
                now = None
            if not valid_instant(now):
                raise ReconciliationRefused("clock_unavailable")
            admissions = self._admissions()
            if request_ids is None:
                selected = list(admissions)
            else:
                if type(request_ids) is not tuple or not all(
                        type(rid) is str and rid in admissions for rid in request_ids):
                    raise ReconciliationRefused("unknown_request")
                selected = list(dict.fromkeys(request_ids))
            db = sqlite3.connect(self._uri, uri=True, timeout=DB_BUSY_TIMEOUT_SECONDS)
            try:
                # Load-bearing: under the write lock no other run sits between its pending anchor
                # write and its COMMIT, so resolving a pending head here cannot undo a live run's.
                db.execute("BEGIN IMMEDIATE")
                self._verify(db)
            finally:
                db.close()  # Rolls back; nothing was written.
            self._check_clock(admissions, now)  # Before any read-back or write.
            self._check_thresholds(admissions, selected)
            planned = {}
            for rid in selected:
                if not self._is_settled(rid):
                    outcome = self._store.outcome_for(self._tenant, rid)
                    planned[rid] = self._decide(admissions[rid], outcome, now)
            return self._commit(admissions, selected, planned, now)

    # ------------------------------------------------------------------ internals
    def _admissions(self) -> dict[str, ActionAudit]:
        found: dict[str, ActionAudit] = {}
        for audit in self._store.audit_log():
            if audit.tenant_id != self._tenant or audit.decision == "deny":
                continue
            if audit.request_id in found or not _identifier(audit.request_id):
                raise ReconciliationRefused("audit_inconsistent")
            found[audit.request_id] = audit
        return found

    def _is_settled(self, request_id: str) -> bool:
        latest = self._latest.get(request_id)
        return latest is not None and (latest.state in _TERMINAL or latest.reason == "outcome_conflict")

    def _check_clock(self, admissions: dict[str, ActionAudit], now: datetime) -> None:
        """Refuse the whole run on a backwards clock."""
        if any(now < audit.timestamp for audit in admissions.values()) or any(
                now < entry.timestamp for entry in self._latest.values()):
            raise ReconciliationRefused("clock_unavailable")

    def _check_thresholds(self, admissions: dict[str, ActionAudit], selected: list[str]) -> None:
        """Refuse the whole run when a request it would decide has no configured stuck threshold.

        A request already journaled as final or in conflict needs no threshold, so removing
        an action's setting never blocks the tenant on those entries. A request not yet
        journaled final still needs one, even when its recorded outcome is final.
        """
        missing = tuple(rid for rid in selected if not self._is_settled(rid) and not (
            type(admissions[rid].action_id) is str and admissions[rid].action_id in self._stuck_after))
        if missing:
            raise ReconciliationRefused("stuck_threshold_missing", missing)

    def _conflicts(self) -> list[str]:
        conflicts = []
        for rid, entry in self._latest.items():
            if entry.state in _TERMINAL:
                outcome = self._store.outcome_for(self._tenant, rid)
                if outcome is not None and outcome.status in _TERMINAL and outcome.status != entry.state:
                    conflicts.append(rid)
        return conflicts

    def _decide(self, audit: ActionAudit, outcome: ActionOutcome | None, now: datetime) -> tuple[str, str]:
        if outcome is not None and outcome.status in _TERMINAL:
            return outcome.status, "recorded"
        state, reason = self._read_back(audit)
        if state == "failed" and now - audit.timestamp < self._handler_deadline:
            return "unknown", "handler_in_flight"  # An in-flight effect may still commit.
        return state, reason

    def _read_back(self, audit: ActionAudit) -> tuple[str, str]:
        binding = self._store.admission_key(self._tenant, audit.request_id)
        if binding is None or audit.submitter is None or binding[0] != audit.submitter.id:
            return "unknown", "admission_unbound"
        submitter_id, key = binding
        try:
            readback = self._read(self._tenant, submitter_id, key)
        except Exception:
            return "unknown", "reader_error"
        if type(readback) is not EngineReadback:
            return "unknown", "readback_invalid"
        if (readback.tenant_id, readback.submitter_id, readback.idempotency_key) != (self._tenant, submitter_id, key):
            return "unknown", "readback_mismatch"
        if readback.state == "applied":
            bound = (type(readback.request_id) is str and readback.request_id == audit.request_id
                     and type(readback.payload_hash) is str and type(audit.payload_hash) is str
                     and hmac.compare_digest(readback.payload_hash.encode(), audit.payload_hash.encode()))
            return ("applied", "readback") if bound else ("unknown", "readback_mismatch")
        if readback.state == "not_applied":
            clean = readback.request_id is None and readback.payload_hash is None
            return ("failed", "readback") if clean else ("unknown", "readback_mismatch")
        if readback.state == "pending":
            return "unknown", "readback_pending"
        return "unknown", "readback_invalid"

    def _commit(
        self, admissions: dict[str, ActionAudit], selected: list[str],
        planned: dict[str, tuple[str, str]], now: datetime,
    ) -> tuple[ReconciledOutcome, ...]:
        db = sqlite3.connect(self._uri, uri=True, timeout=DB_BUSY_TIMEOUT_SECONDS)
        saved = (self._sequence, self._prev, self._prev_key_id, dict(self._latest))
        try:
            with db:  # On an error its exit rolls back; the COMMIT itself is explicit (`_commit_journal`).
                db.execute("BEGIN IMMEDIATE")
                self._verify(db)  # Entries a concurrent run appended since the first check.
                saved = (self._sequence, self._prev, self._prev_key_id, dict(self._latest))
                self._check_clock(admissions, now)
                for rid in self._conflicts():
                    self._insert(db, rid, "unknown", "outcome_conflict", True, now)
                conflict_open = any(e.reason == "outcome_conflict" for e in self._latest.values())
                results = []
                for rid in selected:
                    latest = self._latest.get(rid)
                    if self._is_settled(rid):
                        results.append(ReconciledOutcome(self._tenant, rid, latest.state, latest.reason, latest.stuck))
                        continue
                    state, reason = planned[rid]
                    outcome = self._store.outcome_for(self._tenant, rid)  # A recorded final outcome wins.
                    if outcome is not None and outcome.status in _TERMINAL:
                        state, reason = outcome.status, "recorded"
                    elif state == "failed" and conflict_open:
                        state, reason = "unknown", "conflict_hold"
                    # Human floor: escalate once, never retry or release the claim.
                    stuck_after = self._stuck_after[admissions[rid].action_id]  # Checked before any read-back.
                    stuck = state == "unknown" and now - admissions[rid].timestamp >= stuck_after
                    if latest is None or state in _TERMINAL or reason != latest.reason or (stuck and not latest.stuck):
                        self._insert(db, rid, state, reason, stuck, now)
                    results.append(ReconciledOutcome(self._tenant, rid, state, reason, stuck))
                pending = self._set_pending(saved[0], saved[1])  # Phase one, last step before COMMIT.
                self._commit_journal(db)  # Explicit, so a busy COMMIT is retried, not rolled back.
        except sqlite3.IntegrityError:
            self._sequence, self._prev, self._prev_key_id, self._latest = saved
            raise ReconciliationRefused("journal_tampered") from None
        except Exception:
            self._sequence, self._prev, self._prev_key_id, self._latest = saved
            raise
        finally:
            db.close()
        if pending is not None:
            self._promote(*pending)  # Phase two; outside the restore path, the rows are durable.
        return tuple(results)

    def _commit_journal(self, db: sqlite3.Connection) -> None:
        """COMMIT, retried a bounded number of times while SQLite answers SQLITE_BUSY.

        A busy COMMIT (a reader still open in rollback-journal mode) keeps the transaction open,
        so a retry commits the same rows. The attempts share one database wait, so the write
        lock is held no longer than a single COMMIT would hold it and admissions on this database
        are not stalled longer. Any other failure, or the last busy one, is refused as
        `journal_commit_failed`. A busy failure rolls back; after any other COMMIT error the
        outcome may be unclear, and the next run resolves the pending anchor either way.
        """
        db.execute(f"PRAGMA busy_timeout = {int(DB_BUSY_TIMEOUT_SECONDS * 1000) // _COMMIT_ATTEMPTS}")
        for attempt in range(1, _COMMIT_ATTEMPTS + 1):
            try:
                db.execute("COMMIT")
                return
            except sqlite3.Error as error:
                busy = getattr(error, "sqlite_errorname", "") == "SQLITE_BUSY" and db.in_transaction
                if not busy or attempt == _COMMIT_ATTEMPTS:
                    raise ReconciliationRefused("journal_commit_failed") from None

    def _set_pending(self, sequence: int, mac: str) -> tuple[JournalHead | None, JournalHead] | None:
        """Phase one: mark the new head pending on the anchor that vouches for the verified head.

        Any failure rolls the run back. A write that was stored but whose reply was lost leaves a
        pending head that the next run clears, because the journal still ends at the committed head.
        """
        if self._sequence == sequence:
            return None  # Nothing appended.
        committed = JournalHead(sequence, mac) if sequence else None
        new = JournalHead(self._sequence, self._prev)
        if not self._compare_and_set(AnchorState(committed), AnchorState(committed, new)):
            raise ReconciliationRefused("journal_tampered")  # The anchor moved without the journal.
        return committed, new

    def _promote(self, committed: JournalHead | None, new: JournalHead) -> None:
        """Phase two, after COMMIT. Best effort: the rows are durable, so a refusal would be false.

        A store failure, or a lost race with another run, leaves or finds the pending head
        resolved by the next run under the write lock (`_check_anchor`). Either failure is logged
        at WARNING with the reason code and the two head sequences only: never a MAC, a head or
        state object (their repr holds the MAC), or the store's exception or traceback.
        """
        committed_sequence = committed.sequence if committed is not None else 0
        try:
            promoted = self._compare_and_set(AnchorState(committed, new), AnchorState(new))
        except ReconciliationRefused as refusal:
            reason = refusal.args[0]
        else:
            if promoted:
                return
            reason = "anchor_conflict"
        logger.warning(
            "journal head anchor promote failed (%s): pending sequence %d, committed sequence %d; "
            "the next run resolves the pending head",
            reason, new.sequence, committed_sequence,
        )

    def _compare_and_set(self, expected: AnchorState, new: AnchorState) -> bool:
        try:
            return self._anchor.compare_and_set(expected, new) is True
        except Exception:
            raise ReconciliationRefused("anchor_unavailable") from None

    def _read_anchor(self) -> AnchorState:
        try:
            state = self._anchor.read_anchor()
        except Exception:
            raise ReconciliationRefused("anchor_unavailable") from None
        if not valid_state(state):
            raise ReconciliationRefused("anchor_unavailable")
        return state

    def _check_anchor(self) -> None:
        """Refuse unless the anchor's committed head equals the verified head; resolve a pending head first.

        Called only under the database write lock (both `_verify` callers hold BEGIN IMMEDIATE),
        so no other run sits between its pending write and its COMMIT. A pending head equal to the
        journal head rolls forward (its COMMIT happened); a committed head equal to the journal head
        clears the pending one (its COMMIT never happened); anything else is tampering. An empty
        journal needs no anchor.
        """
        head = JournalHead(self._sequence, self._prev) if self._sequence else None
        state = self._read_anchor()
        if state.pending is not None:
            if _same_head(state.pending, head):
                resolved = AnchorState(state.pending)
            elif _same_head(state.committed, head):
                resolved = AnchorState(state.committed)
            else:
                raise ReconciliationRefused("journal_tampered")  # Matches neither head.
            if self._compare_and_set(state, resolved):
                state = resolved
            else:  # Only the committing run's own promote may have won the race.
                state = self._read_anchor()
                if state.pending is not None:
                    raise ReconciliationRefused("journal_tampered")
        if not _same_head(state.committed, head):
            raise ReconciliationRefused("journal_tampered")  # Shorter, longer, wiped, rewritten or unanchored.

    def _insert(self, db: sqlite3.Connection, rid: str, state: str, reason: str, stuck: bool, now: datetime) -> None:
        sequence = self._sequence + 1
        fields = (self._tenant, rid, state, reason, int(stuck), now.isoformat(), self._key_id)
        mac = self._mac(sequence, fields)
        db.execute("INSERT INTO action_outcome_reconciliation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (sequence, *fields, mac))
        self._sequence, self._prev, self._prev_key_id = sequence, mac, self._key_id
        self._latest[rid] = _Entry(state, reason, stuck, now)

    def _reset(self) -> None:
        self._sequence, self._prev, self._prev_key_id = 0, "", None
        self._latest: dict[str, _Entry] = {}

    def _mac(self, sequence: int, fields: tuple) -> str:
        """HMAC with the key the entry's own key id names; the key id is inside the MAC."""
        tenant_id, request_id, state, reason, stuck, timestamp, key_id = fields
        body = canonical_json({
            "prev": self._prev, "sequence": sequence, "tenant_id": tenant_id, "request_id": request_id,
            "state": state, "reason": reason, "stuck": stuck, "timestamp": timestamp, "key_id": key_id,
        })
        return hmac.new(self._keys[key_id], body, sha256).hexdigest()

    def _verify(self, db: sqlite3.Connection) -> None:
        """Check the chain across every tenant's entries; act only on this tenant's.

        Every row in the table is verified in sequence order from 1..n, so a gap,
        a duplicate, a sequence <= 0 or a shrinkage from an earlier check is refused.
        Each row is checked with the key its key id names. Each id is one unbroken run,
        an id never returns once the chain left it, and nothing follows the current key's
        run. A retired key verifies only rows up to its sealed `last_sequence`, and the row
        there must carry its id and sealed MAC, so a leaked retired key cannot add or replace
        a later entry, and the journal cannot be cut back below a seal. The head must equal
        the external anchor's committed head once any pending head is resolved (design note
        section 7 item 6, `_check_anchor`), so deleting, adding or rewriting
        the newest entries, or restoring an older copy, is refused by a fresh instance too.
        """
        floor = self._sequence
        saved = (self._sequence, self._prev, self._prev_key_id, dict(self._latest))
        self._reset()
        used: set[object] = set()
        sealed: set[str] = set()
        try:
            rows = db.execute(
                "SELECT sequence, tenant_id, request_id, state, reason, stuck, timestamp, key_id, mac "
                "FROM action_outcome_reconciliation ORDER BY sequence"
            ).fetchall()
            for sequence, tenant_id, request_id, state, reason, stuck, timestamp, key_id, mac in rows:
                fields = (tenant_id, request_id, state, reason, stuck, timestamp, key_id)
                if key_id != self._prev_key_id:
                    if key_id in used or self._prev_key_id == self._key_id:
                        raise ReconciliationRefused("journal_tampered")
                    used.add(key_id)
                if (sequence != self._sequence + 1
                        or not all(type(v) is str
                                   for v in (tenant_id, request_id, state, reason, timestamp, key_id, mac))
                        or key_id not in self._keys
                        or (key_id in self._seals and sequence > self._seals[key_id][0])
                        or reason not in _REASONS or type(stuck) is not int or stuck not in (0, 1)
                        or not hmac.compare_digest(mac.encode(), self._mac(sequence, fields).encode())):
                    raise ReconciliationRefused("journal_tampered")
                try:
                    instant = datetime.fromisoformat(timestamp)
                except ValueError:
                    instant = None
                if not valid_instant(instant):
                    raise ReconciliationRefused("journal_tampered")
                if key_id in self._seals and sequence == self._seals[key_id][0]:
                    if not hmac.compare_digest(mac.encode(), self._seals[key_id][1].encode()):
                        raise ReconciliationRefused("journal_tampered")
                    sealed.add(key_id)
                self._sequence, self._prev, self._prev_key_id = sequence, mac, key_id
                if tenant_id == self._tenant:
                    self._latest[request_id] = _Entry(state, reason, bool(stuck), instant)
            if self._sequence < floor or sealed != set(self._seals):  # A sealed entry is missing.
                raise ReconciliationRefused("journal_tampered")
            self._check_anchor()
        except Exception:
            self._sequence, self._prev, self._prev_key_id, self._latest = saved
            raise
