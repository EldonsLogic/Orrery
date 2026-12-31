"""ERP-025 slice 7c: the PDF worker (ADR-0145 3.2), its locked-down child and its parent.

The filter tests start `erp_025_render_child.py` exactly as the parent starts the real child (`render_worker.start`)
and probe the real, unpatched `lock_down` from inside it: every refused call, every way to change a file of the same
user, the parent's and a sibling's environment and memory (Yama's ptrace rule lifted for this process, so only the
lock can refuse), signals and limits on other processes, the 32-bit and x32 paths, the limits, the environment, the
working folder and the open descriptors; Landlock is also probed alone. They need Linux on x86-64 with Landlock and
nothing else, so they run offline and, through the CE-SEC-005 list, on the engine image; they fail, not skip, where
Landlock is missing. The parent tests use the same script as a broken child. The real render runs only where
WeasyPrint is installed.
"""
from __future__ import annotations

import ast
import ctypes
import errno
import importlib.util
import io
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from change_engine.print_formats import render_worker as w

HERE = pathlib.Path(__file__).resolve().parent
PKG = HERE.parent
CHILD = str(HERE / "erp_025_render_child.py")
LINUX = sys.platform.startswith("linux")
X86_64 = LINUX and os.uname().machine == "x86_64"
REFUSED = 131  # ENOTRECOVERABLE, the worker's answer; the container's own filter answers EPERM
MB = 1024 * 1024


def run_child(line: str, timeout: float = 60):
    """Start the stand-in child as the parent would; returns (exit status, stdout, status pipe, status fd number)."""
    status_r, status_w = os.pipe()
    try:
        proc = w.start(CHILD, status_w)
    finally:
        os.close(status_w)
    try:
        out, _ = proc.communicate(line.encode() + b"\n", timeout=timeout)
        status = b""
        while chunk := os.read(status_r, 256):
            status += chunk
    finally:
        os.close(status_r)
    return proc.returncode, out, status, status_w


def gone(pid: int) -> bool:
    """No such process, a zombie that nobody has reaped yet (Z), or one that is being reaped (X)."""
    try:
        with open(f"/proc/{pid}/status") as handle:
            return any(line.startswith("State:") and line.split()[1] in ("Z", "X") for line in handle)
    except (FileNotFoundError, ProcessLookupError):  # the second when it ends between open and read
        return True


def group_gone(pgid: int) -> bool:
    """No living member in the process group: no process has it as its group id, or every one that has is a zombie
    (Z) or being reaped (X). An orphaned grandchild stays a zombie until whoever adopted it reaps it, and in a
    container without an init that may be never; a signal to its group still succeeds meanwhile (#1213 review, Low).
    """
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    for stat in pathlib.Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()  # after the name, which may hold spaces and ")"
        except (FileNotFoundError, ProcessLookupError, IndexError):
            continue  # ended meanwhile
        if int(fields[2]) == pgid and fields[0] not in ("Z", "X"):
            return False
    return True


def make_folder() -> str:
    """A folder of this user with a file `victim` (b"hello", mode 0o640) and an empty folder `folder`."""
    folder = tempfile.mkdtemp(prefix="erp025-render-")
    victim = os.path.join(folder, "victim")
    pathlib.Path(victim).write_bytes(b"hello")
    os.chmod(victim, 0o640)
    os.mkdir(os.path.join(folder, "folder"))
    return folder


def folder_state(folder: str):
    victim = os.stat(os.path.join(folder, "victim"))
    return sorted(os.listdir(folder)), pathlib.Path(folder, "victim").read_bytes(), oct(victim.st_mode), \
        victim.st_mtime_ns


PR_SET_PTRACER, PR_SET_PTRACER_ANY = 0x59616D61, ctypes.c_ulong(-1)
WRITES = ("open_write", "open_read_write", "open_create", "open_truncate", "open_tmpfile", "openat_write",
          "openat_truncate", "openat_create", "file_write", "os_rename", "os_unlink", "os_rmdir", "os_mkdir",
          "os_symlink", "os_link", "mkfifo", "os_chmod", "os_fchmod", "os_chown", "os_fchown", "os_utime",
          "truncate_path", "os_setxattr", "os_removexattr", "set_inode_flags", "ioctl_setversion")
