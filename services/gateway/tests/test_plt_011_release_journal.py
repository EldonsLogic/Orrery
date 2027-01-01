"""PLT-011 part 7 (Q-1044 A): the release journal on its own, without a database. A release is on disk and synced
before the caller hears "kept", a slow or failing disk never blocks and never loses one without a line, and a start
takes up only whole, signed records of its own region and environment from owners whose process is gone. The crash
tests kill a real child process between each two steps of a write, a take-up and a removal.
"""
from __future__ import annotations

import contextlib
import errno
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from gateway import release_journal as rj  # noqa: E402
from gateway.release_journal import DiskRelease, ReleaseJournal, ReleaseJournalRefused  # noqa: E402
from gateway.spool.crypto import KeyUnavailable  # noqa: E402

LOG = "gateway.release_journal"


class Keys:
    def __init__(self, current: str = "k1", known: tuple[str, ...] = ("k1",)) -> None:
        self.current, self.known = current, known

    def current_key_id(self) -> str:
        return self.current

    def load(self, key_id: str) -> bytes:
        if key_id not in self.known:
            raise KeyUnavailable(key_id)
        return (key_id * 32).encode()[:32]


def rel(n: int = 1, tenant: str = "t_a") -> DiskRelease:
    return DiskRelease(f"op_{n:04d}", tenant, f"hold_{n}", 1_700_000_000_000 + n)


# A child gateway process: writes releases (or takes them up, or removes one) and kills itself with SIGKILL at `step`.
CHILD = r"""
import os, signal, sys
sys.path.insert(0, sys.argv[1])
from gateway.release_journal import DiskRelease, ReleaseJournal
from gateway.tests.test_plt_011_release_journal import Keys, rel
folder, job, step = sys.argv[2], sys.argv[3], sys.argv[4]
def hook(name):
    if name == step:
        os.kill(os.getpid(), signal.SIGKILL)
j = ReleaseJournal(folder, region="r1", keys=Keys(), environment="test", test_hook=hook)
if job == "write":
    for n in (1, 2):
        assert j.submit(rel(n)).wait(5)
elif job == "take":
    j.take_up(100)
elif job == "forget":
    (r,) = j.take_up(100)
    j.forget(r.op_id)
    j.close()
print("alive", flush=True)
"""


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp()
        os.chmod(self.dir, 0o700)
        self.addCleanup(self._rm)
        self.open_journals: list[ReleaseJournal] = []

    def _rm(self) -> None:
        for j in self.open_journals:
            j.close(0.5)
        for name in os.listdir(self.dir):
            os.unlink(os.path.join(self.dir, name))
        os.rmdir(self.dir)

    def journal(self, **kw) -> ReleaseJournal:
        args = {"region": "r1", "keys": Keys(), "environment": "test", **kw}
        j = ReleaseJournal(self.dir, **args)
        self.open_journals.append(j)
        return j

    def files(self, suffix: str = rj.RECORD_SUFFIX) -> list[str]:
        return sorted(n for n in os.listdir(self.dir) if n.endswith(suffix))

    def write(self, j: ReleaseJournal, *releases: DiskRelease) -> None:
        for r in releases:
            self.assertTrue(j.submit(r).wait(5))

    def gone(self, j: ReleaseJournal) -> None:
        """Its process stops without closing (only its locks go, as the kernel does at a kill)."""
        self.open_journals.remove(j)
        j._closed = True
        j._queue.put(("stop", None, None))
        j._thread.join(5)
        for fd, _, _ in j._taken.values():
            os.close(fd)
        os.close(j._lock_fd)

    def child(self, job: str, step: str) -> int:
        proc = subprocess.run([sys.executable, "-c", CHILD, str(GATEWAY_PARENT), self.dir, job, step],
                              capture_output=True, text=True, timeout=60)
        return proc.returncode


