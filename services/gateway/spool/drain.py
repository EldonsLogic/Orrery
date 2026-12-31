"""PLT-028 slice 4: the local half of leaving `failed_closed` (gateway-audit-spool.md 7.4 steps 1 and 2; 4.7, 4.8, 6.8).

`drain(...)` is a separate, forwarder-only entry, never wired into a start. It takes the file's `flock` and, for the
`tenant` file, the late lock, and holds both for the whole run, so it never runs beside a live start (a start takes the
same two, in the same order); either one held: refused by name. It opens nothing before the checks of `file_guard`
(through `late_start`), reads with `readonly_shm=1` too, and writes nothing to either file or any side file (7.4 step 1,
preserve). Every read comes first; only then is anything handed to the sender, so a read that fails hands nothing.

What it hands on (7.4 step 2). Each item names its row with `row`, the same on every run whatever the row is judged to
be (instance, stream, source table, `seq` for `records`, a digest of every column read), and has a `key` that adds the
verdict (kind and flags): a run killed and run again hands each item again under the same key, and a later run that
judges a row better (a key that loads now, a late file read now) hands it under a new key the store has not seen, with
`row` linking the two (fix round 1, M1; what the store matches on: runbook "Leaving `failed_closed`" step 6):
- `record`: the rows of `records` verified from the anchor, up to the last verifiable `seq` (the prefix walk below),
  never a row at or under the anchor; the anchor is compared with the store's checkpoint (4.7), and after a mismatch,
  by its marker or found now, only rows up to the store's watermark;
- `late`: the late rows `check_late_file` believes (MAC under a key of this tenant file). One whose equal twin is a
  verified record is held back (one record); one whose twin differs goes too, flagged; one whose twin is not verified
  goes, flagged, and the twin goes as evidence;
- `unknown`: each verified open row with no believed late outcome, `unknown_after_failed_closed` (Q-633 decides how the
  store marks it);
- `evidence`: every row that does not verify (and every row after the first that does not), flagged with why, to the
  platform stream only (SEC-008), never as a record and never to a tenant.
Routing (6.8): `security` rows, rows with `tenant_id = ''` and every `preauth` row go to the platform stream; other
verified rows to the tenant's audit, late rows flagged as late (a late `security` outcome, Q-910 (a), to the platform).

Stricter readings where the spec is silent (the questions: docs/runbooks/gateway-audit-spool-markers.md, "Leaving
`failed_closed`", the paragraph after step 7): a `.corrupt` file is not drained (7.3 keeps it for forensics); after a
4.7 mismatch late rows are evidence too (they have no `seq` under the watermark); a local chain at the store's
watermark that differs leaves nothing verifiable; the run is audited to the platform stream by a verified spool-admin
with step-up, as `reconcile_missing` (6.8), and refused if the start cannot be told. The last three, and "keep both,
linked, show the better one" for the store: partner yes (2026-12-27), Eldon open (late rows after a mismatch are read
as part of the partner's rule (a), an inference not yet confirmed); the `.corrupt` file is still asked.
"""
from __future__ import annotations

from collections import Counter
import contextlib
from dataclasses import dataclass, field
import fcntl
import hashlib
import hmac
import os
import sqlite3
import stat
from typing import Any, Callable, Mapping, Protocol

from .compare import LocalSnapshot, compare_snapshot
from .constants import (
    CHAIN_ZERO, CORRUPT_MARKER_SUFFIX, FAILED_MARKER_SUFFIX, FILE_NAMES, INSTANCE_ID_MAX_BYTES, INTEGRITY_CHECK,
    KEY_ROTATION_NEW_KEY_FIELD, LATE_FILE_NAME, LOCK_SUFFIX, MALFORMED_PLACEHOLDER, MISSING_PAGE_ID_CHARS,
    MISSING_PAGE_IDS, STOP_MARKER_INFIX,
)
from .crypto import KeyProvider, KeyRing, KeyUnavailable, canonical_body, chain_next, key_id_ok, parse_body
from .errors import MainFileUnseen, StartInterrupted, sqlite_primary
from .file_guard import files_digest, look_all
from .late import _holds, _same_row
from .late_start import LateCheck, LateRefused, _take_late_lock, _tenant_view, check_late_file
from .recovery import _check_record_binding, _Fail, check_open_row_binding, check_open_row_mac
from .reconcile import PlatformOperator, _staff_subject
from .schema import SCHEMA_SQL, expected_schema
from .store import MISMATCH, AuditStore, _sound

UNKNOWN_AFTER_FAILED_CLOSED = "unknown_after_failed_closed"
CAUSES = ("failed_closed", MISMATCH, "key_missing")  # 7.4 and 4.8: why the instance's files take the exit
AUDIT_EVENT = "spool_drain"
_TEXT = (1, 2, 3, 4, 5)  # phase, audit_id, tenant_id, key_id, audit_class of a `records` row read as bytes


