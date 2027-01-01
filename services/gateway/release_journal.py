"""Budget hold releases on disk (PLT-011 part 7, Q-1044 A): a release the budget database did not confirm is written to
a local folder before the gateway relies on it, and taken up again when a gateway process starts.

One small file per release, in the folder rules of the audit spool (ADR-0069, `spool/README.md`): an existing folder
owned by the gateway's user with no rights for group or others (never created here: it may be an unmounted mount
point), files created owner-only and exclusively, each file and then the folder synced. Each process owns the files
whose name carries its owner id, under an advisory lock file it holds for its life. Keys, the MAC and the canonical
body are the audit spool's (`spool/crypto.py`: `KeyRing`, `lp`, `canonical_body`, `parse_body`), under a tag of our own;
the folder is expected on the same encrypted in-country volume, and nothing here encrypts.

A record holds the format version, region, environment, owner, operation id, tenant id, hold id, the gateway's time of
the release (epoch milliseconds) and the key id, under an HMAC-SHA256: ids and a time only, never a prompt, a reply, an
amount or customer text. A record leaves the disk only after the database confirmed it (`forget`), or is renamed aside
when the database refused it for its content (`set_aside`).

Writes and removals go through one writer thread in order, so a removal never overtakes its write. A caller waits for
its write at most `wait_s`; removals are never waited for (a file left behind is taken up again and the database
answers the repeat with its first result, by the operation id).
"""
from __future__ import annotations

import errno
import fcntl
import hashlib
import hmac
import logging
import os
import queue
import re
import secrets
import stat
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .spool.constants import TEST_ENVIRONMENTS
from .spool.crypto import KeyProvider, KeyRing, KeyUnavailable, canonical_body, key_id_ok, lp, parse_body
from .spool.file_guard import lock_plain, plainly_ours

_log = logging.getLogger(__name__)
VERSION = 1
MAC_TAG = "budget_release"
PREFIX = "budget-release."
LOCK_SUFFIX = ".lock"
RECORD_SUFFIX = ".rel"
ASIDE_SUFFIX = ".aside"
RECORD_MAX_BYTES = 4096
ID_MAX_BYTES = 200
_OWNER = re.compile(r"[0-9a-f]{16}")
_OP = re.compile(r"op_[A-Za-z0-9_-]{1,64}")
_NAME = re.compile(r"budget-release\.([0-9a-f]{16})(?:\.(op_[A-Za-z0-9_-]{1,64})\.rel|\.lock)")


class ReleaseJournalRefused(RuntimeError):
    """The journal is configured but cannot work (folder, key or settings): the store does not start."""


@dataclass(frozen=True)
class DiskRelease:
    op_id: str
    tenant_id: str
    hold_id: str
    released_at_ms: int  # the gateway's clock when the release was asked for (Q-1042 B needs it)


class Ticket:
    """One write: `wait` answers True once the file and the folder are synced, False if it failed or took too long."""

    def __init__(self) -> None:
        self._done = threading.Event()
        self.reason = "timeout"

    def _end(self, reason: str | None) -> None:
        self.reason = reason or ""
        self._done.set()

    def wait(self, timeout_s: float) -> bool:
        return self._done.wait(timeout_s) and not self.reason