# The same families by call number, with empty arguments: refused before the kernel reads them.
CALLS_FILE = ("creat", "openat2", "open_by_handle_at", "truncate", "ftruncate", "fallocate", "rename", "renameat",
              "renameat2", "link", "linkat", "symlink", "symlinkat", "unlink", "unlinkat", "mkdir", "mkdirat", "rmdir",
              "mknod", "mknodat", "chmod", "fchmod", "fchmodat", "fchmodat2", "chown", "fchown", "lchown", "fchownat",
              "utime", "utimes", "futimesat", "utimensat", "file_setattr", "setxattr", "lsetxattr", "fsetxattr",
              "removexattr", "lremovexattr", "fremovexattr", "setxattrat", "removexattrat")
OTHERS = ("parent_environ", "parent_mem", "parent_maps", "sibling_environ", "sibling_mem", "sibling_maps")


@unittest.skipUnless(X86_64, "the filter runs on Linux x86-64 only")
class FilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """One probe child and one Landlock-only child, each against its own folder, with a sibling process of
        the same user running and Yama's ptrace rule lifted for this process (so only the lock can refuse)."""
        cls.folder, cls.landlock_folder = make_folder(), make_folder()
        cls.before = folder_state(cls.folder)
        cls.sibling = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        libc = ctypes.CDLL(None, use_errno=True)
        libc.prctl(PR_SET_PTRACER, PR_SET_PTRACER_ANY, 0, 0, 0)
        try:
            code, out, _, _ = run_child("unlocked_mem")
            cls.unlocked = json.loads(out)
            code, out, _, cls.status_fd = run_child(f"probe {cls.folder} {cls.sibling.pid}")
            assert code == 0, (code, out[-500:])
            cls.found = json.loads(out)
            code, out, _, _ = run_child(f"landlock_only {cls.landlock_folder} {cls.sibling.pid}")
            assert code == 0, (code, out[-500:])
            cls.landlock = json.loads(out)
        finally:
            libc.prctl(PR_SET_PTRACER, 0, 0, 0, 0)

    @classmethod
    def tearDownClass(cls):
        cls.sibling.kill()
        cls.sibling.wait()
        for folder in (cls.folder, cls.landlock_folder):
            shutil.rmtree(folder)

    def test_every_way_to_open_or_use_a_socket_is_refused(self):
        for name in ("socket", "socketpair", "connect", "bind", "listen", "accept", "accept4", "io_uring_setup",
                     "io_uring_enter", "io_uring_register", "socket_module"):
            with self.subTest(call=name):
                self.assertEqual(self.found[name], REFUSED)

    def test_no_new_program_and_no_new_process(self):
        for name in ("execve", "execveat", "os_execv", "fork", "clone_process", "setsid", "setpgid"):
            with self.subTest(call=name):
                self.assertEqual(self.found[name], REFUSED)
        self.assertEqual(self.found["clone3"], errno.ENOSYS)  # the C library falls back to clone
        self.assertEqual(self.found["thread"], "started")  # clone with CLONE_THREAD still works (a render needs it)

    def test_vfork_is_refused(self):
        code, out, _, _ = run_child("vfork")
        self.assertEqual((code, json.loads(out)), (0, {"vfork": REFUSED}))

    def test_no_namespace_mount_or_kernel_object_calls(self):
        """The review's Medium 4: refused by this filter (131), not only by the container's default one."""
        for name in ("unshare", "setns", "mount", "umount2", "pivot_root", "chroot", "open_tree", "move_mount",
                     "fsopen", "fsconfig", "fsmount", "fspick", "mount_setattr", "open_tree_attr", "bpf",
                     "userfaultfd", "perf_event_open", "keyctl", "add_key", "request_key"):
            with self.subTest(call=name):
                self.assertEqual(self.found[name], REFUSED)

    def test_no_reach_into_another_process(self):
        for name in ("ptrace", "process_vm_readv", "process_vm_writev", "pidfd_getfd", "kill", "tkill", "tgkill",
                     "rt_sigqueueinfo", "rt_tgsigqueueinfo", "pidfd_send_signal", "setpriority",
                     "sched_setaffinity", "sched_setscheduler", "sched_setparam", "sched_setattr", "ioprio_set",
                     "kill_parent", "prlimit_parent", "drop_parent_death_signal", "fcntl_setown", "fcntl_setown_ex",
                     "fcntl_setsig", "fcntl_setlease"):
            with self.subTest(call=name):
                self.assertEqual(self.found[name], REFUSED)
        self.assertEqual((self.found["prlimit_own"], self.found["fcntl_async"], self.found["ioctl_fionread"]),
                         (0, 0, 0))
        self.assertIsNone(self.sibling.poll())  # no signal reached it (F_SETOWN with F_SETSIG would kill it)

    def test_no_file_lock_and_no_change_to_its_own_alarm(self):
        """Fix round 2: an exclusive lock on a file it can only read, and clearing its own wall alarm, are refused.
        The probe tries alarm(0) and setitimer before it reads the alarm, so the alarm left proves it stayed set."""
        for name in ("flock_exclusive", "fcntl_setlk", "fcntl_setlkw", "fcntl_ofd_setlk", "fcntl_ofd_setlkw",
                     "alarm", "setitimer", "timer_settime", "timer_delete"):
            with self.subTest(call=name):
                self.assertEqual(self.found[name], REFUSED)
        self.assertTrue(0 < self.found["alarm_left"] <= 20, self.found["alarm_left"])

    def test_no_shared_memory_semaphore_or_message_queue(self):
        """Objects that would outlive the group kill (and System V memory that is not under the address-space cap)."""
        for name in ("shmget", "shmat", "shmctl", "semget", "semop", "semctl", "semtimedop", "msgget", "msgsnd",
                     "msgrcv", "msgctl", "mq_open", "mq_unlink", "mq_timedsend", "mq_timedreceive", "mq_notify",
                     "mq_getsetattr"):
            with self.subTest(call=name):
                self.assertEqual(self.found[name], REFUSED)

    def test_no_read_of_another_process_environment_or_memory(self):
        """The review's Mediums 2 and 3: the parent's and a sibling's environment (the internal token), maps and
        memory, with Yama's rule lifted for the parent. The control shows that without the lock the memory opens."""
        self.assertEqual(self.unlocked, {"parent_mem": 0})
        for name in OTHERS:
            with self.subTest(what=name):
                self.assertEqual(self.found[name], errno.EACCES)
                self.assertEqual(self.landlock[name], errno.EACCES)  # the Landlock domain is what refuses

    def test_no_file_is_changed_made_or_removed(self):
        """The review's High 1: every way the review used, and the rest of each family, on this user's files."""
        for name in WRITES + CALLS_FILE:
            with self.subTest(call=name):
                self.assertEqual(self.found[name], REFUSED)
        self.assertEqual(self.found["map_write"], errno.EACCES)  # a shared writable map needs a writable descriptor
        for name in ("open_read", "openat_read", "list_folder", "list_root"):
            with self.subTest(read=name):
                self.assertEqual(self.found[name], 0)
        self.assertEqual(folder_state(self.folder), self.before)

    def test_landlock_alone_refuses_writes(self):
        """Landlock is a second wall: without the seccomp filter it still refuses every write it covers."""
        for name in ("open_write", "open_read_write", "open_create", "openat_write", "openat_create", "file_write",
                     "os_rename", "os_unlink", "os_rmdir", "os_mkdir", "os_symlink", "os_link", "mkfifo"):
            with self.subTest(call=name):
                self.assertEqual(self.landlock[name], errno.EACCES)

    def test_the_filter_binds_a_thread_that_runs_when_it_loads(self):
        code, out, _, _ = run_child("seccomp_other_thread")
        self.assertEqual((code, json.loads(out)), (0, {"socket": REFUSED}))

    def test_limits_order_environment_and_descriptors(self):
        self.assertEqual(self.found["limits"], {
            "RLIMIT_CORE": [0, 0], "RLIMIT_FSIZE": [0, 0], "RLIMIT_NOFILE": [64, 64],
            "RLIMIT_AS": [768 * MB, 768 * MB], "RLIMIT_CPU": [20, 21]})
        self.assertEqual((self.found["no_new_privs"], self.found["seccomp"]), ("1", "2"))
        self.assertLessEqual(set(self.found["env"]), {"LC_CTYPE"})  # Python's own locale coercion at most
        self.assertEqual(self.found["cwd"], "/")
        self.assertEqual(self.found["fds"], [0, 1, 2, self.status_fd])
        self.assertEqual(self.found["parent_death_signal"], signal.SIGKILL)
        self.assertTrue(0 < self.found["alarm_left"] <= 20, self.found["alarm_left"])

    def test_32_bit_and_x32_calls_kill_the_child(self):
        for mode in ("int80", "x32"):
            with self.subTest(mode=mode):
                code, out, _, _ = run_child(mode)
                self.assertEqual((code, out), (-signal.SIGSYS, b""))

    def test_no_render_without_every_lock(self):
        """Another processor, a filter or Landlock that does not load, a second thread, or a parent that is not the
        one that started it: nothing is rendered."""
        with mock.patch.object(w, "_CHILD", CHILD):
            self.assertEqual(w.render_pdf("stub_ok\n"), (b"%PDF-1.7 stub", 1))  # the same stub renders here
            # #1183 L5: the step that failed comes back as a word of the closed list, for the engine's log
            for mode, step in (("foreign", "processor"), ("no_filter", "seccomp"), ("no_landlock", "landlock"),
                               ("no_landlock_restrict", "landlock"), ("thread", "threads")):
                with self.subTest(mode=mode), self.assertRaises(w.RenderRefused) as caught:
                    w.render_pdf(mode + "\n")
                self.assertEqual((caught.exception.code, caught.exception.reason), ("document_pdf_unavailable", step))
            wrong = os.getpid() + 1  # any number but this process's own
            with mock.patch.object(w.os, "getpid", return_value=wrong), self.assertRaises(w.RenderRefused) as caught:
                w.render_pdf("stub_ok\n")
            self.assertEqual((caught.exception.code, caught.exception.reason), ("document_pdf_unavailable", "parent_gone"))

    def test_the_child_ends_when_its_parent_dies(self):
        """A parent that is killed mid-render (no group kill runs): the parent-death signal ends the child."""
        script = ("import importlib.util, os, sys\n"
                  "spec = importlib.util.spec_from_file_location('rw', sys.argv[1])\n"
                  "w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)\n"
                  "r, s = os.pipe()\n"
                  "proc = w.start(sys.argv[2], s)\n"
                  "os.close(s)\n"
                  "proc.stdin.write(b'sleep_locked\\n'); proc.stdin.flush()\n"
                  "print(proc.pid, os.read(r, 16).decode(), flush=True)\n"
                  "os._exit(0)\n")
        done = subprocess.run([sys.executable, "-c", script, str(PKG / "print_formats" / "render_worker.py"), CHILD],
                              capture_output=True, text=True, timeout=30)
        pid, said = done.stdout.split()
        pid = int(pid)
        try:
            self.assertEqual(said, "locked")
            deadline = time.monotonic() + 5
            while not gone(pid) and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(gone(pid))
        finally:
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    def test_the_child_ends_at_its_own_wall_limit(self):
        with mock.patch.object(w, "_CHILD", CHILD), mock.patch.object(w, "WALL_SECONDS", 10), \
                mock.patch.object(w, "start", side_effect=w.start) as started, \
                self.assertRaises(w.RenderRefused) as caught:
            begun = time.monotonic()
            w.render_pdf("alarm\n")
        self.assertLess(time.monotonic() - begun, 5)  # the child's 1 s alarm, not the parent's 10 s
        self.assertEqual(caught.exception.code, "document_render_limit")
        self.assertEqual(started.call_count, 1)

    def test_a_native_abort_still_ends_the_child(self):
        with mock.patch.object(w, "_CHILD", CHILD), self.assertRaises(w.RenderRefused) as caught:
            begun = time.monotonic()
            w.render_pdf("abort\n")
        self.assertLess(time.monotonic() - begun, 5)
        self.assertEqual(caught.exception.code, "document_pdf_failed")

    def test_memory_over_the_address_space_is_the_render_limit(self):
        with mock.patch.object(w, "_CHILD", CHILD), self.assertRaises(w.RenderRefused) as caught:
            w.render_pdf("memory\n")
        self.assertEqual(caught.exception.code, "document_render_limit")

    def test_another_processor_is_refused_before_anything_is_set(self):
        with mock.patch.object(w.os, "uname", return_value=os.uname_result(("Linux", "h", "r", "v", "aarch64"))), \
                mock.patch.object(w.ctypes, "CDLL") as libc, self.assertRaises(OSError):
            w.lock_down(os.getppid())
        libc.assert_not_called()