class DrainRefused(Exception):
    """Nothing was handed on (a refusal before the first item). `reason` names why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class DrainItem:
    kind: str  # record, late, unknown or evidence
    key: str  # the same on every run for the same row and verdict: `row`, kind and flags
    route: str  # tenant or platform (6.8)
    audit_id: str | None = None
    tenant_id: str | None = None
    seq: int | None = None
    body: bytes | None = None
    flags: tuple[str, ...] = ()
    raw: tuple = ()  # evidence only: the columns as read
    row: str = ""  # the row, whatever the verdict: links the items of one row across runs (M1)
    chain: bytes | None = None  # records only: the store matches them on instance, stream, seq, bytes (ADR-0069 2.8)


class DrainSender(Protocol):
    def hand(self, item: DrainItem) -> None:
        """Takes one item, or raises: the run stops there, and a rerun hands every item again with the same key (the
        same key is the same item; a better verdict on the same `row` comes under another key)."""


@dataclass
class DrainReport:
    handed: Counter = field(default_factory=Counter)  # kind: how many
    held_back: Counter = field(default_factory=Counter)  # why: how many
    verified_through: int = 0  # the last `seq` handed as a record (the anchor if none)
    limit: str = ""  # why verification ends there
    late: str = ""  # absent, rows, or why the late file was not read
    missing: list[str] = field(default_factory=list)  # verified write-through intents with no outcome anywhere
    notes: list[str] = field(default_factory=list)
    stopped: str = ""  # why the run stopped before its last item; "" if it handed every item
    finish_audited: bool = False
    tail: str = ""  # the file's -wal: ends_at_commit, unread_bytes, no_commit or not_walked (M3)
    late_tail: str = ""  # the late -wal, the same words; "" if the late file was not read (slice 5)
    late_limit: str = ""  # reached (rows at or over the 7.4 bound) or not_reached; "" if the late file was not read
    store: str = ""  # the 4.7 comparison: agrees, no_store_checkpoint, mismatch_now, marker or not_compared
    instance_id: str = ""  # slice 7: which files this report is about, for the destroy (7.4 step 3)
    stream: str = ""
    files: str = ""  # `file_guard.files_digest` under the drain's locks after its reads; "" if it could not be taken

    def summary(self) -> str:
        handed = ", ".join(f"{self.handed[k]} {k}" for k in ("record", "late", "unknown", "evidence"))
        held = ", ".join(f"{n} {why}" for why, n in sorted(self.held_back.items())) or "none"
        text = (f"handed on: {handed}; held back: {held}; records verified through seq {self.verified_through} "
                f"({self.limit}); late file: {self.late}")
        if self.missing:
            text += f"; verified write-through intents with no outcome, open row or late row: {_shown(self.missing)}"
        if self.notes:
            text += "; " + "; ".join(self.notes)
        if self.tail == "ends_at_commit":
            text += ("; the -wal ends at a readable commit (a log cut exactly at a commit would not show: only the "
                     "store can)")
        if self.late not in ("", "absent", "rows"):
            text += f"; the late file was NOT read ({self.late}): no late outcome is in this run"
        if self.late_tail == "ends_at_commit":
            text += "; the late -wal ends at a readable commit (a late log cut exactly at a commit would not show)"
        text += f"; STOPPED: {self.stopped}" if self.stopped else \
            f"; every row read was handed on or is counted as held back, {self.handed['evidence']} as unverified " \
            "evidence only"
        return text + ("" if self.finish_audited else "; the end of the run was NOT told to the platform stream")


def _shown(ids: list[str]) -> str:
    """Bounded as the page of the missing list (4.4 step 7); the report's `missing` has every id."""
    shown = ", ".join(repr(a[:MISSING_PAGE_ID_CHARS]) for a in ids[:MISSING_PAGE_IDS])
    return shown + (f" and {len(ids) - MISSING_PAGE_IDS} more" if len(ids) > MISSING_PAGE_IDS else "")


