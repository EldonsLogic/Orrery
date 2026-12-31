"""PLT-028 slices 2b-3 to 2b-6b: `writes_ready`, the write-through stops of 4.8 and the marker files of section 1
(gateway-audit-spool.md 2.3, sections 1, 4.4 step 2, 4.8 and 6.5).

Recovery step 5 sets `store_mismatch` (`store.py`), and step 7 sets and ends `intents_missing` (`reconcile.py`). Not
built: PLT-032, which also sets `store_mismatch`.
"""
from __future__ import annotations

import json
import os
import time

from . import rows
from .constants import (
    CORRUPT_MARKER_SUFFIX, FAILED_MARKER_SUFFIX, FAIL_REASON_MAX_BYTES, FILE_AT_PATH_REASONS, LOCK_SUFFIX,
    MAIN_FILE_REPLACED, MALFORMED_PLACEHOLDER, MARKER_RETRY_SECONDS, OWNER_DIFFERS, STATE_CORRUPT, STATE_FENCED,
    STATE_KEY_MISSING, STATE_SERVING, STOP_MARKER_INFIX, STOP_REASONS,
)
from .errors import MainFileUnseen, SpoolNotServing, error_name

_monotonic = time.monotonic


class WriteStops:
    """Mixed into `SpoolFile`."""

    @property
    def ready(self) -> bool:
        """False: a local-volume failure, or a marker that could not be written (6.5, N8). In the `tenant` file it
        means the instance refuses everything. A missing key does not clear it: that stops write-through only, and
        sign-in, reads and ordinary records are served and counted (4.4 step 4, 4.8, A3). Also false while the last
        look at the path could not `stat` it, so that every write is refused (Eldon's D14 on #934)."""
        return self.state in (STATE_SERVING, STATE_KEY_MISSING) and not self._ledger.unwritten_markers \
            and not self._main_file_unseen

    @property
    def writes_ready(self) -> bool:
        """4.8: cleared while any reason holds, `key_missing` included. Per file: the wiring must ask both files."""
        return self.ready and self.state == STATE_SERVING and not self._ledger.stop_reasons

    def stop_reasons(self) -> tuple[str, ...]:
        """6.6: the 4.8 reasons that hold now."""
        with self._ledger.mutex:
            missing = {"key_missing"} if self.state == STATE_KEY_MISSING else set()
            return tuple(sorted(self._ledger.stop_reasons | missing))

    def stop_write_through(self, reason: str) -> None:
        """6.5: W, T and new reads are refused from here on, also after a restart: the marker is durable before this
        returns. If it cannot be written the file is not ready, and the flusher thread retries every 5 s.

        The own-file rule of `fail_closed`: raises, with no marker, if the file is not this writer's: closed, fenced,
        or `corrupt` only because it names another instance or stream (which also pages), because the marker would
        stop that file's owner. A file of this writer's that has already stopped gets the marker too."""
        if reason not in STOP_REASONS:
            raise ValueError(f"{reason!r} is not a reason with a marker")
        with self._writer_lock:
            if self._lock_fd is None or self.state == STATE_FENCED:
                raise SpoolNotServing(f"{self.stream} spool is {self.state}")
            of_another = self.state == STATE_CORRUPT and self.reason == OWNER_DIFFERS
            if not of_another:
                self._hold_stop(reason)
        if of_another:
            self._page("stop_write_through_refused", f"{self.stream}: {reason}: the file is another writer's")
            raise SpoolNotServing(f"{self.stream}: the file is another writer's, so it gets no marker")
        self._page("write_through_stopped", f"{self.stream}: {reason}")

    def fail_closed(self, reason: str) -> None:
        """6.5, for PLT-032: the file takes nothing more, also after a restart: the `.failed` marker is durable before
        this returns. If it cannot be written the file is not ready, and the flusher thread retries every 5 s. The call
        is never refused for its reason: one that is not text, or too long, is replaced.

        A file that has already stopped keeps its state, pages, and gets its marker in the same way. A corrupt file gets
        `.corrupt` and never `.failed`: it stays corrupt at the next start (7.3), and the exit of 7.4, which destroys a
        file, is not for it.

        Raises if the file is not this writer's: closed, fenced, or `corrupt` only because it names another instance or
        stream, which also pages. A marker would stop its owner for good; each start here refuses it again without one.
        """
        if not reason or not rows.string_within(reason, FAIL_REASON_MAX_BYTES):
            reason = MALFORMED_PLACEHOLDER
        with self._writer_lock:
            if self._lock_fd is None or self.state == STATE_FENCED:
                raise SpoolNotServing(f"{self.stream} spool is {self.state}")
            if self.state in (STATE_SERVING, STATE_KEY_MISSING):
                self._fail_closed(reason)
                return
            state, of_another = self.state, self.state == STATE_CORRUPT and self.reason == OWNER_DIFFERS
            if not of_another:
                self._write_marker(CORRUPT_MARKER_SUFFIX if state == STATE_CORRUPT else FAILED_MARKER_SUFFIX, reason)
        self._page("fail_closed_after_stop", f"{self.stream}: {state}: {reason}")
        if of_another:
            raise SpoolNotServing(f"{self.stream}: the file is another writer's, so it gets no marker")

    def _hold_stop(self, reason: str) -> None:
        """With the writer lock held. The caller pages."""
        with self._ledger.mutex:
            self._ledger.stop_reasons.add(reason)
        self._undeleted_stops.discard(reason)  # or the retry would delete the marker written now
        self._write_marker(STOP_MARKER_INFIX + reason, reason)

    def _release_stop(self, reason: str) -> tuple[str, str] | None:
        """4.8, the exit at step 7, with the writer lock held: delete the marker, fsync the directory, then end the
        reason. On an error the reason holds, so `writes_ready` stays cleared; it pages once and is retried (N8).
        Returns the page, if any: the caller sends it without the lock, so that a slow pager holds up no write."""
        suffix = STOP_MARKER_INFIX + reason
        with self._ledger.mutex:  # a marker still to be written is not wanted any more
            self._ledger.unwritten_markers.pop(suffix, None)
        self._call_hook(f"{reason}.before_delete")
        try:
            try:
                os.unlink(self.path + suffix)
            except FileNotFoundError:
                pass
            self._sync_directory()
        except OSError as exc:
            self._marker_tried_at = _monotonic()
            if reason in self._undeleted_stops:
                return None
            self._undeleted_stops.add(reason)
            return "stop_marker_undeleted", f"{self.stream}: {reason}: {error_name(exc)}"
        self._call_hook(f"{reason}.after_delete")
        self._undeleted_stops.discard(reason)
        with self._ledger.mutex:
            self._ledger.stop_reasons.discard(reason)
        return "write_through_stop_ended", f"{self.stream}: {reason}"

    def _sync_directory(self) -> None:
        fd = os.open(self.directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _read_stop_markers(self) -> None:
        """4.4 step 2: the reason of each marker holds from the start; an unknown one stops write-through too."""
        prefix = os.path.basename(self.path) + STOP_MARKER_INFIX
        try:
            names = os.listdir(self.directory)
        except OSError as exc:  # item 17 of #947: ends the start with one page and no marker, as any failing look
            raise MainFileUnseen.of("the folder", exc) from exc
        found = {name[len(prefix):] for name in names if name.startswith(prefix)}
        if found:
            with self._ledger.mutex:
                self._ledger.stop_reasons |= found  # an unknown reason stops write-through too
            unknown = len(found - set(STOP_REASONS))  # a planted name is never paged word for word (#1034 item 15)
            named = sorted(found & set(STOP_REASONS)) + ([f"{unknown} unknown"] if unknown else [])
            self._page("write_through_stopped", f"{self.stream}: marker {', '.join(named)}")

    def _write_marker(self, suffix: str, reason: str) -> None:
        """Created exclusively, file and directory fsynced, reason and time only (section 1). An OSError means it may
        not be durable: it pages once, never escapes, and the marker is retried.

        A marker for what the check of every write found at the path (`FILE_AT_PATH_REASONS`) is written only while the
        lock file at the path is the one this writer holds (round-1 review, trap (i)): with the lock file moved away
        with the database, another writer may own the file at the path now, and the marker would stop it at its next
        start. Then it is withheld, never retried, and `marker_withheld` pages once. The same holds for every marker of a
        file that has stopped for such a reason: those of `fail_closed`, `stop_write_through` and their retries (N1;
        Eldon's D19 (b) on #934), and for every `.corrupt` marker (card 6: the damage was found in the file this writer
        holds open, which may no longer be the one at the path)."""
        ledger = self._ledger
        if reason in FILE_AT_PATH_REASONS or self.reason in FILE_AT_PATH_REASONS or suffix == CORRUPT_MARKER_SUFFIX:
            try:
                ours = self._lock_file_is_ours()
            except OSError as exc:  # not to be looked at: kept as unwritten, retried, the lock looked at again then
                self._marker_unwritten(suffix, reason, exc)
                return
            if not ours:
                with ledger.mutex:
                    ledger.unwritten_markers.pop(suffix, None)
                self._page("marker_withheld", f"{self.stream}: {suffix[1:]}: {reason}: the lock file at the path is "
                                              "not the one this writer holds")
                return
        try:
            try:
                fd = os.open(self.path + suffix, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:  # its name is what counts; a retry still has to sync the directory
                pass
            else:
                try:
                    os.write(fd, json.dumps({"reason": reason, "time": self._clock()}).encode("utf-8"))
                    os.fsync(fd)
                finally:
                    os.close(fd)
            self._sync_directory()
        except OSError as exc:
            self._marker_unwritten(suffix, reason, exc)
            return
        with ledger.mutex:
            ledger.unwritten_markers.pop(suffix, None)

    def _marker_unwritten(self, suffix: str, reason: str, exc: OSError) -> None:
        ledger = self._ledger
        self._marker_tried_at = _monotonic()  # before the flusher can see the marker, or it would not wait 5 s
        with ledger.mutex:
            first = suffix not in ledger.unwritten_markers
            ledger.unwritten_markers[suffix] = reason
        if first:
            kind = "stop" if suffix.startswith(STOP_MARKER_INFIX) else suffix[1:]  # failed, corrupt
            self._page(f"{kind}_marker_unwritten", f"{reason}: {error_name(exc)}")

    def _lock_file_is_ours(self) -> bool:
        """The lock file at the path is the one `_lock_fd` holds: same device and inode, or no lock file at all (Eldon's
        D19 (a) on #934: no other writer can hold a lock file that is not there, and withholding the marker then let the
        next start serve a new, empty file). False if this writer holds no lock, or if something else is at the path, a
        symbolic link included (`lstat`); an OSError if it cannot be looked at."""
        if self._lock_fd is None:
            return False
        held = os.fstat(self._lock_fd)
        try:
            found = os.lstat(self.path + LOCK_SUFFIX)
        except FileNotFoundError:
            return True
        return (found.st_dev, found.st_ino) == (held.st_dev, held.st_ino)

    def _retriable_markers(self) -> dict[str, str]:
        """The unwritten markers still this writer's to retry and page: all, except in a `fenced` file, where only the
        `.corrupt` marker of a replaced main file is (card 2); the others there are abandoned, because the file may be
        another writer's now (6.5)."""
        with self._ledger.mutex:
            markers = dict(self._ledger.unwritten_markers)
        if self.state != STATE_FENCED:
            return markers
        return {s: r for s, r in markers.items() if (s, r) == (CORRUPT_MARKER_SUFFIX, MAIN_FILE_REPLACED)}

    def _marker_wait(self) -> float:
        """For the flusher, in a file that has stopped and while flushes fail: 5 s after the last attempt, also if that
        was made during a wait."""
        if not self._retriable_markers():
            return MARKER_RETRY_SECONDS
        return max(0.0, self._marker_tried_at + MARKER_RETRY_SECONDS - _monotonic())

    def _retry_markers(self) -> None:
        if not (self._retriable_markers() or self._undeleted_stops) \
                or _monotonic() - self._marker_tried_at < MARKER_RETRY_SECONDS:
            return
        pages = []
        with self._writer_lock:
            for suffix, reason in self._retriable_markers().items():
                self._write_marker(suffix, reason)
            if self.state == STATE_SERVING:
                pages = [self._release_stop(reason) for reason in list(self._undeleted_stops)]
        for page in filter(None, pages):
            self._page(*page)