class WriteTests(Case):
    def test_a_release_is_one_owner_only_file_with_ids_and_a_time_only(self) -> None:
        j = self.journal()
        self.write(j, rel(1))
        (name,) = self.files()
        self.assertEqual(name, f"budget-release.{j.owner}.op_0001.rel")
        path = os.path.join(self.dir, name)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        body = Path(path).read_bytes().split(b"\n")[0]
        self.assertEqual(body, b'{"at_ms":1700000000001,"env":"test","hold":"hold_1","key_id":"k1","op":"op_0001",'
                         b'"owner":"' + j.owner.encode() + b'","region":"r1","tenant":"t_a","v":1}')
        self.assertTrue(j.on_disk("op_0001"))

    def test_kept_only_once_the_file_and_then_the_folder_are_synced(self) -> None:
        j = self.journal()
        synced: list[str] = []
        real = os.fsync

        def spy(fd: int) -> None:
            real(fd)
            synced.append("folder" if os.path.isdir(f"/proc/self/fd/{fd}") else "file")
        gate = threading.Event()
        j._hook = lambda name: gate.wait(5) if name == "write.folder_synced" else None
        with mock.patch.object(rj.os, "fsync", spy):
            ticket = j.submit(rel(1))
            self.assertFalse(ticket.wait(0.2))  # not yet: the folder sync is not through
            self.assertEqual(synced, ["file", "folder"])
            gate.set()
            self.assertTrue(ticket.wait(5))

    def test_a_removal_never_overtakes_its_write_and_comes_only_after_the_confirm(self) -> None:
        j = self.journal()
        gate = threading.Event()
        j._hook = lambda name: gate.wait(5) if name == "write.written" else None
        ticket = j.submit(rel(1))
        j.forget("op_0001")  # the database confirmed it while the disk was still slow
        self.assertFalse(ticket.wait(0.1))
        gate.set()
        self.assertTrue(ticket.wait(5))
        j.close()
        self.assertEqual(self.files(), [])

    def test_a_slow_disk_is_waited_for_at_most_the_bound_and_nothing_blocks(self) -> None:
        j = self.journal(queue_max=2)
        gate = threading.Event()
        self.addCleanup(gate.set)
        j._hook = lambda name: gate.wait(10) if name == "write.written" else None
        start = time.monotonic()
        first = j.submit(rel(1))
        self.assertFalse(first.wait(0.2))
        self.assertEqual(first.reason, "timeout")
        j.submit(rel(2))
        j.submit(rel(3))
        self.assertIsNone(j.submit(rel(4)))  # the queue is full: not queued, the caller says so
        j.forget("op_0002")
        self.assertLess(time.monotonic() - start, 1.0)

    def test_a_full_or_read_only_disk_says_why_and_leaves_no_half_file(self) -> None:
        j = self.journal()
        for code in (errno.ENOSPC, errno.EROFS, errno.EIO):
            def fail(name: str, code=code) -> None:
                if name == "write.written":
                    raise OSError(code, "disk")
            j._hook = fail
            ticket = j.submit(rel(code))
            self.assertFalse(ticket.wait(5))
            self.assertEqual(ticket.reason, errno.errorcode[code])
        self.assertEqual(self.files(), [])

    def test_a_missing_folder_at_runtime_says_why(self) -> None:
        j = self.journal()
        with mock.patch.object(j, "directory", os.path.join(self.dir, "gone")):
            ticket = j.submit(rel(1))
            self.assertFalse(ticket.wait(5))
        self.assertEqual(ticket.reason, "ENOENT")

    def test_an_id_no_file_name_can_carry_is_not_queued(self) -> None:
        j = self.journal()
        for bad in (DiskRelease("op_../x", "t", "h", 1), DiskRelease("op_1", "", "h", 1),
                    DiskRelease("op_1", "t\n", "h", 1), DiskRelease("op_1", "t", "h" * 300, 1)):
            self.assertIsNone(j.submit(bad))

    def test_after_a_fork_or_a_close_nothing_is_queued(self) -> None:
        j = self.journal()
        with mock.patch.object(rj.os, "getpid", return_value=j._pid + 1):
            self.assertIsNone(j.submit(rel(1)))
        j.close()
        self.assertIsNone(j.submit(rel(2)))

    def test_a_secret_store_that_is_out_after_the_start_never_stops_a_write(self) -> None:
        keys = Keys()
        j = self.journal(keys=keys)
        keys.known, keys.current = (), "k_gone"  # the provider fails from now on
        self.write(j, rel(1))
        j.close()
        self.assertEqual(self.journal(keys=Keys()).take_up(100), [rel(1)])

    def test_a_close_whose_writer_did_not_finish_keeps_its_lock(self) -> None:
        j = self.journal()
        gate = threading.Event()
        j._hook = lambda name: gate.wait(10) if name == "write.created" else None
        j.submit(rel(1))
        with self.assertLogs(LOG, logging.ERROR) as logs:
            self.assertFalse(j.close(0.1))
        self.assertIn(f"did not finish at close, its locks kept: owner={j.owner}", logs.output[0])
        self.assertEqual(self.journal().take_up(100), [])  # not taken while the write may still run
        self.assertEqual(self.files(rj.ASIDE_SUFFIX), [])
        gate.set()
        j._thread.join(5)
        os.close(j._lock_fd)  # the process ends
        self.assertEqual(self.journal().take_up(100), [rel(1)])

    def test_a_refused_release_is_set_aside_for_a_person(self) -> None:
        j = self.journal()
        self.write(j, rel(1))
        with self.assertLogs(LOG, logging.ERROR) as logs:
            j.set_aside("op_0001")
            j.close()
        self.assertEqual(self.files(), [])
        self.assertEqual(len(self.files(rj.ASIDE_SUFFIX)), 1)
        self.assertIn("op=op_0001", logs.output[0])