def drain(directory: str | os.PathLike[str], *, stream: str, instance_id: str, cause: str, keys: KeyProvider,
          store: AuditStore, sender: DrainSender, operator: PlatformOperator,
          platform_stream: Callable[[str, Mapping[str, Any]], None],
          clock: Callable[[], str] | None = None) -> DrainReport:
    """One drain run. Raises `DrainRefused` with nothing handed on; else returns the report (`stopped` if the sender
    refused an item). Every run, refused or not, goes to `platform_stream` with its operator, instance, stream and time
    (`clock`, UTC text as the spool's; M2, as `reconcile_missing`); a start that cannot be told is refused."""
    if not callable(platform_stream):
        raise DrainRefused("drain_unaudited")
    from .spool import _utc_ms  # noqa: PLC0415 - the spool's clock, as `reconcile_missing` gets it
    op_id, now = getattr(operator, "operator_id", None), clock if callable(clock) else _utc_ms
    base = {"operator": op_id if _staff_subject(op_id) else MALFORMED_PLACEHOLDER,
            "instance_id": instance_id if _instance_ok(instance_id) else MALFORMED_PLACEHOLDER,
            "stream": stream if isinstance(stream, str) and stream in FILE_NAMES else MALFORMED_PLACEHOLDER,
            "cause": cause if cause in CAUSES else MALFORMED_PLACEHOLDER}

    def told(**fields: Any) -> None:
        platform_stream(AUDIT_EVENT, {**base, **fields, "ts": now()})  # the time of each event, not of the run

    try:
        why = _why_not(operator, stream, instance_id, cause, sender)
        if why is not None:
            raise DrainRefused(why)
        path = os.path.join(os.fspath(directory), FILE_NAMES[stream])
        with _locked(path, stream == "tenant"):
            marked = _entry(path, cause)
            try:
                told(outcome="started")
            except Exception as exc:  # noqa: BLE001 - an unaudited run hands on nothing
                raise DrainRefused("drain_unaudited") from exc
            items, report = _collect(path, stream, instance_id, cause, KeyRing(keys), store, marked)
            for item in items:
                try:
                    sender.hand(item)
                except Exception as exc:  # noqa: BLE001 - not taken: stop; a rerun hands the same keys again
                    report.stopped = f"the sender did not take item {sum(report.handed.values()) + 1} of " \
                                     f"{len(items)}: {type(exc).__name__}"
                    break
                report.handed[item.kind] += 1
            report.instance_id, report.stream = instance_id, stream
            with contextlib.suppress(OSError):  # no digest: a destroy refuses this report
                report.files = files_digest(path, _late_path(path) if stream == "tenant" else None)
            with contextlib.suppress(Exception):  # 6.8: the missing intents go to the platform stream (bounded)
                told(outcome="stopped" if report.stopped else "finished",
                     **{f"handed_{k}": n for k, n in report.handed.items()}, held_back=sum(report.held_back.values()),
                     verified_through=report.verified_through, log_tail=report.tail, store=report.store,
                     late_file=report.late or "not_for_this_stream", late_log_tail=report.late_tail or "not_read",
                     late_rows_limit=report.late_limit or "not_read",
                     missing_intents=len(report.missing),
                     missing_ids=[a[:MISSING_PAGE_ID_CHARS] for a in report.missing[:MISSING_PAGE_IDS]])
                report.finish_audited = True
            return report
    except DrainRefused as exc:
        if exc.reason != "drain_unaudited":
            with contextlib.suppress(Exception):
                told(outcome="refused", reason=exc.reason)
        raise
    except Exception as exc:  # an error no rule names: told too, never silent; the locks are released
        with contextlib.suppress(Exception):
            told(outcome="failed", reason=type(exc).__name__)
        raise


def _late_path(path: str) -> str:
    return os.path.join(os.path.dirname(path), LATE_FILE_NAME)


def _instance_ok(instance_id: Any) -> bool:
    """As a start checks it (`SpoolFile.open`): text, not empty, at most `INSTANCE_ID_MAX_BYTES` written in a body."""
    if not isinstance(instance_id, str) or not instance_id:
        return False
    try:
        return len(canonical_body([instance_id])) - 4 <= INSTANCE_ID_MAX_BYTES
    except ValueError:  # a lone surrogate
        return False


def _why_not(operator: Any, stream: Any, instance_id: Any, cause: Any, sender: Any) -> str | None:
    if not isinstance(operator, PlatformOperator) or not _staff_subject(operator.operator_id):
        return "drain_no_verified_operator"
    if operator.spool_admin is not True or operator.step_up is not True:
        return "drain_operator_not_spool_admin_with_step_up"
    if not isinstance(stream, str) or stream not in FILE_NAMES:
        return "drain_stream_unknown"
    if cause not in CAUSES:
        return "drain_cause_unknown"
    if not _instance_ok(instance_id):
        return "drain_instance_id_required"
    if not callable(getattr(sender, "hand", None)):
        return "drain_no_sender"
    return None


