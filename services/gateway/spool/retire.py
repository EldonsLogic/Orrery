"""PLT-028 slice 7: the active inventory probe of 4.5 (gateway-audit-spool.md 2.3), its per-tenant twin for the
deprovisioning probe (ADR-0069 5.5, GLB-T44), and step 4 of leaving `failed_closed` (7.4): a key version retires only
through the probe, after the files that need it are destroyed (`destroy.py`).

`probe` visits every place it is given and reports every reason, never only the first. A place is a spool directory of
the INF-001 inventory, attached or detached, or the folder of a preserved failed or corrupt file. An attached instance
is asked (`key_dependents`, `tenant_dependents` of both files, each the file of that instance and stream; they check
the file first, `reads.py` `_check_whole`, #1145 round 5); any other folder is listed, then each file is opened
read-only under its own `flock` (never created: an unmounted, empty mount point stays empty) with `readonly_shm=1`, so
no name and no byte changes, and counted with plain `count(*)` over each table itself (`NOT INDEXED`: never an index,
#1145 round 3); no key needs to load; then it is listed again, still under the tenant lock. Anything that is not a
clean count is a refusal, never a 0: an empty inventory; a folder that cannot be listed, or whose spool names changed
while it was read; a file that is not there unless the inventory says it was destroyed (a `.destroyed.<id>` marker
beside it does not say so); a side file or marker without its main file; a `.destroying` or `.corrupt` marker; a held
or missing lock; a file that fails the checks of `file_guard`, `integrity_check` (#1145 round 3: `quick_check` does not
compare an index's entries with its table) or the schema, names another instance or stream, or whose rows are fewer
than its checkpoint says; a file that fails a check of step 4 that needs no key (`step4:<check>`: a row or open row lost
with its index, or columns that differ from the body) or whose `usage` differs from its rows (`usage_differs`), and a
late file with no row (`late_file_empty`) (#1145 round 5); a `.lock` that is not an empty plain file with one name
(`lock_not_plain`); `-wal` bytes not read or not walked; a late `-wal` with no commit; a name of the spool that is not
one of its own (a `.destroyed.<id>` name counts as the marker only with the marker's content,
`file_guard.tombstone_at`); any error. What it cannot see is in README condition 21: a copy under another name, a copy
beside an attached instance's files (never listed), `usage` rows, rows already off the disk (a cut `-wal`), a file
whole and consistent that lost its newest rows (rewritten through SQLite, or an older copy put back, also in a detached
folder: the probe asks no store), and what only a key shows (a row's tenant changed with its body, index and `usage`
while the key it names is not loaded, without an instance and under a running `key_missing` instance alike). An
attached instance's files are checked one after the other, each read whole (cost in `_check_whole`).

Our readings, provisional (P), where the spec is silent (README condition 21): a `.corrupt` file is never counted (7.3
keeps it for forensics; the probe cannot tell its rows), so the keys it names wait; the rows are counted whether or not
their MAC verifies (no key is loaded here); `used_keys` does not count in `deps(k)` (4.5 names `records`,
`open_intents`, `late` and the checkpoint only).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import errno
import fcntl
import os
import stat
from typing import Any, Callable, Iterable, Mapping

from .constants import (
    CORRUPT_MARKER_SUFFIX, DESTROY_MARKER_SUFFIX, FAILED_MARKER_SUFFIX, FILE_NAMES, INTEGRITY_CHECK, LATE_FILE_NAME,
    LOCK_SUFFIX, STOP_MARKER_INFIX,
)
from .crypto import KeyProvider, key_id_ok
from .errors import RecordRefused
from .file_guard import SIDES, is_tombstone, lock_plain, tombstone_at
from .late_start import LateCheck, _tenant_view
from .recovery import VERIFY_FAILED, strict_text, verify_file
from .rows import check_tenant_id
from .schema import LATE_DDL, SCHEMA_SQL, expected_schema

_BASES = (*FILE_NAMES.values(), LATE_FILE_NAME)
_KNOWN = (*SIDES, LOCK_SUFFIX, FAILED_MARKER_SUFFIX, CORRUPT_MARKER_SUFFIX, DESTROY_MARKER_SUFFIX)
_LOCK_OPEN = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC  # no O_CREAT; a read-only mount is read


class _NoKeys:
    """No key loads: `verify_file` then runs the key-free checks of step 4 only (N7) and no key is asked for."""

    def loads(self, key_id: str) -> bool:
        return False

    def derived(self, key_id: str) -> tuple[bytes, bytes]:
        raise KeyError(key_id)


class _Refuse(Exception):
    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class SpoolPlace:
    """One place of the inventory. `live`: the serving files of an attached instance, by stream; they are asked,
    not opened. `destroyed`: the streams the inventory records as destroyed (7.4 step 3); only for them is "not there"
    a 0."""

    directory: str
    instance_id: str
    live: Mapping[str, Any] | None = None
    destroyed: frozenset[str] = frozenset()


@dataclass
class ProbeAnswer:
    count: int = 0
    found: list[tuple[str, str, int]] = field(default_factory=list)  # (directory, file, rows), every file counted
    refused: list[tuple[str, str]] = field(default_factory=list)  # (directory, why): each one fails the probe
    retired: bool = False

    @property
    def clear(self) -> bool:
        """No place refused and nothing depends: only then may a key retire (4.5) or a tenant be found in none."""
        return not self.refused and self.count == 0


def probe(places: Iterable[SpoolPlace], *, key_id: str | None = None, tenant_id: str | None = None) -> ProbeAnswer:
    """`deps(k)` over every place (4.5), or the rows of one tenant (ADR-0069 5.5): give exactly one of the two."""
    if (key_id is None) == (tenant_id is None):
        raise ValueError("probe for a key_id or for a tenant_id")
    if key_id is not None and not key_id_ok(key_id):
        raise RecordRefused("the key id is empty, not text or too long")
    if tenant_id is not None:
        check_tenant_id(tenant_id, allow_empty=False)
    answer, places = ProbeAnswer(), list(places)
    if not places:
        answer.refused.append(("", "inventory_empty"))
    for place in places:
        where = str(getattr(place, "directory", ""))
        try:
            if not isinstance(place, SpoolPlace) or not isinstance(place.instance_id, str):
                raise _Refuse("place_malformed")
            if place.live is not None:
                _ask(place, key_id, tenant_id, answer)
            else:
                _visit(place, key_id, tenant_id, answer)
        except _Refuse as exc:
            answer.refused.append((where, exc.why))
        except Exception as exc:  # noqa: BLE001 - no reason named: still never a 0
            answer.refused.append((where, f"probe_failed:{type(exc).__name__}"))
    return answer


def retire_key(places: Iterable[SpoolPlace], key_id: str, *, keys: KeyProvider,
               retire: Callable[[str], None]) -> ProbeAnswer:
    """7.4 step 4 and 4.5: the key administrator's request. `retire(key_id)` is called only on a clear probe, and never
    for the key the provider gives as current (rotation never waits on deps; retirement does). Nothing is recorded or
    alerted here (#1145 round 3, Low 4): the caller must record every answer, a retirement and a refusal with its
    reasons, and alert on a refusal (README condition 21)."""
    answer = probe(places, key_id=key_id)
    try:
        current = keys.current_key_id()
    except Exception:  # noqa: BLE001 - the current key unknown: it might be this one
        answer.refused.append(("", "current_key_unknown"))
    else:
        if current == key_id:
            answer.refused.append(("", "key_is_current"))
    if answer.clear:
        retire(key_id)
        answer.retired = True
    return answer


def _ask(place: SpoolPlace, key_id: str | None, tenant_id: str | None, answer: ProbeAnswer) -> None:
    for stream in FILE_NAMES:
        live = place.live.get(stream) if isinstance(place.live, Mapping) else None
        if live is None:
            raise _Refuse(f"instance_file_missing:{stream}")
        if (getattr(live, "instance_id", None), getattr(live, "stream", None)) != (place.instance_id, stream):
            raise _Refuse(f"instance_file_mismatch:{stream}")  # #1145 L2: a mixed-up map never answers 0
        try:
            n = live.key_dependents(key_id) if key_id is not None else live.tenant_dependents(tenant_id)
        except Exception:  # noqa: BLE001 - 4.5: an instance not answering refuses
            raise _Refuse(f"instance_not_answering:{stream}") from None
        if type(n) is not int or n < 0:
            raise _Refuse(f"instance_not_answering:{stream}")
        answer.found.append((place.directory, FILE_NAMES[stream], n))
        answer.count += n


def _visit(place: SpoolPlace, key_id: str | None, tenant_id: str | None, answer: ProbeAnswer) -> None:
    directory = os.fspath(place.directory)
    present = _names(directory)
    streams = {name: stream for stream, name in FILE_NAMES.items()}
    tenant_lock = None
    try:
        for base in _BASES:
            have, stream = present[base], streams.get(base)
            if DESTROY_MARKER_SUFFIX in have:
                raise _Refuse("destroy_unfinished")
            if CORRUPT_MARKER_SUFFIX in have:
                raise _Refuse("file_corrupt")
            if LOCK_SUFFIX in have and "" not in have and not lock_plain(os.path.join(directory, base + LOCK_SUFFIX)):
                raise _Refuse("lock_not_plain")  # #1145 round 3, Low 1: a file moved onto the lock's name
            if "" not in have:
                if {x for x in have if not is_tombstone(x)} - {LOCK_SUFFIX}:
                    raise _Refuse("side_file_without_main")
                if stream is not None and stream not in place.destroyed:
                    raise _Refuse(f"file_absent:{stream}")  # empty is not zero: an unmounted volume looks the same
                continue
            fd = _lock(os.path.join(directory, base + LOCK_SUFFIX))
            if base == FILE_NAMES["tenant"]:
                tenant_lock = fd  # held while the late file is read (the start's order)
            try:
                n = _count(os.path.join(directory, base), stream, place.instance_id, key_id, tenant_id)
            finally:
                if fd is not tenant_lock:
                    os.close(fd)
            answer.found.append((directory, base, n))
            answer.count += n
        if _names(directory) != present:  # #1145 L1: under the tenant lock, so a late file made since is seen here
            raise _Refuse("folder_changed")
    finally:
        if tenant_lock is not None:
            os.close(tenant_lock)


def _names(directory: str) -> dict[str, set[str]]:
    """The spool's names in the folder, by file; a name of the spool that is not one of its own refuses."""
    try:
        names = os.listdir(directory)
    except OSError as exc:
        raise _Refuse(f"volume_unreachable:{errno.errorcode.get(exc.errno or 0, 'error')}") from None
    present: dict[str, set[str]] = {base: set() for base in _BASES}
    for name in names:
        base = next((b for b in _BASES if name.startswith(b)), None)
        if base is None:
            continue
        suffix = name[len(base):]
        if suffix not in ("", *_KNOWN) and not (base != LATE_FILE_NAME and (
                suffix.startswith(STOP_MARKER_INFIX) or tombstone_at(directory, base, suffix))):
            raise _Refuse("unknown_spool_name")  # never counted as nothing: it may be a copy of a file (#1145 N2)
        present[base].add(suffix)
    return present


def _lock(lock_path: str) -> int:
    try:
        fd = os.open(lock_path, _LOCK_OPEN)
    except FileNotFoundError:
        raise _Refuse("lock_missing") from None
    except OSError:
        raise _Refuse("lock_unseen") from None
    try:
        found = os.fstat(fd)
        if not stat.S_ISREG(found.st_mode):
            raise _Refuse("lock_not_regular")
        if found.st_size or found.st_nlink != 1:
            raise _Refuse("lock_not_plain")  # a file moved onto the lock's name holds its rows there
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise _Refuse("file_locked") from None  # a serving instance: give it as `live`
    except BaseException:
        os.close(fd)
        raise
    return fd


def _count(path: str, stream: str | None, instance_id: str, key_id: str | None, tenant_id: str | None) -> int:
    from .spool import SpoolFile  # noqa: PLC0415 - the one rule for the pragmas
    scratch = LateCheck("rows")
    conn, why = _tenant_view(path, SpoolFile._set_pragmas, scratch, shm_ro=True)
    if conn is None:
        raise _Refuse(f"file_unread:{why}")
    try:
        if scratch.tenant_wal_unread is None or scratch.tenant_wal_unread:
            raise _Refuse("wal_unread")
        if stream is None and not scratch.tenant_wal_commit:
            raise _Refuse("late_wal_without_commit")  # TX10 never checkpoints: its rows may be lost
        if conn.execute(INTEGRITY_CHECK).fetchall() != [(b"ok",)]:
            raise _Refuse("integrity_check")  # #1145 round 3: every index against its table; any damage refuses
        schema = {tuple(v.decode() if isinstance(v, bytes) else v for v in row) for row in conn.execute(SCHEMA_SQL)}
        if schema != (expected_schema((LATE_DDL,)) if stream is None else expected_schema()):
            raise _Refuse("schema")
        if stream is None:
            if conn.execute("SELECT count(*) FROM late NOT INDEXED").fetchone()[0] == 0:
                raise _Refuse("late_file_empty")  # #1145 round 5: TX10 makes the table with its first rows, never empty
            column, value = ("key_id", key_id) if key_id is not None else ("tenant_id", tenant_id)
            return conn.execute(f"SELECT count(*) FROM late NOT INDEXED WHERE {column} = ?", (value,)).fetchone()[0]
        owner = conn.execute("SELECT instance_id, stream FROM owner WHERE one = 1").fetchone()
        if owner != (instance_id.encode(), stream.encode()):
            raise _Refuse("file_of_another_instance")
        (kept,) = conn.execute("SELECT head_seq - pruned_through FROM checkpoint WHERE one = 1").fetchone()
        if conn.execute("SELECT count(*) FROM records NOT INDEXED").fetchone()[0] != kept:  # the table, never an index
            raise _Refuse("rows_missing")
        conn.text_factory = strict_text  # as the start reads it; the checks above compared bytes
        result = verify_file(conn, _NoKeys(), instance_id, stream)  # #1145 round 5: step 4 without a key (N7)
        if result.status == VERIFY_FAILED:
            raise _Refuse("step4:" + result.reason.split(":")[0])  # the reason's ids stay out of the answer
        if not result.usage_ok:
            raise _Refuse("usage_differs")  # the one check that counts an open row whose intent is pruned
        if key_id is not None:
            return conn.execute(
                "SELECT (SELECT count(*) FROM records NOT INDEXED WHERE key_id = :v) + (SELECT count(*) FROM "
                "open_intents NOT INDEXED WHERE key_id = :v) + (SELECT count(*) FROM checkpoint WHERE "
                "active_key_id = :v)",
                {"v": key_id}).fetchone()[0]
        return conn.execute(
            "SELECT (SELECT count(*) FROM records NOT INDEXED WHERE tenant_id = :v) + (SELECT count(*) FROM "
            "open_intents NOT INDEXED WHERE tenant_id = :v)", {"v": tenant_id}).fetchone()[0]
    except UnicodeDecodeError:
        raise _Refuse("schema") from None
    finally:
        conn.close()