@unittest.skipUnless(LINUX, "the parent's process handling is Linux's")
class ParentTests(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(w, "_CHILD", CHILD),):
            p.start()
            self.addCleanup(p.stop)
        self.started = []
        real = w.start

        def start(script, status_w):
            proc = real(script, status_w)
            self.started.append(proc)
            return proc

        p = mock.patch.object(w, "start", side_effect=start)
        p.start()
        self.addCleanup(p.stop)

    def refused(self, html):
        with self.assertRaises(w.RenderRefused) as caught:
            w.render_pdf(html)
        return caught.exception.code

    def assert_group_gone(self):
        proc = self.started[-1]
        self.assertIsNotNone(proc.returncode)  # reaped
        self.assertTrue(group_gone(proc.pid))

    def test_a_group_is_gone_only_when_no_member_lives(self):
        proc = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE, start_new_session=True)
        self.addCleanup(proc.stdin.close)
        try:
            self.assertFalse(group_gone(proc.pid))  # a living member
        finally:
            proc.kill()
        deadline = time.monotonic() + 5
        while not group_gone(proc.pid) and time.monotonic() < deadline:  # an unreaped zombie counts as gone
            time.sleep(0.05)
        self.assertTrue(group_gone(proc.pid))
        self.assertIsNone(proc.returncode)  # not reaped yet: the signal to its group still succeeds
        os.killpg(proc.pid, 0)
        proc.wait()
        self.assertTrue(group_gone(proc.pid))

    def test_a_process_that_ends_while_its_state_is_read_counts_as_gone(self):
        proc = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        self.addCleanup(proc.stdin.close)
        real_open = open

        def open_then_end(*args, **kwargs):
            handle = real_open(*args, **kwargs)
            proc.kill()
            proc.wait()
            return handle

        with mock.patch.dict(globals(), open=open_then_end):
            self.assertTrue(gone(proc.pid))

    def test_only_a_dead_state_counts_as_gone(self):
        for state, dead in (("Z (zombie)", True), ("X (dead)", True), ("R (running)", False), ("S (sleeping)", False)):
            status = f"Name:\tZX\nState:\t{state}\n"
            with self.subTest(state), mock.patch.dict(globals(), open=lambda *_: io.StringIO(status)):
                self.assertEqual(gone(1), dead)

    def test_the_pdf_cap_and_at_most_one_byte_more_is_read(self):
        read, real_read = [], os.read

        def counted(fd, size):
            data = real_read(fd, size)
            read.append(len(data))
            return data

        with mock.patch.object(w, "MAX_PDF_BYTES", 1000):
            self.assertEqual(w.render_pdf("flood 1000\n"), (b"%PDF-" + b"0" * 995, 1))
            with mock.patch.object(w.os, "read", side_effect=counted):
                self.assertEqual(self.refused("flood 200000\n"), "document_pdf_too_long")
        self.assertLessEqual(sum(read), 1001)
        self.assert_group_gone()

    def test_the_wall_limit_kills_the_whole_group(self):
        with mock.patch.object(w, "WALL_SECONDS", 1):
            started = time.monotonic()
            self.assertEqual(self.refused("sleep\n"), "document_render_limit")
            self.assertLess(time.monotonic() - started, 5)
        self.assert_group_gone()

    def test_a_grandchild_holding_the_output_is_killed_with_the_group(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(w, "WALL_SECONDS", 2):
            where = os.path.join(folder, "pid")
            self.assertEqual(self.refused(f"grandchild {where}\n"), "document_render_limit")
            grandchild = int(pathlib.Path(where).read_text())
        deadline = time.monotonic() + 5
        while not gone(grandchild) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(gone(grandchild))
        self.assert_group_gone()

    def test_cpu_limit_signals_are_the_render_limit(self):
        for mode in ("xcpu", "kill9"):
            with self.subTest(mode=mode):
                self.assertEqual(self.refused(mode + "\n"), "document_render_limit")
                self.assert_group_gone()

    def test_only_a_listed_status_is_accepted(self):
        for status in ("pages:0", "pages:1x", "pages:1234567", "code:made_up", "code:other", "",
                       "code:document_pdf_unavailable", "code:document_pdf_unavailable:made_up",
                       "code:document_pdf_unavailable:landlock:x", "code:document_pdf_failed:landlock",
                       "code:document_pdf_unavailable:/etc/passwd"):
            with self.subTest(status=status):
                self.assertEqual(self.refused(f"status {status}\n"), "document_pdf_failed")
        for code in w.CODES:
            if code == "document_pdf_unavailable":
                continue
            with self.subTest(code=code), self.assertRaises(w.RenderRefused) as caught:
                w.render_pdf(f"status code:{code}\n")
            self.assertEqual((caught.exception.code, caught.exception.reason), (code, None))
        for word in w.UNAVAILABLE:
            with self.subTest(word=word), self.assertRaises(w.RenderRefused) as caught:
                w.render_pdf(f"status code:document_pdf_unavailable:{word}\n")
            self.assertEqual((caught.exception.code, caught.exception.reason), ("document_pdf_unavailable", word))
            self.assertLessEqual(len(f"code:document_pdf_unavailable:{word}"), 64)  # the status cap
        for code, word in (("document_pdf_unavailable", "made_up"), ("document_pdf_failed", "landlock")):
            self.assertIsNone(w.RenderRefused(code, word).reason)  # the refusal itself keeps only a listed word
        self.assertEqual(w.render_pdf("status pages:3\n"), (b"%PDF-1.7 x", 3))

    def test_output_that_is_not_a_pdf_or_a_child_that_ends_early_is_failed(self):
        self.assertEqual(self.refused("not_pdf\n"), "document_pdf_failed")
        self.assertEqual(self.refused("exit_early\n" + "x" * (4 * MB)), "document_pdf_failed")
        self.assert_group_gone()

    def test_a_fault_in_the_parent_still_kills_and_reaps_the_child(self):
        with mock.patch.object(w, "_exchange", side_effect=RuntimeError("parent fault")), \
                self.assertRaises(RuntimeError):
            w.render_pdf("sleep\n")
        self.assert_group_gone()

    def test_the_child_gets_an_empty_environment_and_a_new_session(self):
        with mock.patch.object(w.subprocess, "Popen") as popen:
            w.start("/x/child.py", 7)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [sys.executable, "-I", "-B", "/x/child.py", "7", str(os.getpid())])
        self.assertEqual({k: kwargs[k] for k in ("env", "cwd", "close_fds", "pass_fds", "start_new_session")},
                         {"env": {}, "cwd": "/", "close_fds": True, "pass_fds": (7,), "start_new_session": True})