@contextlib.contextmanager
def _locked(path: str, with_late: bool):
    """The file's lock, then the late lock (the start's order), both for the whole run."""
    fds: list[int] = []
    try:
        fds.append(_take_lock(path + LOCK_SUFFIX))
        if with_late:
            late_lock = os.path.join(os.path.dirname(path), LATE_FILE_NAME) + LOCK_SUFFIX
            try:
                fds.append(_take_late_lock(late_lock))
            except StartInterrupted:
                raise DrainRefused("drain_late_locked") from None
            except LateRefused as exc:
                raise DrainRefused(f"drain_{exc.reason}") from None
            except MainFileUnseen:
                raise DrainRefused("drain_late_lock_unseen") from None
            if not _holds(fds[-1], late_lock):
                raise DrainRefused("drain_late_lock_replaced")
        yield
    finally:
        for fd in reversed(fds):
            with contextlib.suppress(OSError):
                os.close(fd)


def _take_lock(lock_path: str) -> int:
    try:
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    except OSError:
        raise DrainRefused("drain_lock_unseen") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise DrainRefused("drain_lock_not_regular")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not _holds(fd, lock_path):  # the path names another lock file now: a start would not see this one
            raise DrainRefused("drain_lock_replaced")
    except BlockingIOError:
        os.close(fd)
        raise DrainRefused("drain_file_locked") from None  # a live start or a serving instance holds it
    except DrainRefused:
        os.close(fd)
        raise
    except OSError:
        os.close(fd)
        raise DrainRefused("drain_lock_unseen") from None
    return fd


def _entry(path: str, cause: str) -> bool:
    """The durable fact that the instance's files take the 7.4 exit. True: a 4.7 mismatch holds (its marker)."""
    def there(suffix: str) -> bool:
        try:
            os.lstat(path + suffix)
        except FileNotFoundError:
            return False
        except OSError:
            raise DrainRefused("drain_marker_unseen") from None
        return True

    if there(CORRUPT_MARKER_SUFFIX):  # 7.3: kept for forensic reading, not drained (stricter reading, asked)
        raise DrainRefused("drain_file_corrupt")
    mismatch = there(STOP_MARKER_INFIX + MISMATCH)
    if cause == "failed_closed" and not there(FAILED_MARKER_SUFFIX):
        raise DrainRefused("drain_no_failed_marker")
    if cause == MISMATCH and not mismatch:
        raise DrainRefused("drain_no_store_mismatch_marker")
    return mismatch


def _collect(path: str, stream: str, instance_id: str, cause: str, ring: KeyRing, store: AuditStore,
             marked: bool) -> tuple[list[DrainItem], DrainReport]:
    report = DrainReport()
    try:
        answer = store.checkpoint(instance_id, stream)
    except Exception:  # noqa: BLE001 - no answer: the anchor cannot be checked against the store
        raise DrainRefused("drain_store_unanswered") from None
    if answer is not None and (not _sound(answer) or (answer.instance_id, answer.stream) != (instance_id, stream)):
        raise DrainRefused("drain_store_answer_malformed")
    try:
        cp, records, open_rows, used = _read_tenant(path, instance_id, report)  # its guard before any open
        late = _late(path, ring, instance_id, report) if stream == "tenant" else None
    except (sqlite3.Error, MemoryError) as exc:
        raise DrainRefused(f"drain_sqlite:{getattr(exc, 'sqlite_errorname', type(exc).__name__)}") from None
    except (MainFileUnseen, OSError):
        raise DrainRefused("drain_file_unseen") from None
    if cause == "key_missing" and all(ring.loads(k) for k in _named_keys(cp, records, open_rows) & used):
        raise DrainRefused("drain_every_key_loads")  # nothing is lost: the instance can start again
    good, why = _walk(cp, records, used, ring, instance_id, stream)
    bound = _limit(cp, records, good, why, answer, marked)
    report.verified_through, report.limit, report.store = bound.limit, bound.reason, bound.store
    return _items(stream, instance_id, records, open_rows, used, ring, late, cp[0] if cp else 0, bound, report), report


