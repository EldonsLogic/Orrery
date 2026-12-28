"""PLT-028 slice 7: step 3 of leaving `failed_closed` (gateway-audit-spool.md 2.3, 7.4; ADR-0069 5.5): destroy the files
of one stream of a replaced instance, after its drain finished, under a deprovisioning or forensic approval. Both are
facts the caller verified and passes in; the real workflow is ADR-0040's, not built here. Nothing wires this.

A first run, under the file's `flock` (and the late lock for `tenant`), refuses by name unless: the main file is there
and has no `.corrupt` marker (7.3 keeps it; question); the drain's report is about this instance and stream, finished
(`stopped` empty, its end told), read everything it names (no unread `-wal` bytes; for `tenant` the late file absent or
read, its `-wal` with a commit, its 7.4 bound not reached), and its digest of the main file and `-wal` (and the late
pair) is the digest of the files now, so a row appended after the drain is never destroyed; and every file is a plain
file with one name (`file_guard`), so an unlink frees the data. Then it writes `<name>.destroying` (file and folder
fsynced), which every start refuses, and unlinks in this order, fsyncing the folder after each main file: the main file,
its side files; for `tenant` the late file, its side files; the other markers of the file. The platform stream is told
before `.destroying` goes, and "gone" is reported only after a last listing finds nothing of the file but its lock.

A run that stops anywhere but at the last fsync of the folder leaves `.destroying`: the probe refuses the folder, a
start refuses, and the next run (the same approvals, no new drain: the files are partly gone) goes on where it stopped.
With nothing there and no marker it is refused by name, never "gone". At the last fsync of the folder `.destroying` is
already unlinked, after every data file was unlinked and fsynced and the end was told: the run reports that fsync as
`stopped`, never "gone", and a run then is refused as `destroy_nothing_there`; if a crash brings `.destroying` back, the
next run ends it. The `.lock` files stay: they hold no record, and deleting a held lock would let a start take a new one
beside it. A name of the file that is not the spool's own is never deleted and is reported as left.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
import json
import os
from typing import Any, Callable, Mapping

from .constants import (
    CORRUPT_MARKER_SUFFIX, DESTROY_MARKER_SUFFIX, FAILED_MARKER_SUFFIX, FILE_NAMES, LATE_FILE_NAME, LOCK_SUFFIX,
    STOP_MARKER_INFIX,
)
from .drain import DrainRefused, DrainReport, _instance_ok, _locked
from .errors import MainFileUnseen
from .file_guard import SIDES, _look, files_digest, look_all, why_not_ours
from .reconcile import PlatformOperator, _staff_subject

AUDIT_EVENT = "spool_destroy"
APPROVAL_KINDS = ("deprovisioning", "forensic")
_MARKER_MAX_BYTES = 4096  # read at most this much of `.destroying`; it holds a few ids


class DestroyRefused(Exception):
    """Nothing was unlinked by this run. `reason` names why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class DestroyApproval:
    """The deprovisioning or forensic approval (7.4 step 3), as the ADR-0040 workflow verified it."""

    kind: str  # deprovisioning or forensic
    reference: str  # the approval's id in that workflow: a staff-subject-like id, never a person's or a tenant's name
    instance_id: str
    stream: str
    forensic_hold: bool  # True while a hold is in force: refused


@dataclass
class DestroyReport:
    gone: bool = False  # True only when a last listing found nothing of the file but its lock
    resumed: bool = False  # a `.destroying` marker was there: an earlier run stopped
    removed: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)  # names of the file still there (unknown ones are never deleted)
    stopped: str = ""  # why the run ended before "gone"


