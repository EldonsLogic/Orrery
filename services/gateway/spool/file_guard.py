"""PLT-028 slice 3, fix round 1 of #1116 (H2, H3, M2): what a stopped file and its side files must pass before SQLite
opens them read-only, and the walk of a `-wal` that says how many of its bytes SQLite could not read.

`why_not_ours` looks with `lstat` only, so it runs before anything is opened: the main file, its `-wal` and its `-shm`
must each be a plain file with one name, owned by this process's user, with no rights for group or others (the spool
creates every file owner-only, and SQLite gives the side files the main file's mode); a `-journal` must not be there
(the spool runs in WAL mode, and SQLite opens a `-journal` at once to look for a hot journal: a pipe there hangs the
open). A side file with a second name is another file too: SQLite's read-only open rewrites the `-shm`, and closing a
descriptor of a file that is another log's main file ends that log's locks in this process. The caller looks again
between `sqlite3.connect` and the first statement, where SQLite opens the side files.

`ro_uri` is a plain read-only open, so SQLite rebuilds the `-shm` (only that, and only of a file that passed the
checks). `readonly_shm=1` was probed and not taken (SQLite 3.45.1): it leaves the `-shm` alone, but turns a damaged
`-wal` into `SQLITE_PROTOCOL`, an error that only says "not now", so every start would stop without a marker.

`wal_walk` reads a `-wal` as SQLite does (header, salts, cumulative checksums, commit frames) and returns the bytes
after the last commit SQLite can read, and whether it read any commit. The bytes may be an honest tail (a kill inside
COMMIT; frames of an older generation after a checkpoint started the log again) or a commit that was cut or damaged:
rows there may be missing, so the page says "may be missing", never "damaged". A late file with rows whose `-wal` holds
no commit was cut (TX10 never checkpoints on close, and the log keeps its frames after a checkpoint until the next
write). A `-wal` cut exactly at a commit cannot be seen this way.

Fix round 2 of #1116 (N1): the tenant file's `-wal` is walked too, with `older_frames_read`. A log that SQLite started
again after a checkpoint keeps the older frames behind the new ones, and the tenant file checkpoints as it serves, so
those bytes are the usual state of an honest stopped file: they were in the main file before the log started again
(SQLite adds 1 to the first salt and the sequence number each time, and draws a new second salt). A tail whose every
frame has a second salt not the log's and a first salt 1 to `sequence` below the log's is such an older log and counts
0; any other tail (salts of this log, one half equal, too short to hold its salts) counts in full. A last commit that
never reached the disk over older bytes looks like them (it was not durable, unless the disk lied about a sync).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import struct
import urllib.parse

from .constants import FILE_NAMES, LATE_FILE_NAME
from .errors import MainFileUnseen
from .release import note_whole

SIDES = ("-wal", "-shm", "-journal")
ABSENT = "absent"
TOMBSTONE_INFIX = ".destroyed."
MARKER_MAX_BYTES = 4096  # `.destroying` holds a few ids and four digests, under 1 KiB; a larger one is never written
WAL_WALK_MAX_BYTES = 64 * 1024 * 1024  # `journal_size_limit`; a larger `-wal` is not walked: its tail is unknown
_WAL_MAGIC = (0x377F0682, 0x377F0683)
_WAL_VERSION = 3007000


def files_digest(path: str, late: str | None) -> str:
    """Slice 7 (7.4 step 3): what a drain read and a destroy deletes is the same. SHA-256 over `file_digests`: the main
    file and its `-wal` (and the late file and its `-wal` at `late`), each named; the `-shm` holds no row. Read without
    following a link; an `OSError` is for the caller (no digest is never a match)."""
    return joined_digest(file_digests(path, late))


def file_digests(path: str, late: str | None) -> dict[str, str]:
    """#1145 M1: each of those files on its own, by name: SHA-256 of its length and bytes, or `absent`. A destroy keeps
    them in `.destroying`, so a run after a stop can check each file still there against what the drain read."""
    return {os.path.basename(name): file_digest(name)
            for name in (path, path + "-wal") + (() if late is None else (late, late + "-wal"))}


def file_digest(name: str) -> str:
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return ABSENT
    try:
        digest = hashlib.sha256(os.fstat(fd).st_size.to_bytes(8, "big"))
        while chunk := os.read(fd, 1 << 20):
            digest.update(chunk)
    finally:
        os.close(fd)
    return digest.hexdigest()


def joined_digest(parts: dict[str, str]) -> str:
    return hashlib.sha256(b"".join(f"{name}\0{part}\0".encode() for name, part in parts.items())).hexdigest()


def tombstone_suffix(instance_id: str) -> str:
    """#1145 L7: `<name>.destroyed.<SHA-256 of the instance id>`, what `.destroying` becomes when a destroy ends. A
    start of that instance id beside it refuses (`instance_destroyed`); another id is not stopped and leaves it."""
    return TOMBSTONE_INFIX + hashlib.sha256(instance_id.encode("utf-8", "surrogatepass")).hexdigest()


def is_tombstone(suffix: str) -> bool:
    """The exact form only: a name that merely starts so (`.destroyed.copy`) may hold data and is not one."""
    return re.fullmatch(r"\.destroyed\.[0-9a-f]{64}", suffix) is not None


def marker_whole(content: dict, base: str, late: str | None) -> bool:
    """The parts of a `.destroying` (and of what it becomes) besides its ids: an approval and each digested file's
    digest, by name (the main file and its `-wal`, and the late pair at `late`), each 64 hex or `absent`; and the
    founders' release, absent or as `release.note` writes it (Q-1028)."""
    parts = content.get("parts")
    names = [base, base + "-wal"] + ([] if late is None else [late, late + "-wal"])
    return isinstance(content.get("approval"), str) and isinstance(parts, dict) and list(parts) == names \
        and note_whole(content.get("release")) and all(isinstance(p, str) and (p == ABSENT or re.fullmatch("[0-9a-f]{64}", p) is not None)
                for p in parts.values())