def _late(tenant_path: str, ring: KeyRing, instance_id: str, report: DrainReport) -> LateCheck | None:
    """The late file's believed rows, under the late lock the drain holds. A file that cannot be the gateway's or holds
    no readable row is kept for forensics and does not stop the drain (that is the way out of `late_file_empty` and its
    neighbours); a look that failed now stops it."""
    from .spool import SpoolFile  # noqa: PLC0415 - the one rule for the pragmas
    late_path = os.path.join(os.path.dirname(tenant_path), LATE_FILE_NAME)
    main, sides = look_all(late_path, "the late file")
    if main is not None and sides["-wal"] is not None and sides["-shm"] is None:
        report.late = "late_shm_missing"  # `readonly_shm` cannot open it, and a plain open would write one
        return None
    try:
        check = check_late_file(os.path.dirname(tenant_path), tenant_path, ring, instance_id, SpoolFile._set_pragmas,
                                lock_held=True, shm_ro=True)
    except LateRefused as exc:
        if not exc.marker:
            raise DrainRefused(f"drain_{exc.reason}") from None
        report.late = exc.reason
        return None
    except StartInterrupted as exc:  # under both locks no spool holds the file: PROTOCOL is a log header that fails
        if exc.__cause__ is not None and sqlite_primary(exc.__cause__) == sqlite3.SQLITE_PROTOCOL:
            report.late = "late_wal_header_unreadable"
            return None
        raise DrainRefused("drain_late_unread_now") from None
    report.late = check.status
    if check.status == "rows" and check.tenant_unread:
        raise DrainRefused("drain_file_unread")
    if check.status != "rows":
        return check
    report.late_tail = ("not_walked" if check.wal_unread is None else "unread_bytes" if check.wal_unread else
                        "no_commit" if not check.wal_commit else "ends_at_commit")  # as the tenant's, same order
    report.late_limit = "reached" if check.capped else "not_reached"
    if check.capped:
        report.notes.append("the late file holds rows at or over the 7.4 bound: outcomes past it were not read or "
                            "never written")
    if check.wal_unread is None or check.wal_unread or not check.wal_commit:
        report.notes.append("the late -wal " + ("is too large to walk" if check.wal_unread is None else
                                                 f"holds {check.wal_unread} bytes after its last readable commit"
                                                 if check.wal_unread else "holds no readable commit") +
                            ": late rows there may be missing")
    return check


def _read_tenant(path: str, instance_id: str, report: DrainReport) -> tuple[tuple, list[tuple], list[tuple], set[str]]:
    from .spool import SpoolFile  # noqa: PLC0415
    main, sides = look_all(path, "the tenant file")
    if main is None:
        raise DrainRefused("drain_file_missing")
    if sides["-wal"] is not None and sides["-shm"] is None:
        raise DrainRefused("drain_shm_missing")
    scratch = LateCheck("rows")
    conn, why = _tenant_view(path, SpoolFile._set_pragmas, scratch, shm_ro=True)
    if conn is None:
        if scratch.tenant_sqlite.startswith("SQLITE_PROTOCOL"):  # the log header does not hold (`file_guard.ro_uri`)
            raise DrainRefused("drain_wal_header_unreadable")
        raise DrainRefused(f"drain_file_unread:{why}")
    try:
        # M3, in the order of `LateCheck.summary`: what the -wal tail may have taken with it is said, never hidden
        lost = "records, open rows and outcomes {} may be missing"
        report.tail, note = (("not_walked", "the -wal is too large to walk: " + lost.format("after its last readable "
                                                                                             "commit"))
                             if scratch.tenant_wal_unread is None else
                             ("unread_bytes", f"the -wal holds {scratch.tenant_wal_unread} bytes after its last "
                                              "readable commit: " + lost.format("written there"))
                             if scratch.tenant_wal_unread else
                             ("no_commit", "the -wal holds no readable commit: " + lost.format("written after the last "
                              "checkpoint") + " (a log emptied by a checkpoint and a log that was cut look the same)")
                             if not scratch.tenant_wal_commit else ("ends_at_commit", ""))
        if note:
            report.notes.append(note)
        if conn.execute(INTEGRITY_CHECK).fetchall() != [(b"ok",)]:  # #1145 round 3: an index could hide open rows
            raise DrainRefused("drain_file_corrupt")
        schema = {tuple(v.decode() if isinstance(v, bytes) else v for v in row) for row in conn.execute(SCHEMA_SQL)}
        if schema != expected_schema():
            raise DrainRefused("drain_file_schema")
        owner = conn.execute("SELECT instance_id FROM owner WHERE one = 1").fetchone()
        if owner is None or owner[0] != instance_id.encode():
            raise DrainRefused("drain_file_of_another_instance")
        cp = conn.execute("SELECT pruned_through, pruned_chain, head_seq, head_chain, active_key_id FROM checkpoint "
                          "WHERE one = 1").fetchone()
        records = conn.execute("SELECT seq, phase, audit_id, tenant_id, key_id, audit_class, chain, body FROM records "
                               "ORDER BY seq").fetchall()
        open_rows = conn.execute("SELECT audit_id, seq, tenant_id, key_id, chain, intent_body, reserved_units, row_mac "
                                 "FROM open_intents NOT INDEXED ORDER BY seq").fetchall()  # the table, never an index
        used = {_text(k) for (k,) in conn.execute("SELECT key_id FROM used_keys NOT INDEXED")} - {None}
    except UnicodeDecodeError:
        raise DrainRefused("drain_file_schema") from None
    finally:
        conn.close()
    if cp is None or type(cp[0]) is not int or type(cp[2]) is not int or not isinstance(cp[1], bytes) \
            or not isinstance(cp[3], bytes):
        cp = None
    return cp, records, open_rows, used


def _text(value: Any) -> Any:
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    return value


