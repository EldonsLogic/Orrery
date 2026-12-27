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
"""
from __future__ import annotations

import os
import stat
import struct
import urllib.parse

from .errors import MainFileUnseen

SIDES = ("-wal", "-shm", "-journal")
WAL_WALK_MAX_BYTES = 64 * 1024 * 1024  # `journal_size_limit`; a larger `-wal` is not walked: its tail is unknown
_WAL_MAGIC = (0x377F0682, 0x377F0683)
_WAL_VERSION = 3007000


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


def ro_uri(path: str) -> str:
    return "file:" + urllib.parse.quote(path) + "?mode=ro"


def _checksum(data: bytes, s0: int, s1: int, order: str) -> tuple[int, int]:
    for x0, x1 in struct.iter_unpack(order + "II", data):
        s0 = (s0 + x0 + s1) & 0xFFFFFFFF
        s1 = (s1 + x1 + s0) & 0xFFFFFFFF
    return s0, s1


def wal_walk(fd: int) -> tuple[int | None, bool]:
    """Bytes of the `-wal` at `fd` after the last commit SQLite can read (all of them if its header does not hold), and
    whether any commit was read; None bytes if it is over `WAL_WALK_MAX_BYTES` and was not walked (nothing known). An
    `OSError` is a failing look for the caller."""
    size = os.fstat(fd).st_size
    if size == 0:
        return 0, False
    if size > WAL_WALK_MAX_BYTES:
        return None, False
    head = os.pread(fd, 32, 0)
    if len(head) < 32:
        return size, False
    magic, version, page, _, salt1, salt2, c0, c1 = struct.unpack(">8I", head)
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
    return size - good, good > 32