def tombstone_at(folder: str, base: str, suffix: str) -> bool:
    """#1145 N2: `<base><suffix>` is the `.destroyed.<id>` marker only when the name has the exact form and the file is
    a small regular file with one name holding the marker's own content: a whole `.destroying` of the stream of `base`
    whose instance id has the SHA-256 the name holds. Anything else under that name (a database file, a link, a file
    edited, emptied or unreadable) is not one: the probe refuses it (`unknown_spool_name`) and the destroy lists it as
    left, never "gone". Looked at by `lstat` first, so a second name of a live file is never opened (closing it would
    end that file's locks in this process)."""
    stream = next((s for s, name in FILE_NAMES.items() if name == base), None)
    if stream is None or not is_tombstone(suffix):
        return False
    name = os.path.join(folder, base + suffix)
    try:
        found = os.lstat(name)
        if not stat.S_ISREG(found.st_mode) or found.st_nlink != 1 or found.st_size > MARKER_MAX_BYTES:
            return False
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            if identity(os.fstat(fd)) != identity(found):  # swapped since the look; the read is bounded anyway
                return False
            content = json.loads(os.read(fd, MARKER_MAX_BYTES + 1))
        finally:
            os.close(fd)
    except (OSError, ValueError, RecursionError):  # never a marker: both callers then refuse or list it
        return False
    return isinstance(content, dict) and content.get("stream") == stream \
        and isinstance(content.get("instance_id"), str) and tombstone_suffix(content["instance_id"]) == suffix \
        and marker_whole(content, base, LATE_FILE_NAME if stream == "tenant" else None)


def lock_plain(name: str) -> bool:
    """#1145 round 3, Low 1: a `.lock` as the spool makes it, an empty regular file with one name, by `lstat` only.
    Anything else at that name (a file moved onto it, a link, a pipe, a folder, a look that fails) may hold rows: the
    probe refuses it (`lock_not_plain`) and the destroy lists it as left, never "gone"."""
    try:
        found = os.lstat(name)
    except OSError:
        return False
    return stat.S_ISREG(found.st_mode) and found.st_nlink == 1 and found.st_size == 0


def identity(found: os.stat_result | None) -> tuple[int, int] | None:
    return None if found is None else (found.st_dev, found.st_ino)


def _look(path: str, what: str) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise MainFileUnseen.of(what, exc) from exc


def look_all(path: str, what: str) -> tuple[os.stat_result | None, dict[str, os.stat_result | None]]:
    """The main file and each side file, by `lstat` only. A failing look raises `MainFileUnseen`."""
    return _look(path, what), {s: _look(path + s, f"the {s} file of {what}") for s in SIDES}


def plainly_ours(found: os.stat_result) -> bool:
    return stat.S_ISREG(found.st_mode) and found.st_nlink == 1 and found.st_uid == os.geteuid() \
        and not found.st_mode & 0o077