def _named_keys(cp: tuple | None, records: list[tuple], open_rows: list[tuple]) -> set[str]:
    named = {_text(r[4]) for r in records} | {_text(r[3]) for r in open_rows} | ({_text(cp[4])} if cp else set())
    return {k for k in named if key_id_ok(k)}


def _walk(cp: tuple | None, records: list[tuple], used: set[str], ring: KeyRing, instance_id: str,
          stream: str) -> tuple[int, str]:
    """The last `seq` verified from the anchor `(pruned_through, pruned_chain)`, row by row (binding, contiguity, key
    sequence, `used_keys`, key loads, chain), and why it ends there. Every row after the first that fails is unverified,
    even one that chains on locally; a row at or under the anchor is never verified (and does not stop the walk)."""
    if cp is None:
        return 0, "checkpoint_unreadable"
    good, prev_chain, head_seq, expected_key = cp[0], cp[1], cp[2], None
    for raw in records:
        if raw[0] <= cp[0]:
            continue
        row = [_text(v) if i in _TEXT else v for i, v in enumerate(raw)]
        seq, phase, key_id, chain, body = row[0], row[1], row[4], row[6], row[7]
        if None in (row[i] for i in _TEXT):
            return good, f"text_not_utf8 at seq {seq}"
        if seq != good + 1 or seq > head_seq:
            return good, f"seq_not_contiguous at seq {seq}"
        try:
            parsed = _check_record_binding(dict(zip(("seq", "phase", "audit_id", "tenant_id", "key_id", "audit_class",
                                                     "chain", "body"), row)), instance_id, stream)
        except _Fail:
            return good, f"binding at seq {seq}"
        if expected_key is not None and key_id != expected_key:
            return good, f"key_sequence at seq {seq}"
        if not key_id_ok(key_id) or key_id not in used:
            return good, f"key_not_in_used_keys at seq {seq}"
        try:
            k_chain = ring.derived(key_id)[0]
        except KeyUnavailable:
            return good, f"key_missing at seq {seq}"
        if not isinstance(chain, bytes) or not hmac.compare_digest(chain_next(k_chain, prev_chain, body), chain):
            return good, f"chain at seq {seq}"
        expected_key = key_id
        if phase == "key_rotation":
            expected_key = parsed.get(KEY_ROTATION_NEW_KEY_FIELD)
            if not key_id_ok(expected_key) or expected_key not in used:
                return good, f"key_rotation_names_no_key at seq {seq}"
        good, prev_chain = seq, chain
    if good < head_seq:
        return good, f"rows missing below the head {head_seq}"
    if not hmac.compare_digest(prev_chain, cp[3]):
        return good, "the head chain differs from the last row's"
    return good, "the head this file holds"


@dataclass(frozen=True)
class _Bound:
    limit: int  # the last `seq` handed on as a record
    reason: str
    mismatch: bool = False  # a 4.7 mismatch, by its marker or found now
    wm: int | None = None  # the store's watermark, after a mismatch
    store: str = ""  # what the comparison found, in fixed words (`DrainReport.store`)


def _limit(cp: tuple | None, records: list[tuple], good: int, why: str, answer: Any, marked: bool) -> _Bound:
    """4.7 against the store's checkpoint (the local anchor is not authenticated locally), with every chain the file
    holds, as step 5 compares. A mismatch, now or by its marker: "verifiable" ends at the store's watermark (7.4 step
    2), and only a chain the walk verified (or the anchor) counts there."""
    if cp is None:  # nothing verifies; a mismatch by its marker still holds (late rows, open rows: evidence only)
        return _Bound(0, why + ("; the store_mismatch marker" if marked else ""), marked,
                      (0 if answer is None else answer.wm_seq) if marked else None,
                      "marker" if marked else "not_compared")
    pt, pc, hs, hc = cp[:4]
    stored = {r[0]: r[6] for r in records if isinstance(r[6], bytes)}
    if not marked:
        ok, found = compare_snapshot(LocalSnapshot(pt, pc, hs, hc, stored), answer)
        if ok:  # M3: a -wal cut exactly at a commit leaves a shorter file that verifies; only the store's head shows it
            return _Bound(good, f"verified from the anchor to {why}; " + (
                "the store has no checkpoint for this instance, so nothing outside the file confirms the head"
                if answer is None else f"the store checkpoint compared (its head {answer.head_seq})"),
                store="no_store_checkpoint" if answer is None else "agrees")
        reason = f"4.7 mismatch now ({found})"
    else:
        reason = "the store_mismatch marker"
    wm, wm_chain = (0, CHAIN_ZERO) if answer is None else (answer.wm_seq, answer.wm_chain)
    at = pc if wm == pt else stored.get(wm) if pt < wm <= good else None
    if at is None or not hmac.compare_digest(at, wm_chain):  # stricter reading; partner yes, Eldon open
        return _Bound(0, f"{reason}; the local chain at the store's watermark {wm} differs or is not verified: "
                         "nothing is verifiable", True, wm, "marker" if marked else "mismatch_now")
    return _Bound(min(good, wm), f"{reason}; verifiable ends at the store's watermark {wm} (walk: {why})", True, wm,
                  "marker" if marked else "mismatch_now")