class StartTests(Case):
    def test_configured_but_unusable_refuses_the_start(self) -> None:
        with self.assertRaises(ReleaseJournalRefused):
            ReleaseJournal(os.path.join(self.dir, "none"), region="r1", keys=Keys())  # never created here
        os.chmod(self.dir, 0o750)
        with self.assertRaises(ReleaseJournalRefused):
            self.journal()
        os.chmod(self.dir, 0o700)
        link = tempfile.mktemp()
        os.symlink(self.dir, link)
        self.addCleanup(os.unlink, link)
        with self.assertRaises(ReleaseJournalRefused):
            ReleaseJournal(link, region="r1", keys=Keys())
        with self.assertRaises(ReleaseJournalRefused):
            self.journal(keys=Keys(current="k9"))
        with self.assertRaises(ReleaseJournalRefused):
            ReleaseJournal(self.dir, region="r1", keys=Keys(), environment="production", test_hook=print)

    def test_a_gone_process_is_taken_up_whole_by_the_next_start_and_a_live_one_never(self) -> None:
        a = self.journal()
        self.write(a, rel(1), rel(2, tenant="t_b"))
        self.assertEqual(self.journal().take_up(100), [])  # a still runs: its lock is held
        self.gone(a)
        b = self.journal()
        self.assertEqual(sorted(b.take_up(100), key=lambda r: r.op_id), [rel(1), rel(2, tenant="t_b")])
        self.assertEqual(self.journal().take_up(100), [])  # b holds a's lock now
        b.forget("op_0001")
        b.forget("op_0002")
        b.close()
        left = os.listdir(self.dir)  # every file and the locks of a and b gone (the other two journals still run)
        self.assertEqual([n for n in left if a.owner in n or b.owner in n or n.endswith(rj.RECORD_SUFFIX)], [])

    def test_a_closed_process_leaves_its_files_for_the_next_start(self) -> None:
        a = self.journal()
        self.write(a, rel(1))
        a.close()
        self.assertEqual(self.journal().take_up(100), [rel(1)])

    def test_two_starts_racing_for_one_gone_owner_take_each_release_once(self) -> None:
        for _ in range(20):
            a = self.journal()
            self.write(a, *(rel(n) for n in range(1, 6)))
            self.gone(a)
            got: list[list[DiskRelease]] = []
            starters = [self.journal() for _ in range(3)]
            threads = [threading.Thread(target=lambda s=s: got.append(s.take_up(100))) for s in starters]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            ops = [r.op_id for g in got for r in g]
            self.assertEqual(sorted(ops), [f"op_{n:04d}" for n in range(1, 6)])
            for s in starters:
                for op in ops:
                    s.forget(op)
                s.close()
                self.open_journals.remove(s)
            self.assertEqual(self.files(), [])

    def test_a_lock_swapped_after_it_was_opened_is_not_taken(self) -> None:
        a = self.journal()
        self.write(a, rel(1))
        self.gone(a)
        real = rj.fcntl.flock
        lock = os.path.join(self.dir, f"budget-release.{a.owner}.lock")

        def swapped(fd, how):  # another start took the owner up and its lock went between open and flock
            if os.path.exists(lock) and os.fstat(fd).st_ino == os.stat(lock).st_ino:
                os.unlink(lock)
            return real(fd, how)
        b = self.journal()
        with mock.patch.object(rj.fcntl, "flock", swapped), self.assertNoLogs(LOG, logging.ERROR):
            self.assertEqual(b.take_up(100), [])  # a race, not a fault: nothing to say
        self.assertEqual(self.journal().take_up(100), [rel(1)])  # a fresh lock, taken by the next start

    def test_a_lock_file_the_journal_did_not_make_is_never_trusted_and_said(self) -> None:
        a = self.journal()
        self.write(a, rel(1))
        self.gone(a)
        Path(self.dir, f"budget-release.{a.owner}.lock").write_bytes(b"x")
        with self.assertLogs(LOG, logging.ERROR) as logs:
            self.assertEqual(self.journal().take_up(100), [])
        self.assertIn(f"could not look at an owner: owner={a.owner} error=EPERM", logs.output[0])
        self.assertEqual(len(self.files()), 1)  # left where it is, for a person

    def test_a_start_whose_new_lock_another_start_took_first_uses_a_fresh_id(self) -> None:
        real, calls = rj.fcntl.flock, []

        def busy_once(fd, how):
            calls.append(fd)
            if len(calls) == 1:
                raise BlockingIOError(errno.EWOULDBLOCK, "taken")
            return real(fd, how)
        with mock.patch.object(rj.fcntl, "flock", busy_once):
            j = self.journal()
        self.assertEqual(len(calls), 2)
        self.assertTrue(os.path.exists(os.path.join(self.dir, f"budget-release.{j.owner}.lock")))

    def test_a_record_that_cannot_be_read_now_is_left_for_a_later_start(self) -> None:
        for what in ("open", "read", "rename"):
            with self.subTest(what):
                a = self.journal()
                self.write(a, rel(1), rel(2))
                self.gone(a)
                target = f"budget-release.{a.owner}.op_0002.rel"
                if what == "rename":
                    Path(self.dir, target).write_bytes(b"")  # torn, and its rename aside fails
                real = {"open": rj.os.open, "read": rj.os.read, "rename": rj.os.rename}[what]
                fds: set[int] = set()

                def once(*args, real=real, what=what):
                    if what == "open" and args[0].endswith(target):
                        raise OSError(errno.EIO, "io")
                    if what == "read" and args[0] in fds:
                        raise OSError(errno.EIO, "io")
                    if what == "rename":
                        raise OSError(errno.EROFS, "ro")
                    result = real(*args)
                    return result

                def opening(path, *args, real_open=rj.os.open):
                    fd = real_open(path, *args)
                    if path.endswith(target):
                        fds.add(fd)
                    return fd
                patches = [mock.patch.object(rj.os, what, once)]
                if what == "read":
                    patches.append(mock.patch.object(rj.os, "open", opening))
                with contextlib.ExitStack() as stack:
                    for patch in patches:
                        stack.enter_context(patch)
                    stack.enter_context(self.assertLogs(LOG, logging.WARNING))
                    taken = self.journal().take_up(100)
                self.assertEqual(taken, [rel(1)])  # the readable one; the other waits under its name
                self.assertIn(target, self.files())  # still under its name, never set aside
                self.assertEqual(self.files(rj.ASIDE_SUFFIX), [])
                for j in self.open_journals:
                    j.close(0.5)
                self.open_journals.clear()
                if what != "rename":
                    self.assertEqual(self.journal().take_up(100), [rel(1), rel(2)])  # the next start takes it up
                    for j in self.open_journals:
                        j.close(0.5)
                    self.open_journals.clear()
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))

    def test_more_than_room_leaves_the_owner_on_disk_with_one_line(self) -> None:
        a = self.journal()
        self.write(a, rel(1), rel(2))
        self.gone(a)
        with self.assertLogs(LOG, logging.ERROR) as logs:
            self.assertEqual(self.journal().take_up(1), [])
        self.assertIn("more than this process keeps: count=2", logs.output[0])
        self.assertEqual(self.journal().take_up(2), [rel(1), rel(2)])

    def bad(self, change) -> tuple[list[DiskRelease], list[str]]:
        a = self.journal()
        self.write(a, rel(1), rel(2))
        self.gone(a)
        path = os.path.join(self.dir, f"budget-release.{a.owner}.op_0002.rel")
        change(path, a)
        with self.assertLogs(LOG, logging.WARNING) as logs:
            taken = self.journal().take_up(100)
        return taken, logs.output

    def test_a_torn_changed_or_renamed_record_is_set_aside_never_taken_up(self) -> None:
        def resign(path: str, body: bytes, j: ReleaseJournal) -> None:
            Path(path).write_bytes(body + b"\n" + rj._mac(j._ring.derived("k1")[1], body).hex().encode() + b"\n")

        changes = {
            "torn": lambda p, j: Path(p).write_bytes(Path(p).read_bytes()[:-9]),
            "empty": lambda p, j: Path(p).write_bytes(b""),
            "last_newline": lambda p, j: Path(p).write_bytes(Path(p).read_bytes()[:-1]),
            "mac": lambda p, j: Path(p).write_bytes(Path(p).read_bytes().replace(b"t_a", b"t_x")),
            "renamed": lambda p, j: os.rename(p, p.replace("op_0002", "op_0009")),
            "changed": lambda p, j: resign(p, Path(p).read_bytes().split(b"\n")[0].replace(b'"hold_2"', b'""'), j),
            "not_ours": lambda p, j: os.chmod(p, 0o640),
        }
        for what, change in changes.items():
            with self.subTest(what):
                taken, logs = self.bad(change)
                self.assertEqual(taken, [rel(1)])
                self.assertEqual(len(self.files(rj.ASIDE_SUFFIX)), 1)
                self.assertEqual(sum("set records aside at start" in line for line in logs), 1)
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))
                self.open_journals.clear()

    def test_another_region_environment_version_or_a_missing_key_is_left_in_place(self) -> None:
        def other(field: bytes, value: bytes):
            def change(path: str, j: ReleaseJournal) -> None:
                body = Path(path).read_bytes().split(b"\n")[0].replace(field, value)
                Path(path).write_bytes(body + b"\n" + rj._mac(j._ring.derived("k1")[1], body).hex().encode() + b"\n")
            return change

        cases = {"region": other(b'"region":"r1"', b'"region":"r2"'),
                 "environment": other(b'"env":"test"', b'"env":"x"'),
                 "version": other(b'"v":1', b'"v":2'), "key": other(b'"key_id":"k1"', b'"key_id":"k7"')}
        for what, change in cases.items():
            with self.subTest(what):
                taken, logs = self.bad(change)
                self.assertEqual(taken, [rel(1)])
                self.assertEqual(self.files(rj.ASIDE_SUFFIX), [])
                self.assertEqual(len(self.files()), 2)  # both still there: one taken up, one left in place
                self.assertEqual(sum(f"not taken up: {what}=1" in line for line in logs), 1)
                for j in self.open_journals:
                    j.close(0.5)
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))
                self.open_journals.clear()

    def test_a_lock_left_by_the_owner_of_a_file_left_in_place_stays(self) -> None:
        a = self.journal()
        self.write(a, rel(1))
        self.gone(a)
        path = os.path.join(self.dir, f"budget-release.{a.owner}.op_0001.rel")
        body = Path(path).read_bytes().split(b"\n")[0].replace(b'"region":"r1"', b'"region":"r2"')
        Path(path).write_bytes(body + b"\n" + rj._mac(a._ring.derived("k1")[1], body).hex().encode() + b"\n")
        with self.assertLogs(LOG, logging.ERROR):
            self.assertEqual(self.journal().take_up(100), [])
        r2 = ReleaseJournal(self.dir, region="r2", keys=Keys(), environment="test")
        self.open_journals.append(r2)
        self.assertEqual(r2.take_up(100), [rel(1)])  # the store of that region takes it up