def why_not_ours(main: os.stat_result | None, sides: dict[str, os.stat_result | None]) -> str | None:
    """None if SQLite may open the file read-only; else `file_not_regular`, `file_not_ours` or `side_file_not_ours`."""
    if main is not None and not stat.S_ISREG(main.st_mode):
        return "file_not_regular"
    if main is not None and not plainly_ours(main):
        return "file_not_ours"
    for suffix, found in sides.items():
        if found is not None and (suffix == "-journal" or not plainly_ours(found)):
            return "side_file_not_ours"
    return None


def changed(path: str, what: str, main: os.stat_result | None,
            sides: dict[str, os.stat_result | None]) -> str | None:
    """The look again, before SQLite's first statement: the checks, then the same main file, `-wal` and `-shm`."""
    again, again_sides = look_all(path, what)
    why = why_not_ours(again, again_sides)
    if why is not None:
        return why
    if identity(again) != identity(main) or any(identity(again_sides[s]) != identity(sides[s]) for s in SIDES):
        return "file_replaced"
    return None


def ro_uri(path: str, *, shm_ro: bool = False) -> str:
    """`shm_ro` (slice 4, the 7.4 drain, which changes no side file): `readonly_shm=1` as well. Probed on SQLite 3.45.1:
    the `-shm` stays byte-identical, and a frame cut or damaged after a good log header gives the same rows as the plain
    read (SQLite reads the log itself, not the `-shm`). A log header that does not hold (one byte flipped, or the log
    cut to its header) gives `SQLITE_PROTOCOL`, where the plain read gives the rows of the main file alone, or "no such
    table"; a missing `-shm` gives `SQLITE_CANTOPEN`. The drain refuses both by name."""
    return "file:" + urllib.parse.quote(path) + "?mode=ro" + ("&readonly_shm=1" if shm_ro else "")


def _checksum(data: bytes, s0: int, s1: int, order: str) -> tuple[int, int]:
    for x0, x1 in struct.iter_unpack(order + "II", data):
        s0 = (s0 + x0 + s1) & 0xFFFFFFFF
        s1 = (s1 + x1 + s0) & 0xFFFFFFFF
    return s0, s1


def wal_walk(fd: int, *, older_frames_read: bool = False) -> tuple[int | None, bool]:
    """Bytes of the `-wal` at `fd` after the last commit SQLite can read (all of them if its header does not hold), and
    whether any commit was read; None bytes if it is over `WAL_WALK_MAX_BYTES` and was not walked (nothing known). An
    `OSError` is a failing look for the caller. `older_frames_read`: a tail that is all an older log's counts 0 (N1)."""
    size = os.fstat(fd).st_size
    if size == 0:
        return 0, False
    if size > WAL_WALK_MAX_BYTES:
        return None, False
    head = os.pread(fd, 32, 0)
    if len(head) < 32:
        return size, False
    magic, version, page, seq, salt1, salt2, c0, c1 = struct.unpack(">8I", head)
    if magic not in _WAL_MAGIC or version != _WAL_VERSION or not 512 <= page <= 65536 or page & (page - 1):
        return size, False
    order = ">" if magic & 1 else "<"  # SQLite: the low bit of the magic says the checksums are big-endian
    total = _checksum(head[:24], 0, 0, order)
    if total != (c0, c1):
        return size, False
    frame, offset, good = 24 + page, 32, 32
    while offset + frame <= size:
        data = os.pread(fd, frame, offset)
        if len(data) < frame:
            break
        pgno, commit, s1, s2, f0, f1 = struct.unpack(">6I", data[:24])
        if pgno == 0 or (s1, s2) != (salt1, salt2):  # the frame checksum does not cover the salts
            break
        total = _checksum(data[24:], *_checksum(data[:8], *total, order), order)
        if total != (f0, f1):
            break
        offset += frame
        if commit:
            good = offset
    if older_frames_read and _older_log(fd, good, size, frame, seq, salt1, salt2):
        return 0, good > 32
    return size - good, good > 32


def _older_log(fd: int, start: int, size: int, frame: int, seq: int, salt1: int, salt2: int) -> bool:
    """True if every frame from `start` to the end (the last one may be cut) has the salts of an older log (N1)."""
    for offset in range(start, size, frame):
        head = os.pread(fd, 16, offset)
        if len(head) < 16:
            return False
        s1, s2 = struct.unpack(">2I", head[8:16])
        if s2 == salt2 or not 1 <= (salt1 - s1) % 2**32 <= seq:
            return False
    return True
