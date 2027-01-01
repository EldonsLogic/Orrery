"""Budget hold releases on disk (PLT-011 part 7, Q-1044 A): a release the budget database did not confirm is written to
a local folder before the gateway relies on it, and taken up again when a gateway process starts and by its sweeps.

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
answers the repeat with its first result, by the operation id). A write that failed or found the line full, and a
removal that failed or found the line full, are owed and queued again by `retry` (the store's sweep); a removal asked
for beats a write of the same release, so a release the database confirmed never gets its file back. Removals the disk
refused are said in one error line per sweep (`retry`) and at `close`.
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
RECORD_MAX_BYTES = 4096  # read at most this much (plus one byte) of a record: a record is far smaller
ID_MAX_BYTES = 200
_OWNER = re.compile(r"[0-9a-f]{16}")
_OP = re.compile(r"op_[A-Za-z0-9_-]{1,64}")
_BATCH = 64  # owners locked at once by a take-up, so many owners never exhaust the file descriptors
_BAD_READS = 1000  # records per take-up not taken up (set aside, left, gone); the rest waits for a later take-up
_LEFT_FOR_GOOD = ("region", "environment", "version")  # for another store: such an owner is looked at once per process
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
        # Owed to the disk, by op id: a write that failed or found the line full, or a removal that did (what, item).
        self._owed: dict[str, tuple[str, object]] = {}
        self._removing: set[str] = set()  # op ids whose removal was asked for and not yet done: their write is not owed
        self._done_owners: set[str] = set()  # gone owners whose files are only for another store: not looked at again
        # (line, owner) already said by a take-up: each owner is named once per process in each of its lines
        # ("look", "left", "room"); an owner named in any of them is looked at after those never named.
        self._said: set[tuple[str, str]] = set()
        self._named: set[str] = set()
        self._failing = False  # a take-up that could not finish is said once until one finishes again
        self._refused: list[str] = []  # removals the disk refused since the last line: count, first 20 op ids, error
        self._refused_count = 0
        self._refused_error = ""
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
        with self._lock:
            try:
                self._queue.put_nowait(("write", release, ticket))
            except queue.Full:  # owed: the next `retry` queues it again
                self._owed[release.op_id] = ("write", release)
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

    def on_disk_count(self) -> int:
        with self._lock:
            return len(self._paths)

    def retry(self, limit: int) -> int:
        """Queues again at most `limit` owed writes and removals, oldest first; never blocks. Returns how many."""
        if self._closed or os.getpid() != self._pid:
            return 0
        self._say_refused()
        done = 0
        with self._lock:  # under the lock, so a removal asked for meanwhile is queued after this write
            for op_id, (what, item) in list(self._owed.items())[:limit]:
                try:
                    self._queue.put_nowait((what, item, Ticket() if what == "write" else None))
                except queue.Full:
                    break
                del self._owed[op_id]
                done += 1
        return done

    def _say_refused(self) -> None:
        with self._lock:
            ops, count, why = self._refused, self._refused_count, self._refused_error
            self._refused, self._refused_count, self._refused_error = [], 0, ""
        if count:
            _log.error("budget release journal could not remove files, still on disk: count=%d "
                       "error=%s ops=%s", count, why, ",".join(ops))

    def _later(self, what: str, op_id: str) -> None:
        if self._closed or os.getpid() != self._pid:
            return
        with self._lock:
            self._owed.pop(op_id, None)  # a removal beats a write of the same release
            self._removing.add(op_id)
            try:
                self._queue.put_nowait((what, op_id, None))
                full = False
            except queue.Full:  # its file stays for now: owed, queued again by the next `retry`
                self._owed[op_id] = (what, op_id)
                full = True
        if full:
            _log.warning("budget release journal queue full, its removal waits for the next sweep: op=%s", op_id)

    def _run(self) -> None:
        while True:
            what, item, ticket = self._queue.get()
            if what == "stop":
                return
            try:
                if what == "write":
                    reason = self._write(item)
                    if reason:
                        with self._lock:  # owed, unless its removal was asked for meanwhile
                            if item.op_id not in self._removing:
                                self._owed[item.op_id] = ("write", item)
                    ticket._end(reason)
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
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            fd = os.open(path, flags, 0o600)
        except FileExistsError:  # our own name: what a failed write of it left (a release is written once)
            try:
                os.unlink(path)
                fd = os.open(path, flags, 0o600)
            except OSError as exc:
                return errno.errorcode.get(exc.errno, "OSError")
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
            path = self._paths.get(op_id)
            self._owed.pop(op_id, None)
            self._removing.discard(op_id)
        if path is None:
            return
        self._step("remove.before")
        try:
            if aside:
                with _quiet_gone():
                    os.rename(path, path + ASIDE_SUFFIX)
                self._sync_folder()
                _log.error("budget hold release refused by the store, its file set aside: op=%s", op_id)
            else:
                with _quiet_gone():
                    os.unlink(path)
        except OSError as exc:  # still on disk: owed, done by a later `retry`, said in one line per sweep
            with self._lock:
                self._owed[op_id] = ("aside" if aside else "forget", op_id)
                self._removing.add(op_id)
                self._refused_count += 1
                if len(self._refused) < 20:
                    self._refused.append(op_id)
                self._refused_error = self._refused_error or errno.errorcode.get(exc.errno, "OSError")
            return
        with self._lock:
            self._paths.pop(op_id, None)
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
        """Takes up the releases of every owner whose lock is free (its process is gone, killed or closed), at most
        `room` of them; called at start and by every sweep. What is taken stays on disk under the owner's lock, which
        this process then holds until each is confirmed; what did not fit is taken by a later call, in parts. A file
        torn, changed, renamed or not plainly ours is renamed aside; one of another region, environment or version,
        under a key that does not load, or that cannot be read now is left in place. An owner whose files are all for
        another store is looked at once per process, and each owner is named once per process in each error line.
        Bounded per call: one listing of the folder and one more per group of `_BATCH` owners looked at with a free
        lock, a lock try per owner not held or done, the records it takes (at most `room`) and at most `_BAD_READS`
        others. Never holds the journal's lock while it reads the disk or loads a key. Raises OSError only when the
        first listing fails; any later error ends the call with what it registered, said once until a call finishes."""
        if room <= 0 or self._closed or os.getpid() != self._pid:
            return []
        with self._lock:
            held = set(self._taken)
        names = {m.group(1) for m in map(_NAME.fullmatch, os.listdir(self.directory)) if m}
        owners = sorted(names - {self.owner} - held - self._done_owners, key=lambda o: (o in self._named, o))
        taken: list[DiskRelease] = []
        # Per owner: records left in place by why, and records left on disk for want of room.
        notes = {"aside": [], "left": {}, "room": {}, "bad": 0, "keys": set()}
        try:
            for i in range(0, len(owners), _BATCH):
                if len(taken) >= room or notes["bad"] >= _BAD_READS:
                    break
                self._take_batch(owners[i:i + _BATCH], room, taken, notes)
        except Exception as exc:  # what was registered is returned all the same
            if not self._failing:
                _log.error("budget release journal could not finish a take-up: error=%s",
                           errno.errorcode.get(getattr(exc, "errno", None) or 0, type(exc).__name__))
            self._failing = True
        else:
            self._failing = False
        if notes["aside"]:
            try:
                self._sync_folder()
            except Exception:  # a rename lost in a crash is set aside again by a later take-up
                pass
            _log.error("budget release journal set records aside, never taken up: count=%d files=%s",
                       len(notes["aside"]), ",".join(notes["aside"][:20]))
        for owner, counts in sorted(notes["left"].items()):  # with its own counts
            if counts and self._say_once("left", owner):
                _log.error("budget release journal left records in place, not taken up: %s owner=%s",
                           " ".join(f"{k}={v}" for k, v in sorted(counts.items())), owner)
        for owner, count in sorted(notes["room"].items()):
            if self._say_once("room", owner):
                _log.error("budget release journal left releases on disk for a later take-up, more than this "
                           "process keeps: count=%d owner=%s", count, owner)
        if taken:
            _log.warning("budget release journal took up releases: count=%d", len(taken))
        return taken

    def _say_once(self, line: str, owner: str) -> bool:
        if (line, owner) in self._said:
            return False
        self._said.add((line, owner))
        self._named.add(owner)
        return True

    def _take_batch(self, owners: list[str], room: int, taken: list[DiskRelease], notes: dict) -> None:
        locks: dict[str, int] = {}
        try:
            for owner in owners:
                try:
                    fd = self._take_lock(owner, create=True)
                except OSError as exc:  # looked at again by the next take-up, named once per process
                    if self._say_once("look", owner):
                        _log.error("budget release journal could not look at an owner: owner=%s error=%s", owner,
                                   errno.errorcode.get(exc.errno))
                    continue
                if fd is not None:  # None: its process still runs (or another process takes it up now)
                    locks[owner] = fd
            if not locks:
                return
            self._step("take.locked")
            files: dict[str, list[tuple[str, str]]] = {}
            for name in sorted(os.listdir(self.directory)):  # listed only once the locks are held
                m = _NAME.fullmatch(name)
                if m and m.group(1) in locks and name.endswith(RECORD_SUFFIX):
                    files.setdefault(m.group(1), []).append((name, m.group(2)))
            for owner in list(locks):
                self._take_owner(owner, locks, files.get(owner, []), room, taken, notes)
            self._step("take.read")
        finally:
            for fd in locks.values():  # every lock not registered goes
                os.close(fd)

    def _take_owner(self, owner: str, locks: dict[str, int], names: list[tuple[str, str]], room: int,
                    taken: list[DiskRelease], notes: dict) -> None:
        found: list[tuple[DiskRelease, str]] = []
        for_good = later = full = 0  # left for another store; left, or not read, for a later take-up; for room
        left = notes["left"].setdefault(owner, {})
        for name, op_id in names:
            if len(taken) + len(found) >= room or notes["bad"] >= _BAD_READS:
                later += 1
                full += len(taken) + len(found) >= room
                continue
            path = os.path.join(self.directory, name)
            release, why = self._read(path, owner, op_id, notes["keys"])
            if release is not None:
                found.append((release, path))
                continue
            notes["bad"] += 1
            if why == "gone":
                continue
            if why in _LEFT_FOR_GOOD or why in ("key", "unreadable"):
                for_good += why in _LEFT_FOR_GOOD
                later += why not in _LEFT_FOR_GOOD
                left[why] = left.get(why, 0) + 1
                continue
            try:
                os.rename(path, path + ASIDE_SUFFIX)
                notes["aside"].append(f"{name}:{why}")
            except OSError:  # still there under its name: never taken up by this call, said, kept
                later += 1
                left["aside_failed"] = left.get("aside_failed", 0) + 1
        if full:
            notes["room"][owner] = full
        with self._lock:
            if self._closed:  # close() has let go of the locks it knew: this one goes too
                return
            mine = [(r, p) for r, p in found if r.op_id not in self._paths]
            for r, p in mine:
                self._paths[r.op_id] = p
            if mine:
                self._taken[owner] = (locks.pop(owner), {r.op_id for r, _ in mine}, bool(for_good or later))
        taken.extend(r for r, _ in mine)
        if not mine and not (for_good or later):  # nothing of that owner is left to keep its lock for
            with _quiet():
                os.unlink(self._lock_path(owner))
        if not mine and not later and for_good:
            self._done_owners.add(owner)

    def _read(self, path: str, owner: str, op_id: str, bad_keys: set) -> tuple[DiskRelease | None, str]:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError as exc:  # a link is not ours; gone is gone; any other error is a failing look: left for later
            if exc.errno == errno.ENOENT:
                return None, "gone"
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
        if len(parts) != 3 or parts[2] != b"":
            return None, "torn"
        try:
            body = parse_body(parts[0])
        except Exception:  # a body that cannot be parsed, for any reason, is torn
            body = None
        if body is None:
            return None, "torn"
        if body.get("v") != VERSION:
            return None, "version"
        if body.get("region") != self.region:
            return None, "region"
        if body.get("env") != self.environment:
            return None, "environment"
        key_id = body.get("key_id")
        if not key_id_ok(key_id) or key_id in bad_keys:
            return None, "key"
        if not (key_id == self._key_id or self._ring.loads(key_id)):  # a key that fails is tried once per take-up
            bad_keys.add(key_id)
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
        are taken up by the next sweep of a process still running with this folder, or the next start. True if the
        writer finished."""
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
        self._say_refused()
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


class _quiet_gone(_quiet):
    def __exit__(self, kind, exc, tb) -> bool:
        return kind is not None and issubclass(kind, FileNotFoundError)