def destroy(directory: str | os.PathLike[str], *, stream: str, instance_id: str, drained: DrainReport | None,
            approval: DestroyApproval, operator: PlatformOperator,
            platform_stream: Callable[[str, Mapping[str, Any]], None],
            clock: Callable[[], str] | None = None) -> DestroyReport:
    """One run for one stream. Raises `DestroyRefused` with nothing unlinked; else returns the report. Every run,
    refused or not, goes to `platform_stream` with its operator and approval; a start that cannot be told is refused."""
    if not callable(platform_stream):
        raise DestroyRefused("destroy_unaudited")
    from .spool import _utc_ms  # noqa: PLC0415
    now = clock if callable(clock) else _utc_ms
    ok = isinstance(approval, DestroyApproval) and _staff_subject(approval.reference)
    base = {"operator": getattr(operator, "operator_id", None) if _staff_subject(getattr(operator, "operator_id", None))
            else "-malformed-", "instance_id": instance_id if _instance_ok(instance_id) else "-malformed-",
            "stream": stream if stream in FILE_NAMES else "-malformed-",
            "approval": f"{approval.kind}:{approval.reference}" if ok and approval.kind in APPROVAL_KINDS
            else "-malformed-"}

    def told(**fields: Any) -> None:
        platform_stream(AUDIT_EVENT, {**base, **fields, "ts": now()})

    try:
        why = _why_not(operator, stream, instance_id, approval)
        if why is not None:
            raise DestroyRefused(why)
        path = os.path.join(os.fspath(directory), FILE_NAMES[stream])
        late = os.path.join(os.fspath(directory), LATE_FILE_NAME) if stream == "tenant" else None
        try:
            locks = _locked(path, late is not None)
            locks.__enter__()
        except DrainRefused as exc:
            raise DestroyRefused(exc.reason.replace("drain_", "destroy_", 1)) from None
        try:
            report = DestroyReport(resumed=_there(path + DESTROY_MARKER_SUFFIX))
            try:
                told(outcome="started", resumed=report.resumed)
            except Exception as exc:  # noqa: BLE001 - an unaudited run unlinks nothing
                raise DestroyRefused("destroy_unaudited") from exc
            if not report.resumed or not _marker_holds(path, instance_id, stream):
                _first_checks(path, late, stream, instance_id, drained)  # a marker cut short: the main file is there
                _write_marker(path, {"instance_id": instance_id, "stream": stream, "approval": base["approval"],
                                     "time": now()})
            _unlink_all(path, late, report)
            if not report.stopped:
                report.left = _left(path, late)  # an OSError here: `failed`, and `.destroying` stays
                if report.left:
                    report.stopped = "names left that are not the spool's own"
            if not report.stopped:
                try:
                    told(outcome="files_gone", removed=len(report.removed))
                except Exception:  # noqa: BLE001 - `.destroying` stays; the next run tells it again
                    report.stopped = "the end could not be told to the platform stream"
            if not report.stopped:
                step = os.path.basename(path) + DESTROY_MARKER_SUFFIX
                try:
                    os.unlink(path + DESTROY_MARKER_SUFFIX)
                    step = "the last fsync of the folder"
                    _sync(os.path.dirname(path))
                except OSError as exc:
                    report.stopped = f"{step}: {type(exc).__name__}"
            try:
                report.left = _left(path, late, marker_too=True)
            except OSError as exc:  # not listed: never "gone"
                report.stopped = report.stopped or f"the last listing: {type(exc).__name__}"
            report.gone = not report.stopped and not report.left
            if not report.gone:
                with contextlib.suppress(Exception):
                    told(outcome="stopped", reason=report.stopped, left=len(report.left))
            return report
        finally:
            locks.__exit__(None, None, None)
    except DestroyRefused as exc:
        if exc.reason != "destroy_unaudited":
            with contextlib.suppress(Exception):
                told(outcome="refused", reason=exc.reason)
        raise
    except Exception as exc:  # an error no rule names: told too, never silent; `.destroying` stays if written
        with contextlib.suppress(Exception):
            told(outcome="failed", reason=type(exc).__name__)
        raise


def _why_not(operator: Any, stream: Any, instance_id: Any, approval: Any) -> str | None:
    if not isinstance(operator, PlatformOperator) or not _staff_subject(operator.operator_id):
        return "destroy_no_verified_operator"
    if operator.spool_admin is not True or operator.step_up is not True:
        return "destroy_operator_not_spool_admin_with_step_up"
    if not isinstance(stream, str) or stream not in FILE_NAMES:
        return "destroy_stream_unknown"
    if not _instance_ok(instance_id):
        return "destroy_instance_id_required"
    if not isinstance(approval, DestroyApproval) or approval.kind not in APPROVAL_KINDS \
            or not _staff_subject(approval.reference):
        return "destroy_no_approval"
    if (approval.instance_id, approval.stream) != (instance_id, stream):
        return "destroy_approval_for_another_file"
    if approval.forensic_hold is not False:
        return "destroy_forensic_hold"
    return None