class BoundaryTests(unittest.TestCase):
    def test_neither_the_reader_nor_the_hook_imports_the_pdf_library(self):
        """ADR-0145 3.2 (the #1177 review's L5): the PDF is made only in the child, never in the web worker."""
        for path in (PKG / "print_formats" / "document_reader.py", PKG / "api" / "act_as_hook.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                with self.subTest(file=path.name, line=getattr(node, "lineno", 0)):
                    self.assertFalse(any(n.split(".")[0] == "weasyprint" for n in names))

    def test_the_worker_imports_only_the_standard_library_at_its_top(self):
        tree = ast.parse((PKG / "print_formats" / "render_worker.py").read_text(encoding="utf-8"))
        top = {a.name.split(".")[0] for n in tree.body if isinstance(n, ast.Import) for a in n.names} | \
              {n.module.split(".")[0] for n in tree.body if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(top, {"__future__", "ctypes", "os", "re", "resource", "selectors", "signal", "struct",
                                   "subprocess", "sys", "time"})

    def test_in_a_fresh_process_every_module_leaves_the_default_store(self):
        """Import every module outside tests/ in a new process; the store is still the default Redis store (the #1177
        review's L2). A module that cannot import is recorded with the module it misses. Offline the engine is
        missing; on the engine image (CE-SEC-005 runs this file there) only `services` and `components` may be: the
        importer and compliance modules use those repository packages, which the image does not carry."""
        script = (
            "import importlib, json, pathlib, sys\n"
            "pkg = pathlib.Path(sys.argv[1])\n"
            "failed = []\n"
            "for path in sorted(pkg.rglob('*.py')):\n"
            "    rel = path.relative_to(pkg.parent).with_suffix('')\n"
            "    if 'tests' in rel.parts:\n"
            "        continue\n"
            "    name = '.'.join(rel.parts[:-1] if rel.name == '__init__' else rel.parts)\n"
            "    try:\n"
            "        importlib.import_module(name)\n"
            "    except ModuleNotFoundError as exc:\n"
            "        failed.append([name, (exc.name or '').split('.')[0]])\n"
            "    except Exception as exc:\n"
            "        failed.append([name, type(exc).__name__])\n"
            "from change_engine.api import act_as_hook, render_leases\n"
            "store = act_as_hook.LEASE_STORE\n"
            "print(json.dumps({'failed': failed, 'type': type(store) is render_leases.RedisLeases,\n"
            "                  'default': vars(store) == {'_redis': None, '_host': None}}))\n")
        done = subprocess.run([sys.executable, "-c", script, str(PKG)], capture_output=True, text=True,
                              timeout=300, cwd=str(PKG.parent))
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        found = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual((found["type"], found["default"]), (True, True))
        try:
            import frappe  # noqa: F401
        except ImportError:
            return  # offline: modules that need the engine are named in `failed`
        self.assertLessEqual({missing for _, missing in found["failed"]}, {"services", "components"}, found["failed"])

    def test_the_pdf_cap_is_the_same_in_the_worker_and_the_hook(self):
        from change_engine.api import act_as_hook

        self.assertEqual(w.MAX_PDF_BYTES, act_as_hook.MAX_PDF_BYTES)
        self.assertEqual(w.MAX_PDF_BYTES, 8 * MB)
        self.assertEqual((w.WALL_SECONDS, w.CPU_SECONDS, w.ADDRESS_SPACE), (20, 20, 768 * MB))


@unittest.skipUnless(X86_64 and importlib.util.find_spec("weasyprint"), "the real render needs WeasyPrint")
class RealRenderTests(unittest.TestCase):
    def test_a_page_renders_in_the_locked_down_child(self):
        pdf, pages = w.render_pdf("<html><body><p>x</p></body></html>")
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertEqual(pages, 1)
        self.assertNotIn(b"weasyprint", pdf.lower())

    def test_a_file_or_url_is_refused_in_the_child(self):
        for url in ("file:///etc/passwd", "http://127.0.0.1:9/x.png"):
            with self.subTest(url=url), self.assertRaises(w.RenderRefused) as caught:
                w.render_pdf(f"<html><body><img src='{url}'/></body></html>")
            self.assertEqual(caught.exception.code, "document_pdf_fetch_refused")


if __name__ == "__main__":
    unittest.main()