def _route(stream: str, audit_class: Any, tenant_id: Any) -> str:
    return "platform" if stream == "preauth" or audit_class == "security" or tenant_id in ("", None) else "tenant"


def _digest(raw: tuple) -> str:
    """Of every column read, so a row that changed between runs never shares a key with what it was."""
    h = hashlib.sha256()
    for v in raw:
        b = v if isinstance(v, bytes) else repr(v).encode()
        h.update(len(b).to_bytes(8, "big") + b)
    return h.hexdigest()[:32]


def _row(instance_id: str, stream: str, source: str, raw: tuple) -> str:
    """The same for the same row on every run, whatever it is judged to be in that run (a key that loads later)."""
    return f"{instance_id}:{stream}:{source}:{raw[0] if source == 'records' else ''}:{_digest(raw)}"


def _item(kind: str, row: str, route: str, *args: Any, flags: tuple[str, ...] = (), **kw: Any) -> DrainItem:
    """M1: the key is the row and the verdict (kind and flags): the same key is the same item on every run, and a
    better verdict for a row the store holds comes under a key it does not hold (flags are fixed names)."""
    return DrainItem(kind, f"{row}|{kind}|{','.join(flags)}", route, *args, flags=flags, row=row, **kw)


def _items(stream: str, instance_id: str, records: list[tuple], open_rows: list[tuple], used: set[str],
           ring: KeyRing, late: LateCheck | None, anchor: int, bound: _Bound, report: DrainReport) -> list[DrainItem]:
    limit, mismatch = bound.limit, bound.mismatch
    rec, evidence, outcomes, intents, by_id, seen = [], [], set(), {}, {}, set()
    for raw in records:
        key = _row(instance_id, stream, "records", raw)
        phase, audit_id, tenant_id, audit_class = (_text(raw[i]) for i in (1, 2, 3, 5))
        seen.add((audit_id, phase))
        if anchor < raw[0] <= limit:  # verified by the walk: every text column decoded there
            rec.append(_item("record", key, _route(stream, audit_class, tenant_id), audit_id, tenant_id, raw[0],
                             raw[7], chain=raw[6]))
            by_id[(audit_id, phase)] = raw
            if phase in ("outcome", "reconcile"):  # looser than `rows.CLOSES_WRITE_SQL`; it differs only for a TX12
                outcomes.add(audit_id)  # record under an open write's id, which the check that its id is unused stops
            elif phase == "intent" and audit_class == "write_through":
                intents[raw[0]] = (audit_id, tenant_id, raw[7])
        else:
            flag = "above_watermark" if mismatch and raw[0] > (bound.wm or 0) else "not_verified_from_the_anchor"
            evidence.append(_item("evidence", key, "platform", seq=raw[0], flags=(flag,), raw=raw))
    late_items, closed, demoted = [], set(), set()
    for row in late.good if late is not None else ():
        key = _row(instance_id, stream, "late", row.raw)
        if mismatch:  # no `seq` at or under the watermark (stricter reading; partner's rule (a) by inference)
            demoted.add((row.audit_id, row.tenant_id))
            evidence.append(_item("evidence", key, "platform", flags=("late_after_store_mismatch",), raw=row.raw))
            continue
        closed.add((row.audit_id, row.tenant_id))
        twin = by_id.get((row.audit_id, row.phase))
        if twin is not None and _same_row(twin[7], row.body):
            report.held_back["late_same_as_verified_record"] += 1  # one record: the verified one
            continue
        flags = ("late", "differs_from_verified_record") if twin is not None else \
            ("late", "twin_not_verified") if (row.audit_id, row.phase) in seen else ("late",)
        late_class = (parse_body(row.body) or {}).get("audit_class")  # checked at the late file's start (Q-910 (a))
        late_items.append(_item("late", key, _route(stream, late_class, row.tenant_id), row.audit_id, row.tenant_id,
                                None, row.body, flags=flags))
    if late is not None:
        for why, raw in late.bad_rows:
            evidence.append(_item("evidence", _row(instance_id, stream, "late", raw), "platform",
                                  flags=(f"late_row_not_believed:{why}",), raw=raw))
        if late.rows > len(late.good) + len(late.bad_rows):  # 7.4 item 4: never read past the bound
            report.held_back["late_rows_over_the_7_4_bound"] += late.rows - len(late.good) - len(late.bad_rows)
    not_read = (() if report.late in ("", "absent", "rows") else (f"late_file_not_read:{report.late}",)) + \
        (() if report.tail in ("", "ends_at_commit") else (f"log_tail:{report.tail}",))  # M3: its outcome may be lost
    # Slice 5 (#1119 M1): a late outcome may be lost in the late -wal tail or past the bound. The lost rows cannot be
    # named, so every unknown gets the mark but one whose late row was read with its MAC verified (`demoted`: the
    # key (audit_id, phase) holds one outcome row); a late row read but not believed is said by its audit id.
    late_lost = (() if report.late_tail in ("", "ends_at_commit") else (f"late_log_tail:{report.late_tail}",)) + \
        (("late_rows_limit_reached",) if report.late_limit == "reached" else ())
    not_believed = {_text(raw[0]) for _, raw in late.bad_rows} - {None} if late is not None else set()
    # #1129 Low 1: a late row not believed whose id column is damaged, or names no open row, cannot be linked to its
    # unknown, so every unknown carries the mark (a bad late copy of a buffered record marks them too: the safe side).
    if not_believed - {_text(raw[0]) for raw in open_rows} or \
            (late is not None and any(_text(raw[0]) is None for _, raw in late.bad_rows)):
        late_lost += ("late_row_not_believed_unlinked",)
    unknowns, open_ids = [], set()
    for raw in open_rows:
        key = _row(instance_id, stream, "open", raw)
        row = dict(zip(("audit_id", "seq", "tenant_id", "key_id", "chain", "intent_body", "reserved_units", "row_mac"),
                       (_text(v) if i in (0, 2, 3) else v for i, v in enumerate(raw))))
        why = _open_row_fault(row, used, ring, instance_id, stream, anchor, limit, intents, mismatch)
        if why is not None:
            evidence.append(_item("evidence", key, "platform", flags=(f"open_row:{why}",), raw=raw))
            continue
        open_ids.add(row["audit_id"])
        if row["audit_id"] in outcomes:
            report.held_back["open_row_with_verified_outcome"] += 1
        elif (row["audit_id"], row["tenant_id"]) in closed:
            report.held_back["open_row_closed_by_late_row"] += 1
        else:
            flags = (("intent_not_verified",) if row["seq"] > limit else ()) + not_read + \
                (("late_outcome_in_evidence",) if (row["audit_id"], row["tenant_id"]) in demoted else late_lost) + \
                (("late_outcome_not_believed",) if row["audit_id"] in not_believed else ()) + \
                (("outcome_not_verified",) if {(row["audit_id"], "outcome"), (row["audit_id"], "reconcile")} & seen
                 else ())  # Low 1: an outcome row that did not verify
            body = canonical_body({"audit_id": row["audit_id"], "tenant_id": row["tenant_id"], "intent_seq": row["seq"],
                                   "instance_id": instance_id, "reason": UNKNOWN_AFTER_FAILED_CLOSED})
            unknowns.append(_item("unknown", key, _route(stream, None, row["tenant_id"]), row["audit_id"],
                                  row["tenant_id"], None, body, flags=flags))
    report.missing = sorted(a for a, t, _ in intents.values()
                            if a not in outcomes and a not in open_ids and (a, t) not in closed | demoted)
    return rec + late_items + unknowns + evidence