def _there(name: str) -> bool:
    """By `lstat`; a look that fails is never "not there" (`file_guard._look`)."""
    try:
        return _look(name, os.path.basename(name)) is not None
    except MainFileUnseen:
        raise DestroyRefused("destroy_file_unseen") from None


def _first_checks(path: str, late: str | None, stream: str, instance_id: str, drained: Any) -> None:
    if not _there(path):
        leftover = _left(path, late, marker_too=True)
        raise DestroyRefused("destroy_main_file_missing" if leftover else "destroy_nothing_there")
    if _there(path + CORRUPT_MARKER_SUFFIX):
        raise DestroyRefused("destroy_file_corrupt")  # 7.3 keeps it for forensics; its exit is a question
    if not isinstance(drained, DrainReport) or (drained.instance_id, drained.stream) != (instance_id, stream):
        raise DestroyRefused("destroy_no_drain_of_this_file")
    if drained.stopped or not drained.finish_audited:
        raise DestroyRefused("destroy_drain_not_finished")
    if drained.tail in ("unread_bytes", "not_walked"):
        raise DestroyRefused("destroy_drain_left_wal_unread")
    if late is not None and (drained.late not in ("absent", "rows") or drained.late == "rows" and (
            drained.late_tail != "ends_at_commit" or drained.late_limit != "not_reached")):
        raise DestroyRefused("destroy_drain_left_late_file_unread")
    try:
        if not drained.files or files_digest(path, late) != drained.files:
            raise DestroyRefused("destroy_files_changed_since_drain")
        for name, what in ((path, "the file"), (late, "the late file")):
            if name is not None and why_not_ours(*look_all(name, what)) is not None:
                raise DestroyRefused("destroy_file_not_ours")  # a second name would keep the data after the unlink
    except (OSError, MainFileUnseen):
        raise DestroyRefused("destroy_file_unseen") from None


def _write_marker(path: str, content: Mapping[str, Any]) -> None:
    try:
        fd = os.open(path + DESTROY_MARKER_SUFFIX, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, json.dumps(content).encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        _sync(os.path.dirname(path))
    except OSError:
        raise DestroyRefused("destroy_marker_unwritten") from None  # a half-written marker still stops every start


def _marker_holds(path: str, instance_id: str, stream: str) -> bool:
    """True: an earlier run of this file wrote it whole, so the unlinks may go on without a new drain. False: it was cut
    short before anything was unlinked (it is fsynced before the first unlink), so only the first checks may go on;
    with the main file gone that is refused (`destroy_main_file_missing`), never guessed."""
    try:
        fd = os.open(path + DESTROY_MARKER_SUFFIX, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            content = json.loads(os.read(fd, _MARKER_MAX_BYTES))
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return False
    if not isinstance(content, dict) or (content.get("instance_id"), content.get("stream")) != (instance_id, stream):
        raise DestroyRefused("destroy_marker_of_another_file")
    return True


def _unlink_all(path: str, late: str | None, report: DestroyReport) -> None:
    folder, step = os.path.dirname(path), "the folder"
    groups = [[path], [path + s for s in SIDES]]
    if late is not None:
        groups += [[late], [late + s for s in SIDES]]
    try:
        stops = os.path.basename(path) + STOP_MARKER_INFIX
        groups.append([path + FAILED_MARKER_SUFFIX] + sorted(
            os.path.join(folder, n) for n in os.listdir(folder) if n.startswith(stops)))
        for group in groups:
            for name in group:
                step = os.path.basename(name)
                try:
                    os.unlink(name)
                except FileNotFoundError:
                    continue
                report.removed.append(step)
            step = "the folder's fsync"
            _sync(folder)  # each main file gone for good before its side files go (a -wal alone is refused)
    except OSError as exc:
        report.stopped = f"{step}: {type(exc).__name__}"


def _left(path: str, late: str | None, *, marker_too: bool = False) -> list[str]:
    """Every name of the file (and of the late file) still there, but its lock (and `.destroying`, unless asked)."""
    folder, keep = os.path.dirname(path), {LOCK_SUFFIX} | (set() if marker_too else {DESTROY_MARKER_SUFFIX})
    bases = [os.path.basename(path)] + ([LATE_FILE_NAME] if late is not None else [])
    return sorted(n for n in os.listdir(folder) for b in bases if n.startswith(b) and n[len(b):] not in keep)


def _sync(folder: str) -> None:
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