class CrashTests(Case):
    """A real child process killed with SIGKILL at each step; the next start decides."""

    def test_a_kill_at_each_step_of_a_write(self) -> None:
        expect = {"write.created": ([], 1), "write.written": ([rel(1)], 0), "write.synced": ([rel(1)], 0),
                  "write.folder_synced": ([rel(1)], 0)}
        for step, (taken, aside) in expect.items():
            with self.subTest(step):
                self.assertEqual(self.child("write", step), -signal.SIGKILL)
                with self.assertLogs(LOG, logging.WARNING):
                    self.assertEqual(self.journal().take_up(100), taken)
                self.assertEqual(len(self.files(rj.ASIDE_SUFFIX)), aside)  # an empty file: torn, kept aside
                for j in self.open_journals:
                    j.close(0.5)
                self.open_journals.clear()
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))

    def test_a_kill_at_each_step_of_a_take_up_and_of_a_removal(self) -> None:
        for job, step in (("take", "take.locked"), ("take", "take.read"), ("forget", "remove.before")):
            with self.subTest(step):
                a = self.journal()
                self.write(a, rel(1))
                self.gone(a)
                self.assertEqual(self.child(job, step), -signal.SIGKILL)
                self.assertEqual(self.journal().take_up(100), [rel(1)])  # still there, taken up by the next
                for j in self.open_journals:
                    j.close(0.5)
                self.open_journals.clear()
                for name in os.listdir(self.dir):
                    os.unlink(os.path.join(self.dir, name))

    def test_the_child_runs_to_the_end_without_a_kill(self) -> None:
        self.assertEqual(self.child("write", "none"), 0)
        self.assertEqual(self.journal().take_up(100), [rel(1), rel(2)])


if __name__ == "__main__":
    unittest.main()
