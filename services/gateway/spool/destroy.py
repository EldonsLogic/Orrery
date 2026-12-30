"""PLT-028 slice 7: step 3 of leaving `failed_closed` (gateway-audit-spool.md 2.3, 7.4; ADR-0069 5.5): destroy the files
of one stream of a replaced instance, after its drain finished, under a deprovisioning or forensic approval. Both are
facts the caller verified and passes in; the real workflow is ADR-0040's, not built here. Nothing wires this.

A folder with nothing of the file but its lock is refused (`destroy_nothing_there`) before any lock is taken, so an
empty or unmounted folder gets no lock file. Then, under the file's `flock` (and the late lock for `tenant`), while the
main file is there, every run (the first, or one after a stop before the first unlink) refuses by name unless: there is
no `.corrupt` marker (7.3 keeps it; question); the drain's report is about this instance and stream, finished
(`stopped` empty, its end told), read everything it names (no unread `-wal` bytes; for `tenant` the late file absent or
read, its `-wal` with a commit, its 7.4 bound not reached), and its digest of the main file and `-wal` (and the late
pair) is the digest of the files now, so a row appended after the drain is never destroyed; and every file is a plain
file with one name (`file_guard`), so an unlink frees the data. A `.destroying` already there must then name the same
instance, stream, approval and file digests. It writes `<name>.destroying` (file and folder fsynced) with the ids, the
approval and each file's digest; every start refuses it. It unlinks in this order, fsyncing the folder after each main
file: the main file, its side files; for `tenant` the late file, its side files; the other markers of the file. The
platform stream is told, then `.destroying` is renamed to `<name>.destroyed.<SHA-256 of the instance id>`, which a
start of that instance id refuses (#1145 L7), and "gone" is reported only after a last listing finds nothing of the
file but its lock and such markers.

A run that stops leaves `.destroying`: the probe refuses the folder, a start refuses, and the next run with the same
approval goes on. While the main file is there that run needs the drain's report again (the same one, or a new drain).
Once it is gone, only a whole `.destroying` of the same instance, stream and approval lets a run go on without the
report, and only if the main file's and the late file's side files still there are plain files with one name (no
second name made since; a `-journal` refuses) and each digested file still there (the main file and its `-wal`, the
late file and its `-wal`) has the digest the marker holds; a `.destroying` cut short or written by hand without them is
refused (`destroy_main_file_missing`). The `-shm`, `.failed` and `.wt_stopped.*` files hold no row and are not
digested: they are unlinked whatever their bytes, and the two markers even with a second name (#1145 N3). A digested
file that is absent counts as removed (#1145 N1). A run that stops at the last fsync of the folder has renamed
`.destroying` after every data file was unlinked and fsynced and the end was told: it reports `stopped`, never
"gone", and a run then is refused as `destroy_nothing_there`; if a crash brings `.destroying` back, the next run
ends it. The `.lock` files stay: they hold no record, and deleting a held lock would let a start take a new one
beside it. A name of the file that is not the spool's own is never deleted and is reported as left. Limits, each needing
a process outside the spool that can write in the folder: the files are checked, then unlinked, under the locks but not
atomically against it; after a stop, a digested file it moved to a name outside the spool's names (or to another folder
or volume), the main file included, is taken for one this run removed, and the run says "gone" while the data lives on
(#1145 N1): no check in the folder tells a file moved away from one unlinked. A move to a name that still starts with
the file's name is never "gone" while it is there: it is listed as left, or refused as changed (a digested name), or
removed with the names the run removes (`-shm`, `.failed`, `.wt_stopped.*`); a `.lock` counts as the lock only while it
is an empty plain file with one name (`file_guard.lock_plain`, #1145 round 3), so a file moved onto it is listed too.
And after it removed or moved the main file it could write a whole `.destroying` too.

Q-1028, option A (`release.py`, 7.4 step 3a): a file it cannot prove whole (a `.corrupt` marker; a main or late `-wal`
with unread bytes, not walked or with no commit, the main one now refused as the late one; a late file not read or at
its bound) is refused with the reasons above unless the founders' release names this file, its digest and exactly the
gaps found now. The release is told to the platform stream before `.destroying`, which keeps its id and gaps; a
`.corrupt` it names is unlinked with the other markers. Once the main file is gone, only the marker's release goes on.
With no drain (a `.corrupt` file), the owner row of the main file is read read-only under the locks: another
instance's is refused (`destroy_file_of_another_instance`); one that cannot be read is the gap `owner_unread`, and the
release must then name the folder. Who signed, that the two writings are genuine and distinct, the times, the sealed
copy, and the drain report itself are facts the caller proves; the spool checks their shape and match only.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
import json
import os
import sqlite3
import stat
from typing import Any, Callable, Mapping
import urllib.parse

from .constants import (
    CORRUPT_MARKER_SUFFIX, DESTROY_MARKER_SUFFIX, FAILED_MARKER_SUFFIX, FILE_NAMES, LATE_FILE_NAME, LOCK_SUFFIX,
    STOP_MARKER_INFIX,
)
from .drain import DrainRefused, DrainReport, _instance_ok, _locked
from .errors import MainFileUnseen
from .late_start import LateCheck, _tenant_view
from .file_guard import (
    ABSENT, MARKER_MAX_BYTES, SIDES, _look, changed, file_digest, file_digests, joined_digest, lock_plain, look_all,
    marker_whole, tombstone_at, tombstone_suffix, why_not_ours,
)
from .reconcile import PlatformOperator, _staff_subject
from .release import FileRelease, ReleaseFacts, ReleaseRefused, check_match, check_shape, gap_text, note, release_id
from .release import told as release_told

AUDIT_EVENT = "spool_destroy"
APPROVAL_KINDS = ("deprovisioning", "forensic")
_MARKER_MAX_BYTES = MARKER_MAX_BYTES  # `.destroying` holds a few ids and four digests; a larger one is never written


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
    released: str = ""  # the id of the founders' release (Q-1028) this run went on under; "" if none


def destroy(directory: str | os.PathLike[str], *, stream: str, instance_id: str, drained: DrainReport | None,
            approval: DestroyApproval, operator: PlatformOperator,
            platform_stream: Callable[[str, Mapping[str, Any]], None],
            clock: Callable[[], str] | None = None, release: FileRelease | None = None) -> DestroyReport:
    """One run for one stream. Raises `DestroyRefused` with nothing unlinked; else returns the report. Every run,
    refused or not, goes to `platform_stream` with its operator and approval; a start that cannot be told is refused.
    `release`: the founders' release of a file that cannot be proven whole (Q-1028, `release.py`), else None. Who
    signed it, that its two writings are genuine and distinct, their times, that its sealed copy exists, and the drain
    report are facts the caller proves; the spool checks their shape and match only."""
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
        if release is not None:
            try:
                check_shape(release, instance_id, stream, _staff_subject)
            except ReleaseRefused as exc:
                raise DestroyRefused(exc.reason) from None
        path = os.path.join(os.fspath(directory), FILE_NAMES[stream])
        late = os.path.join(os.fspath(directory), LATE_FILE_NAME) if stream == "tenant" else None
        try:
            if not _left(path, late, marker_too=True):  # #1145 L5: before `_locked`, which creates lock files
                raise DestroyRefused("destroy_nothing_there")
        except OSError:
            raise DestroyRefused("destroy_file_unseen") from None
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
            marker = _read_marker(path, instance_id, stream, late) if report.resumed else None
            if marker is not None and marker["approval"] != base["approval"]:
                raise DestroyRefused("destroy_approval_differs")  # #1145 L3
            if marker is None or _there(path):  # #1145 M1: nothing unlinked yet, so every first check, with a drain
                parts, gaps = _first_checks(path, late, stream, instance_id, drained, collect=release is not None)
                if marker is not None and marker["parts"] != parts:
                    raise DestroyRefused("destroy_files_changed_since_drain")
                kept = _released(release, parts, gaps, now, os.fspath(directory))  # nothing unlinked yet: a new
                _tell_release(told, release)  # valid release may replace the marker's
                _write_marker(path, {"instance_id": instance_id, "stream": stream, "approval": base["approval"],
                                     "parts": parts, "release": kept, "time": now()})  # again: an earlier fsync of it
            else:  # may have failed
                kept = marker.get("release")
                if (kept or {}).get("id") != (None if release is None else release_id(release)):
                    raise DestroyRefused("destroy_release_differs")  # the main file is gone: the marker binds
                _rerun_checks(path, late, marker["parts"], corrupt_ok="corrupt" in (kept or {}).get("gaps", ()))
                _tell_release(told, release)
            report.released = (kept or {}).get("id", "")
            _unlink_all(path, late, report, corrupt_too="corrupt" in (kept or {}).get("gaps", ()))
            if not report.stopped:
                report.left = _left(path, late)  # an OSError here: `failed`, and `.destroying` stays
                if report.left:
                    report.stopped = "names left that are not the spool's own"
            if not report.stopped:
                try:
                    told(outcome="files_gone", removed=len(report.removed), release=report.released)
                except Exception:  # noqa: BLE001 - `.destroying` stays; the next run tells it again
                    report.stopped = "the end could not be told to the platform stream"
            if not report.stopped:
                step = os.path.basename(path) + DESTROY_MARKER_SUFFIX
                try:  # renamed, never unlinked: no moment without a marker (#1145 L7)
                    os.rename(path + DESTROY_MARKER_SUFFIX, path + tombstone_suffix(instance_id))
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
                    told(outcome="stopped", reason=report.stopped, left=len(report.left), release=report.released)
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


def _first_checks(path: str, late: str | None, stream: str, instance_id: str, drained: Any,
                  collect: bool) -> tuple[dict[str, str], list[str]]:
    """Today's first checks in today's order. Each thing that keeps the file from being proven whole is a gap: refused
    with its reason as before, unless `collect` (a release is given, or `release_facts` asks), when it is listed."""
    gaps: list[str] = []

    def gap(name: str, reason: str) -> None:
        if not collect:
            raise DestroyRefused(reason)
        gaps.append(gap_text(name))

    if not _there(path):
        leftover = _left(path, late, marker_too=True)
        raise DestroyRefused("destroy_main_file_missing" if leftover else "destroy_nothing_there")
    if _there(path + CORRUPT_MARKER_SUFFIX):
        gap("corrupt", "destroy_file_corrupt")  # 7.3 keeps it for forensics; only a release lets it go (Q-1028)
    if drained is None and gaps == ["corrupt"]:
        gaps.append("not_drained")  # the drain refuses a `.corrupt` file; a wrong or unfinished report never counts
        if not _owner_read(path, instance_id, stream):
            gaps.append("owner_unread")  # the instance is then the caller's claim: the release names the folder
    elif not isinstance(drained, DrainReport) or (drained.instance_id, drained.stream) != (instance_id, stream):
        raise DestroyRefused("destroy_no_drain_of_this_file")
    elif drained.stopped or not drained.finish_audited:
        raise DestroyRefused("destroy_drain_not_finished")
    else:
        if drained.tail in ("unread_bytes", "not_walked"):
            gap(f"log_tail:{drained.tail}", "destroy_drain_left_wal_unread")
        elif drained.tail == "no_commit":  # Q-1028: refused as the late file's, until released
            gap("log_tail:no_commit", "destroy_drain_left_wal_without_commit")
        if late is not None:
            why = "destroy_drain_left_late_file_unread"
            if drained.late not in ("absent", "rows"):
                gap(f"late_file_not_read:{drained.late or 'unknown'}", why)
            elif drained.late == "rows":
                if drained.late_tail != "ends_at_commit":
                    gap(f"late_log_tail:{drained.late_tail or 'unknown'}", why)
                if drained.late_limit != "not_reached":
                    gap(f"late_rows_limit:{drained.late_limit or 'unknown'}", why)
    try:
        parts = file_digests(path, late)
        if "not_drained" in gaps:
            base, late_base = os.path.basename(path), None if late is None else os.path.basename(late)
            if parts[base + "-wal"] == ABSENT:
                gaps.append("wal_absent")
            if late_base is not None and parts[late_base] != ABSENT:
                gaps.append("late_file_not_read:not_drained")
                if parts[late_base + "-wal"] == ABSENT:
                    gaps.append("late_wal_absent")
            elif late_base is not None and parts[late_base + "-wal"] != ABSENT:
                gaps.append("late_main_absent")  # a late `-wal` without its file: the rows only it held go too
        elif not drained.files or joined_digest(parts) != drained.files:
            raise DestroyRefused("destroy_files_changed_since_drain")
        _one_name_each(path, late)
    except (OSError, MainFileUnseen):
        raise DestroyRefused("destroy_file_unseen") from None
    return parts, gaps


def _owner_read(path: str, instance_id: str, stream: str) -> bool:
    """With no drain nothing else ties the file to the instance named (read of #1173, F1). The owner row, read as the
    drain reads it (`late_start._tenant_view`, `-shm` never written); where that gives none, from the main file alone
    (`immutable`: no side file read or made; the instance id is written once, at creation). Another instance or stream
    in either read: refused. True only for this instance and stream read with the `-wal`, or from the main file with the
    `-wal` gone. Anything else (an error, no row, a wrong type, a match in the main file alone beside a `-wal`): False,
    "cannot be read", never a match."""
    from .spool import SpoolFile  # noqa: PLC0415
    try:
        main, sides = look_all(path, "the file")
    except Exception:  # noqa: BLE001 - a failing look: cannot be read
        return False
    if main is None or why_not_ours(main, sides) is not None:
        return False
    row = None
    if sides["-wal"] is not None and sides["-shm"] is not None:
        row = _owner_row(path, main, sides, lambda: _tenant_view(path, SpoolFile._set_pragmas, LateCheck("rows"),
                                                                 shm_ro=True)[0])
    alone = row is None
    if alone:
        row = _owner_row(path, main, sides, lambda: sqlite3.connect(
            "file:" + urllib.parse.quote(path) + "?mode=ro&immutable=1", uri=True, isolation_level=None,
            check_same_thread=False))
    if row is None:
        return False
    if row != (instance_id.encode(), stream.encode()):
        raise DestroyRefused("destroy_file_of_another_instance")
    return not (alone and sides["-wal"] is not None)


def _owner_row(path: str, main: os.stat_result, sides: dict[str, Any],
               connect: Callable[[], sqlite3.Connection | None]) -> tuple[bytes, bytes] | None:
    """The owner row's instance id and stream as bytes, or None for any error, no row or a wrong type."""
    try:
        conn = connect()
        if conn is None:
            return None
        try:
            if changed(path, "the file", main, sides) is not None:
                return None
            conn.execute("PRAGMA trusted_schema=OFF").fetchall()
            conn.text_factory = bytes
            row = conn.execute("SELECT instance_id, stream FROM owner WHERE one = 1").fetchone()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - a reading error of any kind is "cannot be read", never a match
        return None
    return (row[0], row[1]) if row is not None and all(isinstance(v, bytes) for v in row) else None


def _released(release: FileRelease | None, parts: dict[str, str], gaps: list[str],
              now: Callable[[], str], folder: str) -> dict[str, Any] | None:
    """Q-1028: with gaps, only a release that names exactly them and these files goes on; never one with no gap."""
    if release is None:
        return None
    if not gaps:
        raise DestroyRefused("release_not_needed")  # never a general override
    try:
        check_match(release, sha256=joined_digest(parts), gaps=gaps, now=now(), folder=folder)
    except ReleaseRefused as exc:
        raise DestroyRefused(exc.reason) from None
    return note(release)


def _tell_release(told: Callable[..., None], release: FileRelease | None) -> None:
    """6.8: the release goes to the platform stream before `.destroying` is written (or a stopped run goes on)."""
    if release is None:
        return
    try:
        told(outcome="released", **release_told(release))
    except Exception as exc:  # noqa: BLE001 - an unaudited release unlinks nothing
        raise DestroyRefused("destroy_release_unaudited") from exc


def release_facts(directory: str | os.PathLike[str], *, stream: str, instance_id: str,
                  drained: DrainReport | None) -> ReleaseFacts:
    """What the founders sign (Q-1028): read under the destroy's own locks, with the destroy's own gap list, changing
    no name and no byte but the lock files a destroy also takes. Raises `DestroyRefused` as the destroy would."""
    if not isinstance(stream, str) or stream not in FILE_NAMES:
        raise DestroyRefused("destroy_stream_unknown")
    if not _instance_ok(instance_id):
        raise DestroyRefused("destroy_instance_id_required")
    path = os.path.join(os.fspath(directory), FILE_NAMES[stream])
    late = os.path.join(os.fspath(directory), LATE_FILE_NAME) if stream == "tenant" else None
    try:
        if not _left(path, late, marker_too=True):
            raise DestroyRefused("destroy_nothing_there")
    except OSError:
        raise DestroyRefused("destroy_file_unseen") from None
    try:
        locks = _locked(path, late is not None)
        locks.__enter__()
    except DrainRefused as exc:
        raise DestroyRefused(exc.reason.replace("drain_", "destroy_", 1)) from None
    try:
        parts, gaps = _first_checks(path, late, stream, instance_id, drained, collect=True)
        return ReleaseFacts(FILE_NAMES[stream], parts, joined_digest(parts), tuple(gaps),
                            os.fspath(directory) if "owner_unread" in gaps else "")
    finally:
        locks.__exit__(None, None, None)


def _rerun_checks(path: str, late: str | None, parts: Mapping[str, str], corrupt_ok: bool = False) -> None:
    """#1145 M1: the main file is gone, so an earlier run passed the first checks and began. Each digested file still
    there (main, `-wal`, late, late `-wal`) is one the drain read (the digest the marker holds); every file and side
    file there has one name; no `.corrupt` came, unless the marker's release names it (Q-1028). An absent one counts as
    removed (N1); `-shm` bytes are not digested (N3)."""
    if not corrupt_ok and _there(path + CORRUPT_MARKER_SUFFIX):
        raise DestroyRefused("destroy_file_corrupt")
    try:
        _one_name_each(path, late)
        folder = os.path.dirname(path)
        if any(file_digest(os.path.join(folder, name)) not in (ABSENT, part) for name, part in parts.items()):
            raise DestroyRefused("destroy_files_changed_since_drain")
    except (OSError, MainFileUnseen):
        raise DestroyRefused("destroy_file_unseen") from None


def _one_name_each(path: str, late: str | None) -> None:
    for name, what in ((path, "the file"), (late, "the late file")):
        if name is not None and why_not_ours(*look_all(name, what)) is not None:
            raise DestroyRefused("destroy_file_not_ours")  # a second name would keep the data after the unlink


def _write_marker(path: str, content: Mapping[str, Any]) -> None:
    data = json.dumps(content).encode("utf-8")
    try:
        if len(data) > _MARKER_MAX_BYTES:  # never written, so a run after a stop can always read it whole
            raise OSError("the marker is too long")
        # #1145 round 3, Low 3: no link followed, no wait on a pipe, and emptied only once it is a regular file with
        # one name, so a second name of a file elsewhere is never written through
        fd = os.open(path + DESTROY_MARKER_SUFFIX,
                     os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
        try:
            found = os.fstat(fd)
            if not stat.S_ISREG(found.st_mode) or found.st_nlink != 1:
                raise OSError("the marker is not a regular file with one name")
            os.ftruncate(fd, 0)
            if os.write(fd, data) != len(data):
                raise OSError("a short write")
            os.fsync(fd)
        finally:
            os.close(fd)
        _sync(os.path.dirname(path))
    except OSError:
        raise DestroyRefused("destroy_marker_unwritten") from None  # a half-written marker still stops every start


def _read_marker(path: str, instance_id: str, stream: str, late: str | None) -> dict[str, Any] | None:
    """The marker an earlier run of this file wrote whole: its ids, approval and file digests. None: cut short (it is
    fsynced before the first unlink, so nothing was unlinked) or not whole, so only the first checks may go on; with
    the main file gone that is refused (`destroy_main_file_missing`), never guessed."""
    try:
        fd = os.open(path + DESTROY_MARKER_SUFFIX, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            content = json.loads(os.read(fd, _MARKER_MAX_BYTES + 1))
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return None
    if not isinstance(content, dict) or (content.get("instance_id"), content.get("stream")) != (instance_id, stream):
        raise DestroyRefused("destroy_marker_of_another_file")
    if not marker_whole(content, os.path.basename(path), None if late is None else os.path.basename(late)):
        return None
    return content


def _unlink_all(path: str, late: str | None, report: DestroyReport, corrupt_too: bool = False) -> None:
    folder, step = os.path.dirname(path), "the folder"
    groups = [[path], [path + s for s in SIDES]]
    if late is not None:
        groups += [[late], [late + s for s in SIDES]]
    try:
        stops = os.path.basename(path) + STOP_MARKER_INFIX
        groups.append([path + FAILED_MARKER_SUFFIX] + [path + CORRUPT_MARKER_SUFFIX] * corrupt_too + sorted(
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
    """Every name of the file (and of the late file) still there, but: its `.lock` while that is an empty plain file
    with one name (`file_guard.lock_plain`, #1145 round 3); a `.destroyed.<id>` name that holds a whole marker of this
    stream whose instance id hashes to the name (`file_guard.tombstone_at`, N2); and `.destroying`, unless
    `marker_too`. Anything else at a marker's name is left, so the last rename replaces only a whole marker of this
    instance and stream (one a stopped run renamed already), never anything else at that name (N4)."""
    folder, keep = os.path.dirname(path), set() if marker_too else {DESTROY_MARKER_SUFFIX}
    bases = [os.path.basename(path)] + ([LATE_FILE_NAME] if late is not None else [])
    return sorted(n for n in os.listdir(folder) for b in bases if n.startswith(b) and n[len(b):] not in keep
                  and not (n[len(b):] == LOCK_SUFFIX and lock_plain(os.path.join(folder, n)))
                  and not (b != LATE_FILE_NAME and tombstone_at(folder, b, n[len(b):])))  # #1145 N2: its content too


def _sync(folder: str) -> None:
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
