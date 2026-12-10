"""Durable, append-only admission and audit journal for guarded business actions."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Callable


@dataclass(frozen=True)
class Principal:
    """Identity and current roles resolved by the trusted tenant authority."""

    id: str
    kind: str
    roles: frozenset[str]
    owner_id: str | None = None


@dataclass(frozen=True)
class ActionAudit:
    """One write-ahead authorization decision. Payloads and session credentials stay out."""

    tenant_id: str | None
    request_id: str | None
    action_id: str | None
    action_version: int | None
    table_version: str | None
    payload_hash: str | None
    drafter: Principal | None
    submitter: Principal | None
    approvers: tuple[Principal, ...]
    timestamp: datetime
    decision: str
    reason: str
    break_glass: bool = False
    # Q-41, Q-563: the sole owner approved their own request or their own agent's draft (review report input).
    self_approved: bool = False


@dataclass(frozen=True)
class ActionOutcome:
    """One observed effect outcome for an admitted tenant request."""

    tenant_id: str
    request_id: str
    status: str
    timestamp: datetime


def _serialize(value: object) -> list[str] | str:
    if isinstance(value, frozenset):
        return sorted(value)
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError("Invalid audit value")


def _principal(value: dict | None) -> Principal | None:
    return Principal(**{**value, "roles": frozenset(value["roles"])}) if value else None


def valid_instant(value: object) -> bool:
    """Only accept timezone-aware clock and expiry values."""
    return type(value) is datetime and value.utcoffset() is not None


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
# ERP-034: report filter columns SQLite computes from each stored snapshot. They are VIRTUAL, so a row can never
# disagree with its own record, a plain `INSERT ... VALUES (sequence, record)` still names two columns, and
# building the index covers rows written before ERP-034 (or by older code) without any UPDATE.
_REPORT_COLUMNS = (
    ("report_tenant_id", "TEXT", "CASE WHEN json_valid(record) THEN json_extract(record, '$.tenant_id') END"),
    # 1 for a flagged allow; -1 for a snapshot that is not JSON, so opening an old file never fails on it and the
    # report still raises on it instead of skipping it.
    ("report_self_approved", "INTEGER",
     "CASE WHEN NOT json_valid(record) THEN -1 WHEN json_extract(record, '$.decision') = 'allow' "
     "AND json_extract(record, '$.self_approved') = 1 THEN 1 ELSE 0 END"),
    # Epoch milliseconds, NULL when SQLite cannot read the instant. It only narrows the candidates: the exact
    # aware-datetime window is checked in Python after decoding.
    ("report_decided_ms", "INTEGER", "CASE WHEN json_valid(record) THEN CAST(round((julianday(json_extract("
     "record, '$.timestamp')) - 2440587.5) * 86400000.0) AS INTEGER) END"),
)
_MARGIN_MS = 2
# One tenant's self-approved allows near [since, until), theirs whose instant SQLite could not read, and any
# snapshot that is not JSON (decoding it raises, as before ERP-034).
_REPORT_SQL = (
    "SELECT sequence, record FROM action_policy_audit WHERE report_self_approved = 1 AND report_tenant_id = ? "
    "AND report_decided_ms >= ? AND report_decided_ms < ? "
    "UNION ALL SELECT sequence, record FROM action_policy_audit WHERE report_self_approved = 1 "
    "AND report_tenant_id = ? AND report_decided_ms IS NULL "
    "UNION ALL SELECT sequence, record FROM action_policy_audit WHERE report_self_approved = -1"
)


def _reportable_tenant(value: object) -> bool:
    """ERP-034: a tenant id the report accepts and `record()` may admit: non-blank text without NUL."""
    return type(value) is str and bool(value.strip()) and "\x00" not in value


def _millis(value: datetime) -> int:
    return (value - _EPOCH) // timedelta(milliseconds=1)


def _decode_audit(raw: str) -> "ActionAudit":
    """Decode one journal snapshot. Every read path goes through here (tests count calls)."""
    fields = json.loads(raw)
    fields["timestamp"] = datetime.fromisoformat(fields["timestamp"])
    fields["drafter"] = _principal(fields["drafter"])
    fields["submitter"] = _principal(fields["submitter"])
    fields["approvers"] = tuple(_principal(actor) for actor in fields["approvers"])
    return ActionAudit(**fields)


class ActionPolicyStore:
    """Use one server-owned database path shared by the engine workers.

    A committed allow reserves the request, idempotency key and every approval.
    On a crash or uncertain effect, reservations survive and require reconciliation.
    """

    def __init__(self, path: str | Path):
        if not path or str(path) == ":memory:":
            raise ValueError("Action policy requires durable storage")
        self._uri = Path(path).resolve().as_uri() + "?mode=rw"
        with sqlite3.connect(path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS action_policy_claims (
                    tenant_id TEXT NOT NULL, kind TEXT NOT NULL, claim TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, kind, claim)
                );
                CREATE TABLE IF NOT EXISTS action_policy_audit (
                    sequence INTEGER PRIMARY KEY, record TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS action_policy_audit_no_update
                BEFORE UPDATE ON action_policy_audit
                BEGIN SELECT RAISE(ABORT, 'Append-only audit'); END;
                CREATE TRIGGER IF NOT EXISTS action_policy_audit_no_delete
                BEFORE DELETE ON action_policy_audit
                BEGIN SELECT RAISE(ABORT, 'Append-only audit'); END;
                CREATE TRIGGER IF NOT EXISTS action_policy_audit_no_replace
                BEFORE INSERT ON action_policy_audit
                WHEN EXISTS (SELECT 1 FROM action_policy_audit WHERE sequence = NEW.sequence)
                BEGIN SELECT RAISE(ABORT, 'Append-only audit'); END;
                CREATE TABLE IF NOT EXISTS action_policy_outcomes (
                    tenant_id TEXT NOT NULL, request_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('applied', 'failed', 'unknown')),
                    timestamp TEXT NOT NULL, PRIMARY KEY (tenant_id, request_id)
                );
                CREATE TRIGGER IF NOT EXISTS action_policy_outcomes_no_update
                BEFORE UPDATE ON action_policy_outcomes
                BEGIN SELECT RAISE(ABORT, 'Append-only outcome'); END;
                CREATE TRIGGER IF NOT EXISTS action_policy_outcomes_no_delete
                BEFORE DELETE ON action_policy_outcomes
                BEGIN SELECT RAISE(ABORT, 'Append-only outcome'); END;
                CREATE TRIGGER IF NOT EXISTS action_policy_outcomes_no_replace
                BEFORE INSERT ON action_policy_outcomes
                WHEN EXISTS (SELECT 1 FROM action_policy_outcomes
                             WHERE tenant_id = NEW.tenant_id AND request_id = NEW.request_id)
                BEGIN SELECT RAISE(ABORT, 'Append-only outcome'); END;
                -- ERP-029: binds each admitted request to its idempotency key for read-back.
                CREATE TABLE IF NOT EXISTS action_policy_admission_keys (
                    tenant_id TEXT NOT NULL, request_id TEXT NOT NULL,
                    submitter_id TEXT NOT NULL, idempotency_key TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, request_id),
                    UNIQUE (tenant_id, submitter_id, idempotency_key)
                );
                CREATE TRIGGER IF NOT EXISTS action_policy_admission_keys_no_update
                BEFORE UPDATE ON action_policy_admission_keys
                BEGIN SELECT RAISE(ABORT, 'Append-only admission key'); END;
                CREATE TRIGGER IF NOT EXISTS action_policy_admission_keys_no_delete
                BEFORE DELETE ON action_policy_admission_keys
                BEGIN SELECT RAISE(ABORT, 'Append-only admission key'); END;
                CREATE TRIGGER IF NOT EXISTS action_policy_admission_keys_no_replace
                BEFORE INSERT ON action_policy_admission_keys
                WHEN EXISTS (SELECT 1 FROM action_policy_admission_keys WHERE tenant_id = NEW.tenant_id
                             AND (request_id = NEW.request_id OR (submitter_id = NEW.submitter_id
                                  AND idempotency_key = NEW.idempotency_key)))
                BEGIN SELECT RAISE(ABORT, 'Append-only admission key'); END;
            """)
            # ERP-034: add the report's generated columns and their index once; the index build reads existing
            # rows, the append-only triggers stay as they are. BEGIN IMMEDIATE serialises workers opening the file.
            db.execute("BEGIN IMMEDIATE")
            present = {row[1] for row in db.execute("PRAGMA table_xinfo(action_policy_audit)")}
            for name, kind, expression in _REPORT_COLUMNS:
                if name not in present:
                    db.execute(f"ALTER TABLE action_policy_audit ADD COLUMN {name} {kind} "
                               f"GENERATED ALWAYS AS ({expression}) VIRTUAL")
            db.execute("CREATE INDEX IF NOT EXISTS action_policy_audit_self_approved ON action_policy_audit "
                       "(report_self_approved, report_tenant_id, report_decided_ms)")
        db.close()

    @classmethod
    def open_read_only(cls, path: str | Path) -> "ActionPolicyStore":
        """ERP-034: open an existing journal for reports only, never creating, migrating or writing it.

        Raises unless the file is a SQLite database whose audit table has the report columns, so an empty,
        foreign or not-yet-migrated file is never reported as "nothing self-approved". Every later write fails.
        """
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        try:
            db = sqlite3.connect(uri, uri=True)
            try:
                columns = {row[1] for row in db.execute("PRAGMA table_xinfo(action_policy_audit)")}
            finally:
                db.close()
        except sqlite3.Error as exc:
            raise ValueError("Action-policy journal cannot be read") from exc
        if not {name for name, _, _ in _REPORT_COLUMNS} <= columns:
            raise ValueError("File is not an action-policy journal with report columns")
        store = cls.__new__(cls)
        store._uri = uri
        return store

    def record(
        self, audit: ActionAudit, idempotency_key: str | None, approvals: tuple[str, ...],
        *, expires_at: datetime | None, clock: Callable[[], datetime],
    ) -> ActionAudit:
        """Commit the decision and its replay claims together, downgrading collisions and bad tenant ids to denials."""
        if audit.decision != "deny" and not _reportable_tenant(audit.tenant_id):
            # ERP-034: never admit a tenant id the report would refuse; journal a deny with a null tenant instead
            # (no claim, no key). NULL in the report column equals no report tenant.
            audit = replace(audit, decision="deny", reason="invalid_tenant_id", tenant_id=None, break_glass=False,
                            self_approved=False)
        elif isinstance(audit.tenant_id, str) and "\x00" in audit.tenant_id:
            # Some SQLite versions cut json_extract at NUL, so a raw id would put another tenant's id in the report
            # column: a deny stores a null tenant too.
            audit = replace(audit, tenant_id=None, break_glass=False, self_approved=False)
        db = sqlite3.connect(self._uri, uri=True)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if audit.decision != "deny":
                    # Check time again after waiting for a concurrent admission's write lock.
                    try:
                        now = clock()
                        if not valid_instant(now) or now < audit.timestamp:
                            raise ValueError("Untrusted clock")
                        audit = replace(audit, timestamp=now)
                        if expires_at is not None and now >= expires_at:
                            audit = replace(audit, decision="deny", reason="expired", break_glass=False,
                                            self_approved=False)
                    except Exception:
                        audit = replace(audit, decision="deny", reason="clock_unavailable", break_glass=False,
                                        self_approved=False)
                if audit.decision != "deny":
                    assert audit.submitter is not None
                    keys = [("request", audit.request_id), ("idempotency", json.dumps(
                        [audit.submitter.id, idempotency_key])),
                        *(("approval", approval) for approval in approvals)]
                    db.execute("SAVEPOINT claims")
                    for kind, key in keys:
                        inserted = db.execute(
                            "INSERT INTO action_policy_claims VALUES (?, ?, ?) "
                            "ON CONFLICT (tenant_id, kind, claim) DO NOTHING",
                            (audit.tenant_id, kind, key),
                        ).rowcount
                        if not inserted:
                            db.execute("ROLLBACK TO claims")
                            audit = replace(audit, decision="deny", reason="replay", break_glass=False,
                                            self_approved=False)
                            break
                    db.execute("RELEASE claims")
                if audit.decision != "deny":
                    db.execute(
                        "INSERT INTO action_policy_admission_keys VALUES (?, ?, ?, ?)",
                        (audit.tenant_id, audit.request_id, audit.submitter.id, idempotency_key),
                    )
                db.execute(
                    "INSERT INTO action_policy_audit (record) VALUES (?)",
                    (json.dumps(asdict(audit), default=_serialize),),
                )
            return audit
        finally:
            db.close()

    def audit_log(self) -> tuple[ActionAudit, ...]:
        """Read the immutable decision snapshots in append order for internal audit."""
        db = sqlite3.connect(self._uri, uri=True)
        try:
            return tuple(_decode_audit(raw) for (raw,) in db.execute(
                "SELECT record FROM action_policy_audit ORDER BY sequence"))
        finally:
            db.close()

    def self_approved_report(self, tenant_id: str, since: datetime, until: datetime) -> tuple[ActionAudit, ...]:
        """Q-41, Q-563 review report input: one tenant's self-approved allows with since <= time < until.

        Read-only, from the persisted journal, ordered by decision time (append order breaks ties).
        Records are the stored audit snapshots, so no payload fields beyond the audit's own. Fails closed:
        a blank, non-text or NUL-containing tenant, a non-aware instant or a window with since >= until raises
        ValueError, and any journal row that is not JSON raises instead of being skipped.
        ERP-034: SQL picks rows by the indexed flag, tenant and time columns before any decode, so only this
        tenant's self-approved allows near the window are decoded. A JSON row that cannot be decoded therefore
        raises only when it is such a candidate. Each candidate is checked again after decoding: one outside
        the exact window is dropped, one whose record disagrees with its columns raises.
        """
        if not (_reportable_tenant(tenant_id) and valid_instant(since) and valid_instant(until) and since < until):
            raise ValueError("Report needs a tenant and a non-empty window of aware instants")
        db = sqlite3.connect(self._uri, uri=True)
        try:
            rows = db.execute(_REPORT_SQL, (tenant_id, _millis(since) - _MARGIN_MS, _millis(until) + _MARGIN_MS,
                                            tenant_id)).fetchall()
        finally:
            db.close()
        selected = []
        for sequence, raw in rows:
            record = _decode_audit(raw)
            if not (record.tenant_id == tenant_id and record.decision == "allow" and record.self_approved is True):
                raise ValueError("Journal filter columns disagree with the record")
            if since <= record.timestamp < until:
                selected.append((record.timestamp, sequence, record))
        return tuple(record for _, _, record in sorted(selected, key=lambda item: item[:2]))

    def admission_key(self, tenant_id: str, request_id: str) -> tuple[str, str] | None:
        """Return (submitter_id, idempotency_key) only while both admission claims exist."""
        db = sqlite3.connect(self._uri, uri=True)
        try:
            row = db.execute(
                "SELECT submitter_id, idempotency_key FROM action_policy_admission_keys "
                "WHERE tenant_id = ? AND request_id = ?", (tenant_id, request_id),
            ).fetchone()
            if row is None:
                return None
            claims = db.execute(
                "SELECT COUNT(*) FROM action_policy_claims WHERE tenant_id = ? AND "
                "((kind = 'request' AND claim = ?) OR (kind = 'idempotency' AND claim = ?))",
                (tenant_id, request_id, json.dumps(list(row))),
            ).fetchone()[0]
            return (row[0], row[1]) if claims == 2 else None
        finally:
            db.close()

    def record_outcome(self, tenant_id: str, request_id: str, status: str) -> None:
        """Append an outcome only for an admitted request, preserving all replay claims."""
        if isinstance(tenant_id, str) and "\x00" in tenant_id:
            raise ValueError("Tenant id contains NUL; no outcome recorded")
        db = sqlite3.connect(self._uri, uri=True)
        try:
            with db:
                inserted = db.execute(
                    "INSERT INTO action_policy_outcomes (tenant_id, request_id, status, timestamp) "
                    "SELECT tenant_id, claim, ?, ? FROM action_policy_claims "
                    "WHERE tenant_id = ? AND kind = 'request' AND claim = ?",
                    (status, datetime.now(timezone.utc).isoformat(), tenant_id, request_id),
                ).rowcount
                if inserted != 1:
                    raise ValueError("Outcome requires a request claim")
        finally:
            db.close()

    def outcome_for(self, tenant_id: str, request_id: str) -> ActionOutcome | None:
        """Read the recorded outcome, if any, for a request in the given tenant."""
        db = sqlite3.connect(self._uri, uri=True)
        try:
            row = db.execute(
                "SELECT status, timestamp FROM action_policy_outcomes WHERE tenant_id = ? AND request_id = ?",
                (tenant_id, request_id),
            ).fetchone()
            return ActionOutcome(tenant_id, request_id, row[0], datetime.fromisoformat(row[1])) if row else None
        finally:
            db.close()