def _open_row_fault(row: dict[str, Any], used: set[str], ring: KeyRing, instance_id: str, stream: str, anchor: int,
                    limit: int, intents: dict[int, tuple], mismatch: bool) -> str | None:
    """None: a verified open row (its own binding and MAC) whose intent was handed on (a verified record),
    acknowledged (pruned, at or under the anchor, while that is not above the limit) or, with no 4.7 mismatch, lies
    past the verified prefix (Low 1, 7.4 step 2: each open row with no late outcome is unknown; flagged
    `intent_not_verified` by the caller); else why it is evidence."""
    if None in (row["audit_id"], row["tenant_id"], row["key_id"]):
        return "text_not_utf8"
    try:
        check_open_row_binding(row, instance_id, stream)
    except _Fail:
        return "binding"
    if not key_id_ok(row["key_id"]) or row["key_id"] not in used:
        return "key_not_in_used_keys"
    try:
        check_open_row_mac(ring, row, instance_id, stream)
    except KeyUnavailable:
        return "key_missing"
    except (_Fail, TypeError):
        return "row_mac"
    if row["seq"] > limit:  # after a 4.7 mismatch every row above the watermark is evidence only (7.4 step 2)
        return "intent_not_verified" if mismatch else None
    if row["seq"] <= anchor:
        return None
    if intents.get(row["seq"]) != (row["audit_id"], row["tenant_id"], row["intent_body"]):
        return "differs_from_its_intent"
    return None