class ReleaseJournal:
    def __init__(self, directory: str | os.PathLike[str], *, region: str, keys: KeyProvider,
                 environment: str = "production", wait_s: float = 0.5, queue_max: int = 1024,
                 test_hook: Callable[[str], None] | None = None) -> None:
        if test_hook is not None and environment not in TEST_ENVIRONMENTS:
            raise ReleaseJournalRefused("test hooks are refused outside dev and test")
        for name, text in (("region", region), ("environment", environment)):
            if not isinstance(text, str) or not text or len(text.encode("utf-8", "replace")) > ID_MAX_BYTES:
                raise ReleaseJournalRefused(f"{name} must be a short non-empty string")
        if not 0 < wait_s <= 5 or not 0 < queue_max <= 100_000:
            raise ReleaseJournalRefused("wait_s must be in (0, 5] and queue_max in (0, 100000]")
        self.directory, self.region, self.environment = os.fspath(directory), region, environment
        self.wait_s, self._hook = wait_s, test_hook
        try:
            found = os.lstat(self.directory)
        except OSError as exc:
            why = errno.errorcode.get(exc.errno)
            raise ReleaseJournalRefused(f"the release folder cannot be seen: {why}") from None
        if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.geteuid() or found.st_mode & 0o077:
            raise ReleaseJournalRefused("the release folder must be a folder owned by this user, no group or other "
                                        "rights, not a link")
        self._ring = KeyRing(keys)
        try:  # loaded once, before anything is written: a secret store that is out later never stops a write
            self._key_id = self._ring.current_key_id()
            self._k_mac = self._ring.derived(self._key_id)[1]
        except KeyUnavailable:
            raise ReleaseJournalRefused("the current key does not load") from None
        self._lock = threading.Lock()
        self._paths: dict[str, str] = {}  # op id -> its file, once synced (own or taken up)
        # Owner taken up -> (its lock fd, its op ids still on disk, whether files of it were left in place).
        self._taken: dict[str, tuple[int, set[str], bool]] = {}
        self._queue: queue.Queue = queue.Queue(queue_max)
        self._pid = os.getpid()
        self._closed = False
        self._lock_fd = None
        for _ in range(5):  # another start may take a new lock file between its create and its lock: a fresh id
            self.owner = secrets.token_hex(8)
            try:
                self._lock_fd = self._take_lock(self.owner, create=True)
            except OSError as exc:
                raise ReleaseJournalRefused(f"own lock file: {errno.errorcode.get(exc.errno)}") from None
            if self._lock_fd is not None:
                break
        if self._lock_fd is None:
            raise ReleaseJournalRefused("own lock file is taken")
        self._thread = threading.Thread(target=self._run, name="budget-release-journal", daemon=True)
        self._thread.start()

    # ---------------------------------------------------------------- writes, in one thread, in order
    def submit(self, release: DiskRelease) -> Ticket | None:
        """Queues the write of one release; None when it cannot be queued (closed, forked, full, or an id that no
        file name can carry). Never blocks."""
        if (self._closed or os.getpid() != self._pid or not _OP.fullmatch(release.op_id)
                or not _short(release.tenant_id) or not _short(release.hold_id)):
            return None
        ticket = Ticket()
        try:
            self._queue.put_nowait(("write", release, ticket))
        except queue.Full:
            return None
        return ticket

    def forget(self, op_id: str) -> None:
        """The database confirmed it (written down, or ended): its file goes. Never blocks."""
        self._later("forget", op_id)

    def set_aside(self, op_id: str) -> None:
        """The database refused it for its content: its file is renamed aside for a person, never taken up again."""
        self._later("aside", op_id)

    def on_disk(self, op_id: str) -> bool:
        with self._lock:
            return op_id in self._paths

    def _later(self, what: str, op_id: str) -> None:
        if self._closed or os.getpid() != self._pid:
            return
        try:
            self._queue.put_nowait((what, op_id, None))
        except queue.Full:  # its file stays: the next start takes it up and the database answers the repeat
            _log.warning("budget release journal queue full, file left for the next start: op=%s", op_id)

    def _run(self) -> None:
        while True:
            what, item, ticket = self._queue.get()
            if what == "stop":
                return
            try:
                if what == "write":
                    ticket._end(self._write(item))
                else:
                    self._remove(item, aside=what == "aside")
            except Exception as exc:  # the thread never ends on one failure
                if ticket is not None:
                    ticket._end(type(exc).__name__)
                else:
                    _log.error("budget release journal could not remove a file: op=%s error=%s", item,
                               type(exc).__name__)

    def _write(self, r: DiskRelease) -> str | None:
        body = canonical_body({"v": VERSION, "region": self.region, "env": self.environment, "owner": self.owner,
                               "op": r.op_id, "tenant": r.tenant_id, "hold": r.hold_id, "at_ms": r.released_at_ms,
                               "key_id": self._key_id})
        data = body + b"\n" + _mac(self._k_mac, body).hex().encode() + b"\n"
        path = os.path.join(self.directory, f"{PREFIX}{self.owner}.{r.op_id}{RECORD_SUFFIX}")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except OSError as exc:
            return errno.errorcode.get(exc.errno, "OSError")
        try:
            self._step("write.created")
            if os.write(fd, data) != len(data):
                raise OSError(errno.EIO, "short write")
            self._step("write.written")
            os.fsync(fd)
            self._step("write.synced")
            self._sync_folder()
            self._step("write.folder_synced")
        except OSError as exc:
            os.close(fd)
            with _quiet():
                os.unlink(path)  # a file that may not be whole is never left as if it were
            return errno.errorcode.get(exc.errno, "OSError")
        os.close(fd)
        with self._lock:
            self._paths[r.op_id] = path
        return None

    def _remove(self, op_id: str, *, aside: bool) -> None:
        with self._lock:
            path = self._paths.pop(op_id, None)
        if path is None:
            return
        self._step("remove.before")
        if aside:
            os.rename(path, path + ASIDE_SUFFIX)
            self._sync_folder()
            _log.error("budget hold release refused by the store, its file set aside: op=%s", op_id)
        else:
            os.unlink(path)
        owner = _NAME.fullmatch(os.path.basename(path)).group(1)
        with self._lock:
            entry = self._taken.get(owner)
            if entry is not None:
                entry[1].discard(op_id)
                done = not entry[1]
                if done:
                    del self._taken[owner]
        if entry is not None and done:  # every file it took of that owner is gone: its lock is let go, and goes too
            if not entry[2]:  # unless files left in place still need it
                with _quiet():
                    os.unlink(self._lock_path(owner))
            os.close(entry[0])

    # ---------------------------------------------------------------- start
    def take_up(self, room: int) -> list[DiskRelease]:
        """Takes up the releases of every owner whose lock is free (its process is gone), at most `room` of them: an
        owner is taken whole or not at all. Its files stay where they are, under its lock, which this process then
        holds until each is confirmed. A file torn, changed, renamed or not plainly ours is renamed aside; one of
        another region, environment or version, or under a key that does not load, is left in place. One alarm each."""
        owners: set[str] = set()
        for name in os.listdir(self.directory):
            m = _NAME.fullmatch(name)
            if m and m.group(1) != self.owner:
                owners.add(m.group(1))
        taken: list[DiskRelease] = []
        aside: list[str] = []
        left: dict[str, int] = {}
        skipped = 0
        for owner in sorted(owners):
            try:
                fd = self._take_lock(owner, create=True)
            except OSError as exc:
                _log.error("budget release journal could not look at an owner: owner=%s error=%s", owner,
                           errno.errorcode.get(exc.errno))
                continue
            if fd is None:  # its process still runs (or another process takes it up now)
                continue
            self._step("take.locked")
            found: list[tuple[DiskRelease, str]] = []
            owner_left = 0
            for name in sorted(os.listdir(self.directory)):  # listed only once the lock is held
                m = _NAME.fullmatch(name)
                if not m or m.group(1) != owner or not name.endswith(RECORD_SUFFIX):
                    continue
                path = os.path.join(self.directory, name)
                release, why = self._read(path, owner, m.group(2))
                if release is not None:
                    found.append((release, path))
                elif why in ("region", "environment", "version", "key", "unreadable"):
                    left[why] = left.get(why, 0) + 1
                    owner_left += 1
                else:
                    try:
                        os.rename(path, path + ASIDE_SUFFIX)
                        aside.append(f"{name}:{why}")
                    except OSError:  # still there under its name: never taken up by this start, said, kept
                        left["aside_failed"] = left.get("aside_failed", 0) + 1
                        owner_left += 1
            self._step("take.read")
            mine = [(r, p) for r, p in found if r.op_id not in self._paths]
            if len(taken) + len(mine) > room:
                skipped += len(mine)
                os.close(fd)
                continue
            with self._lock:
                for r, p in mine:
                    self._paths[r.op_id] = p
                if mine:
                    self._taken[owner] = (fd, {r.op_id for r, _ in mine}, bool(owner_left))
            taken.extend(r for r, _ in mine)
            if not mine:
                if not owner_left:  # nothing of that owner is left to keep its lock for
                    with _quiet():
                        os.unlink(self._lock_path(owner))
                os.close(fd)
        if aside:
            self._sync_folder()
            _log.error("budget release journal set records aside at start, never taken up: count=%d files=%s",
                       len(aside), ",".join(aside[:20]))
        if left:
            _log.error("budget release journal left records in place at start, not taken up: %s",
                       " ".join(f"{k}={v}" for k, v in sorted(left.items())))
        if skipped:
            _log.error("budget release journal left releases on disk, more than this process keeps: count=%d",
                       skipped)
        if taken:
            _log.warning("budget release journal took up releases at start: count=%d", len(taken))
        return taken

    def _read(self, path: str, owner: str, op_id: str) -> tuple[DiskRelease | None, str]:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError as exc:  # a link is not ours; any other error is a failing look: left for a later start
            return None, "not_ours" if exc.errno == errno.ELOOP else "unreadable"
        try:
            if not plainly_ours(os.fstat(fd)):
                return None, "not_ours"
            data = os.read(fd, RECORD_MAX_BYTES + 1)
        except OSError:
            return None, "unreadable"
        finally:
            os.close(fd)
        parts = data.split(b"\n")
        if len(data) > RECORD_MAX_BYTES or len(parts) != 3 or parts[2] != b"":
            return None, "torn"
        body = parse_body(parts[0])
        if body is None:
            return None, "torn"
        if body.get("v") != VERSION:
            return None, "version"
        if body.get("region") != self.region:
            return None, "region"
        if body.get("env") != self.environment:
            return None, "environment"
        key_id = body.get("key_id")
        if not key_id_ok(key_id) or not (key_id == self._key_id or self._ring.loads(key_id)):
            return None, "key"
        k_mac = self._k_mac if key_id == self._key_id else self._ring.derived(key_id)[1]
        if not hmac.compare_digest(_mac(k_mac, parts[0]).hex().encode(), parts[1]):
            return None, "mac"
        if (set(body) != {"v", "region", "env", "owner", "op", "tenant", "hold", "at_ms", "key_id"}
                or body["owner"] != owner or body["op"] != op_id or not _short(body["tenant"])
                or not _short(body["hold"]) or type(body["at_ms"]) is not int or body["at_ms"] < 0):
            return None, "changed"
        return DiskRelease(op_id, body["tenant"], body["hold"], body["at_ms"]), ""

    # ---------------------------------------------------------------- files and the end
    def _lock_path(self, owner: str) -> str:
        return os.path.join(self.directory, f"{PREFIX}{owner}{LOCK_SUFFIX}")

    def _take_lock(self, owner: str, *, create: bool) -> int | None:
        """The owner's lock, or None if another holds it. Raises OSError for a failing look."""
        path = self._lock_path(owner)
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | (os.O_CREAT if create else 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return None
        except OSError:
            os.close(fd)
            raise
        mine = os.fstat(fd)
        try:
            now = os.lstat(path)
        except OSError:
            now = None
        if now is None or (now.st_dev, now.st_ino) != (mine.st_dev, mine.st_ino):  # unlinked or swapped since it
            os.close(fd)  # was opened: another start took that owner up meanwhile
            return None
        if not lock_plain(path) or not plainly_ours(mine):  # not a lock the journal made: never trusted, said
            os.close(fd)
            raise OSError(errno.EPERM, "not a plain lock file")
        return fd

    def _sync_folder(self) -> None:
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _step(self, name: str) -> None:
        if self._hook is not None:
            self._hook(name)

    def close(self, timeout_s: float = 2.0) -> bool:
        """Lets the writer finish what is queued (at most `timeout_s`), then lets go of every lock: files still on disk
        are taken up by the next process that starts with this folder. True if the writer finished."""
        if self._closed or os.getpid() != self._pid:
            return False
        self._closed = True
        end = time.monotonic() + timeout_s
        while True:
            try:
                self._queue.put(("stop", None, None), timeout=max(0.01, end - time.monotonic()))
                break
            except queue.Full:
                if time.monotonic() >= end:
                    break
        self._thread.join(max(0.0, end - time.monotonic()))
        finished = not self._thread.is_alive()
        if not finished:  # a write may still be under way: every lock is kept until this process ends, so no other
            _log.error("budget release journal writer did not finish at close, its locks kept: owner=%s", self.owner)
            return False  # start takes up a file that is not whole yet
        with self._lock:
            taken, self._taken = list(self._taken.values()), {}
            own_left = any(os.path.basename(p).startswith(f"{PREFIX}{self.owner}.") for p in self._paths.values())
        for fd, _, _ in taken:
            os.close(fd)
        if not own_left:
            with _quiet():
                os.unlink(self._lock_path(self.owner))
        os.close(self._lock_fd)
        return finished


def _mac(k_mac: bytes, body: bytes) -> bytes:
    return hmac.new(k_mac, lp(MAC_TAG) + lp(body), hashlib.sha256).digest()


def _short(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value.encode("utf-8", "replace")) <= ID_MAX_BYTES \
        and value.isprintable()


class _quiet:
    def __enter__(self) -> None:
        return None

    def __exit__(self, kind, exc, tb) -> bool:
        return kind is not None and issubclass(kind, OSError)
