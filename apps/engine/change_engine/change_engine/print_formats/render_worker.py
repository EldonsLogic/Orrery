"""ERP-025 slice 7c: the PDF is made in a spawned, locked-down child process (ADR-0145 3.2).

Parent (`render_pdf`, in the web worker): starts `sys.executable -I -B <this file> <status fd> <parent pid>` by exec,
never fork, with an empty environment, cwd `/`, a new session and process group, and no file descriptor but its
three pipes and the status pipe. It writes the HTML and reads the PDF under one wall limit, reads at most
`MAX_PDF_BYTES` + 1 bytes, then kills the child's whole process group before it reaps the child, in every path.

Child (this file run as a script; it imports nothing of the app package, only the standard library and WeasyPrint):
`lock_down` runs while the child has one thread and, in this order, sets no_new_privs; the limits (no core file, a
zero file size, address space, CPU, few files); its own wall alarm; a kill when its parent dies (and checks that the
parent is still the one that started it); a Landlock domain; and a seccomp filter through ctypes. Only then does it
import WeasyPrint and read the HTML. If any step fails, on any processor but x86-64, or on a kernel without Landlock,
the child refuses and nothing is rendered: it never runs unlocked.

- No file is changed, made or removed. Landlock handles every write right of its first version with no rule (no
  file opened for writing, made, linked or removed anywhere); the filter refuses every open or openat that asks to
  write, create or truncate, and creat, openat2, open_by_handle_at, truncate, ftruncate, fallocate, and every call
  that renames, links, removes or makes a name, or changes a mode, an owner, a time or an extended attribute; ioctl
  is allowed only for five terminal and descriptor requests (no inode flag, version or verity change), and fcntl
  may not take a lease or a lock (nor may flock), so it cannot block another process's use of a file. A shared
  writable map needs a descriptor of a stored file opened for writing, which the child cannot get: it is given its
  pipes and /dev/null, and memfd_create still gives it a memory file that can hold no data (its size stays 0).
- No other process is reached. Landlock refuses ptrace-type access to every process outside the domain whatever
  the kernel's ptrace setting: the parent's and the other web workers' /proc environment (the internal token),
  memory and maps. The filter refuses ptrace, process_vm_readv/writev, pidfd_getfd, every call that sends a signal
  (kill, tkill, tgkill, rt_sigqueueinfo, rt_tgsigqueueinfo, pidfd_send_signal, and fcntl's F_SETOWN, F_SETOWN_EX
  and F_SETSIG, which make the kernel signal a chosen process), prlimit64 on another process, the priority and
  scheduling calls (setpriority, sched_setaffinity, sched_setscheduler, sched_setparam, sched_setattr, ioprio_set),
  and System V shared memory, semaphores and message queues and POSIX message queues (objects that outlive the
  group kill).
- No network, program, process, namespace or mount: socket calls and io_uring, execve and execveat, fork, vfork and
  clone without CLONE_THREAD (clone3 answers ENOSYS so the C library falls back to clone), setsid and setpgid,
  unshare, setns, the old and new mount calls, chroot, bpf, userfaultfd, perf_event_open and the key calls. It kills
  the process on a foreign architecture field (the 32-bit `int 0x80` path) and on the x32 call range. This filter
  adds to the container runtime's own default seccomp profile, which must stay on (a hosting condition).
- Its own wall alarm cannot be cleared or moved: alarm and setitimer are refused. timer_settime and timer_delete are
  refused too; they act on POSIX timers, not on that alarm, and a render uses none.
WeasyPrint and fontconfig need none of these: they read font files and write only to the pipes. With no HOME,
fontconfig finds no cache it may write and rescans the fonts (about 1.4 s, measured); its messages go nowhere.
Not covered: the child runs as the engine's user and can read every file that user can read. One server serves several
companies, so that is every company's files and site configuration (their database passwords and the keys that sign
"act as a user"), not only those of the company printing; the data-only URL fetcher is what keeps the page from asking
for them. A taken-over child can still block its alarm signal (the kernel keeps the mask, but the new mask is passed
by pointer to rt_sigprocmask, which a filter cannot read), so ignoring or catching it is not refused either, and it can
ignore SIGXCPU at 20 s of CPU; what ends it then is the kernel's kill at 21 s of CPU, the parent's 20 s wall limit
with its kill of the whole group, and the kill when the parent dies (which the filter keeps it from clearing). It may
start threads (a render needs them: with new threads refused, no page renders) up to the container's process limit,
and their memory counts in its one 768 MB address space; hosting sets that limit. Every condition the host must meet
is listed in one place: docs/runbooks/customer-document-pdf-hosting.md.
When a lock step fails, the child says which one, as a word of `UNAVAILABLE` on the status pipe; the parent passes
it on as the refusal's `reason` (no path, no message, no customer data), for the engine's log line.
"""
from __future__ import annotations

import ctypes
import os
import re
import resource
import selectors
import signal
import struct
import subprocess
import sys
import time

WALL_SECONDS = 20  # (P) ADR-0145 3.2
CPU_SECONDS = 20  # (P)
ADDRESS_SPACE = 768 * 1024 * 1024  # (P)
MAX_PDF_BYTES = 8 * 1024 * 1024  # (P) contracts/document-routes.md section 4
OPEN_FILES = 64
_CHILD = os.path.abspath(__file__)  # the script the parent starts (tests point it at a stand-in child)
REFUSED_ERRNO = 131  # ENOTRECOVERABLE: not what the container's own filter answers, so a test can tell them apart
# The child's refusal codes; the parent accepts no other (all are `other` at the route except the render limit).
CODES = ("document_render_limit", "document_pdf_fetch_refused", "document_pdf_failed", "document_pdf_unavailable")
# Why the child could not render (`document_pdf_unavailable` only): the lock step that failed, or no PDF library. A
# closed list, set by the code at each step, never taken from an exception's text. A hint for the engine's log, not
# proof: the word names the step that was running, not the cause, so `no_library` is any import error of the PDF
# library (a module it needs, a file the lock refuses), and `no_new_privs` also a C library that did not load.
UNAVAILABLE = ("processor", "threads", "no_new_privs", "limits", "alarm", "parent_death", "parent_gone", "landlock",
               "seccomp", "no_library")
_STATUS = re.compile(r"pages:([1-9][0-9]{0,5})|code:(" + "|".join(c for c in CODES if c != "document_pdf_unavailable")
                     + r")|code:document_pdf_unavailable:(" + "|".join(UNAVAILABLE) + r")")

_AUDIT_ARCH_X86_64 = 0xC000003E
_X32_BIT = 0x40000000
# x86-64 call numbers, from the kernel's asm/unistd_64.h (7.0).
_REFUSED = (41, 53, 42, 49, 50, 43, 288,  # socket socketpair connect bind listen accept accept4
            425, 426, 427,  # io_uring_setup io_uring_enter io_uring_register
            59, 322, 57, 58, 112, 109,  # execve execveat fork vfork setsid setpgid
            101, 310, 311, 438,  # ptrace process_vm_readv process_vm_writev pidfd_getfd
            85, 437, 304, 76, 77, 285,  # creat openat2 open_by_handle_at truncate ftruncate fallocate
            82, 264, 316, 86, 265, 88, 266,  # rename renameat renameat2 link linkat symlink symlinkat
            87, 263, 83, 258, 84, 133, 259,  # unlink unlinkat mkdir mkdirat rmdir mknod mknodat
            90, 91, 268, 452, 92, 93, 94, 260,  # chmod fchmod fchmodat fchmodat2 chown fchown lchown fchownat
            132, 235, 261, 280, 469,  # utime utimes futimesat utimensat file_setattr
            188, 189, 190, 197, 198, 199, 463, 466,  # setxattr lsetxattr fsetxattr removexattr lremovexattr
            #                                          fremovexattr setxattrat removexattrat
            272, 308, 165, 166, 155, 161,  # unshare setns mount umount2 pivot_root chroot
            428, 429, 430, 431, 432, 433, 442, 467,  # open_tree move_mount fsopen fsconfig fsmount fspick
            #                                          mount_setattr open_tree_attr
            321, 323, 298, 250, 248, 249,  # bpf userfaultfd perf_event_open keyctl add_key request_key
            62, 200, 234, 129, 297, 424,  # kill tkill tgkill rt_sigqueueinfo rt_tgsigqueueinfo pidfd_send_signal
            141, 203, 144, 142, 314, 251,  # setpriority sched_setaffinity sched_setscheduler sched_setparam
            #                                sched_setattr ioprio_set
            29, 30, 31, 64, 65, 66, 220, 68, 69, 70, 71,  # shmget shmat shmctl semget semop semctl semtimedop
            #                                               msgget msgsnd msgrcv msgctl
            240, 241, 242, 243, 244, 245,  # mq_open mq_unlink mq_timedsend mq_timedreceive mq_notify mq_getsetattr
            73,  # flock (an exclusive lock needs only a read descriptor)
            37, 38,  # alarm setitimer: its own alarm stays set
            223, 226)  # timer_settime timer_delete: POSIX timers, not that alarm; a render uses none
_CLONE, _CLONE3, _CLONE_THREAD = 56, 435, 0x00010000
_OPEN, _OPENAT, _PRLIMIT64, _PRCTL, _IOCTL, _FCNTL = 2, 257, 302, 157, 16, 72
# O_WRONLY O_RDWR O_CREAT O_TRUNC __O_TMPFILE (not os.O_TMPFILE: it holds O_DIRECTORY too)
_WRITE_FLAGS = 0o1 | 0o2 | 0o100 | 0o1000 | 0o20000000
_PR_SET_PDEATHSIG = 1
_IOCTL_ALLOWED = (0x5401, 0x5451, 0x5450, 0x5421, 0x541B)  # TCGETS FIOCLEX FIONCLEX FIONBIO FIONREAD: no other
# F_SETOWN F_SETOWN_EX F_SETSIG (a signal to any process) F_SETLEASE; the lock commands F_SETLK F_SETLKW and
# F_OFD_SETLK F_OFD_SETLKW (fcntl's 37 and 38, not the call numbers 37 and 38 above)
_FCNTL_REFUSED = (8, 15, 10, 1024, 6, 7, 37, 38)
# Landlock ABI 1: write a file, remove a file or folder, make a file, folder, link, device, socket or pipe.
_LANDLOCK_WRITES = 0x2 | 0x10 | 0x20 | 0x40 | 0x80 | 0x100 | 0x200 | 0x400 | 0x800 | 0x1000
_LD, _JEQ, _JGE, _JSET, _RET = 0x20, 0x15, 0x35, 0x45, 0x06
_KILL, _ALLOW, _ERRNO = 0x80000000, 0x7FFF0000, 0x00050000
_REFUSE = _ERRNO | REFUSED_ERRNO


class RenderRefused(ValueError):
    """No PDF; ``code`` is one of ``CODES`` or ``document_pdf_too_long``; ``reason`` is a word of ``UNAVAILABLE`` for
    ``document_pdf_unavailable``, else None."""

    def __init__(self, code: str, reason: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.reason = reason if code == "document_pdf_unavailable" and reason in UNAVAILABLE else None


def _on_argument(nr: int, arg: int, op: int, values: tuple[int, ...], matched: int, other: int) -> list:
    """For call `nr`: load argument `arg` (low word); `matched` if any test holds, else `other`. Ends in a return
    on both branches: the call number is no longer loaded after this block."""
    tests = [(op, len(values) - i, 0, value) for i, value in enumerate(values)]
    body = [(_LD, 0, 0, 16 + 8 * arg)] + tests + [(_RET, 0, 0, other), (_RET, 0, 0, matched)]
    return [(_JEQ, 0, len(body), nr)] + body


def _filter() -> list[tuple[int, int, int, int]]:
    prog = [(_LD, 0, 0, 4), (_JEQ, 1, 0, _AUDIT_ARCH_X86_64), (_RET, 0, 0, _KILL),  # architecture field
            (_LD, 0, 0, 0), (_JGE, 0, 1, _X32_BIT), (_RET, 0, 0, _KILL)]  # call number; x32 range
    for nr in _REFUSED:
        prog += [(_JEQ, 0, 1, nr), (_RET, 0, 0, _REFUSE)]
    prog += [(_JEQ, 0, 1, _CLONE3), (_RET, 0, 0, _ERRNO | 38)]  # ENOSYS: the C library falls back to clone
    prog += _on_argument(_CLONE, 0, _JSET, (_CLONE_THREAD,), _ALLOW, _REFUSE)  # a thread, not a process
    prog += _on_argument(_OPEN, 1, _JSET, (_WRITE_FLAGS,), _REFUSE, _ALLOW)  # open to read only
    prog += _on_argument(_OPENAT, 2, _JSET, (_WRITE_FLAGS,), _REFUSE, _ALLOW)
    prog += _on_argument(_PRLIMIT64, 0, _JEQ, (0,), _ALLOW, _REFUSE)  # its own limits only (pid 0)
    prog += _on_argument(_PRCTL, 0, _JEQ, (_PR_SET_PDEATHSIG,), _REFUSE, _ALLOW)  # the parent-death kill stays
    prog += _on_argument(_IOCTL, 1, _JEQ, _IOCTL_ALLOWED, _ALLOW, _REFUSE)  # an allow-list: no inode or tty change
    prog += _on_argument(_FCNTL, 1, _JEQ, _FCNTL_REFUSED, _REFUSE, _ALLOW)
    return prog + [(_RET, 0, 0, _ALLOW)]


class LockFailed(OSError):
    """A lock step failed; ``step`` is a word of ``UNAVAILABLE``."""

    def __init__(self, step: str) -> None:
        super().__init__(step)
        self.step = step


def lock_down(parent: int) -> None:
    """One thread only; no_new_privs, limits, the end with the parent, Landlock, then the seccomp filter, in this
    order; raises `LockFailed` naming the step if any step fails (the child then renders nothing)."""
    step = "processor"
    try:
        if os.uname().machine != "x86_64":
            raise OSError("the render filter supports x86-64 only")
        step = "threads"
        if os.listdir("/proc/self/task") != [str(os.getpid())]:  # Landlock binds only the calling thread
            raise OSError("the child has more than one thread")
        step = "no_new_privs"
        libc = ctypes.CDLL(None, use_errno=True)
        libc.syscall.restype = ctypes.c_long
        if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
            raise OSError(ctypes.get_errno(), "no_new_privs")
        step = "limits"
        for limit, value in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0),
                             (resource.RLIMIT_NOFILE, OPEN_FILES), (resource.RLIMIT_AS, ADDRESS_SPACE)):
            resource.setrlimit(limit, (value, value))
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1))  # SIGXCPU first, then SIGKILL
        step = "alarm"
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)  # a file write fails instead of killing the child
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        signal.alarm(WALL_SECONDS)  # its own wall limit, also when the parent is gone; the filter keeps it set
        step = "parent_death"
        # The kill comes when the thread that started the child ends; that request thread waits for the child.
        if libc.prctl(_PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "parent death signal")
        step = "parent_gone"
        if os.getppid() != parent:  # the parent ended before the signal was set
            raise OSError("the parent is gone")
        step = "landlock"
        _landlock(libc)
        step = "seccomp"
        _seccomp(libc)
    except Exception:
        raise LockFailed(step) from None


def _landlock(libc) -> None:
    """A Landlock domain with every ABI 1 write right handled and no rule: no file may be written, made or
    removed anywhere, and the kernel refuses this process any ptrace-type access to a process outside the domain
    (its parent's /proc environ and memory, the other web workers'). A kernel without Landlock raises."""
    attr = ctypes.c_uint64(_LANDLOCK_WRITES)
    ruleset = libc.syscall(444, ctypes.byref(attr), ctypes.sizeof(attr), 0)  # landlock_create_ruleset
    if ruleset < 0:
        raise OSError(ctypes.get_errno(), "landlock")
    try:
        if libc.syscall(446, ruleset, 0) != 0:  # landlock_restrict_self
            raise OSError(ctypes.get_errno(), "landlock")
    finally:
        os.close(ruleset)


def _seccomp(libc) -> None:
    """Load `_filter()`; with the TSYNC flag it binds every thread, or the call fails and nothing is loaded."""

    class Prog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    code = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *ins) for ins in _filter()))
    prog = Prog(len(_filter()), ctypes.addressof(code))
    # seccomp(SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_TSYNC, &prog)
    if libc.syscall(317, 1, 1, ctypes.byref(prog)) != 0:
        raise OSError(ctypes.get_errno(), "seccomp")


def render_here(document_html: str) -> tuple[bytes, int | None]:
    """The WeasyPrint call itself: A4 from the page rule, `data:` URLs only, no producer name; pages or None."""
    try:
        import weasyprint  # type: ignore[import-not-found]
        from weasyprint.urls import FatalURLFetchingError, URLFetcher  # type: ignore[import-not-found]
    except ImportError:
        raise RenderRefused("document_pdf_unavailable", "no_library") from None
    fetcher = URLFetcher(allowed_protocols={"data"}, allow_redirects=False, fail_on_errors=True)
    pages: list[int] = []

    def finish(document, pdf) -> None:
        pdf.info.pop("Producer", None)  # the PDF's metadata keeps the page title only
        pages.append(len(getattr(document, "pages", None) or ()))

    try:
        pdf = weasyprint.HTML(string=document_html, base_url=None, url_fetcher=fetcher).write_pdf(finisher=finish)
    except FatalURLFetchingError:  # a BaseException in WeasyPrint
        raise RenderRefused("document_pdf_fetch_refused") from None
    if not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-"):
        raise RenderRefused("document_pdf_failed")
    return pdf, (pages[0] if pages else None)


def _child(status_fd: int, parent: int) -> int:
    try:
        lock_down(parent)
    except LockFailed as exc:  # another processor, a lock that did not load, or the parent gone: nothing is read
        os.write(status_fd, b"code:document_pdf_unavailable:" + exc.step.encode("ascii"))
        return 0
    try:
        html = sys.stdin.buffer.read().decode("utf-8")
        pdf, pages = render_here(html)
        if type(pages) is not int or pages < 1:
            raise RenderRefused("document_pdf_failed")
    except RenderRefused as exc:
        status = "code:" + exc.code + (":" + exc.reason if exc.reason else "")
    except MemoryError:
        status = "code:document_render_limit"
    except Exception:
        status = "code:document_pdf_failed"
    else:
        sys.stdout.buffer.write(pdf)
        sys.stdout.buffer.flush()
        status = f"pages:{pages}"
    os.write(status_fd, status.encode("ascii"))
    return 0


def _exited(pid: int) -> bool:
    """The child has ended; it stays a zombie (not reaped), so its process group id cannot be reused yet."""
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None


def _exchange(proc: subprocess.Popen, data: bytes, status_r: int, deadline: float) -> tuple[bytes, bytes, str]:
    """Write the HTML, read the PDF and the status, until both end; "" or "limit" or "too_long"."""
    out, status, sent = bytearray(), bytearray(), 0
    with selectors.DefaultSelector() as sel:
        os.set_blocking(proc.stdin.fileno(), False)
        sel.register(proc.stdin, selectors.EVENT_WRITE)
        sel.register(proc.stdout, selectors.EVENT_READ)
        sel.register(status_r, selectors.EVENT_READ)
        while sel.get_map():
            left = deadline - time.monotonic()
            if left <= 0:
                return out, status, "limit"
            for key, _ in sel.select(left):
                if key.fileobj is proc.stdin:
                    try:
                        sent += os.write(key.fd, data[sent:sent + 65536])
                    except BrokenPipeError:
                        sent = len(data)
                    if sent >= len(data):
                        sel.unregister(proc.stdin)
                        proc.stdin.close()
                    continue
                sink, cap = (out, MAX_PDF_BYTES) if key.fileobj is proc.stdout else (status, 64)
                chunk = os.read(key.fd, min(65536, cap + 1 - len(sink)))
                sink += chunk
                if len(out) > MAX_PDF_BYTES:  # at most the cap plus one byte is ever read
                    return out, status, "too_long"
                if not chunk or len(sink) > cap:
                    sel.unregister(key.fileobj)
    while not _exited(proc.pid):
        if time.monotonic() >= deadline:
            return out, status, "limit"
        time.sleep(0.01)
    return out, status, ""


def start(script: str, status_w: int) -> subprocess.Popen:
    """Exec (never fork) `script` in a new session: empty environment, cwd `/`, only its pipes and `status_w`; the
    last argument is this process's id, so the child can tell that its parent-death signal was set in time."""
    return subprocess.Popen([sys.executable, "-I", "-B", script, str(status_w), str(os.getpid())],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={}, cwd="/",
                            close_fds=True, pass_fds=(status_w,), start_new_session=True)


def render_pdf(document_html: str) -> tuple[bytes, int]:
    """The PDF and its page count from a spawned child; raises `RenderRefused` (a child code or `document_pdf_too_long`)."""
    data = document_html.encode("utf-8")
    deadline = time.monotonic() + WALL_SECONDS
    status_r, status_w = os.pipe()
    try:
        proc = start(_CHILD, status_w)
    except BaseException:
        os.close(status_r)
        raise
    finally:
        os.close(status_w)
    try:
        out, status, stopped = _exchange(proc, data, status_r, deadline)
    finally:  # every path, an exception in the parent included
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # the whole group, before the leader is reaped
        except ProcessLookupError:
            pass
        proc.wait()
        for pipe in (proc.stdin, proc.stdout):
            if not pipe.closed:
                pipe.close()
        os.close(status_r)
    if stopped == "too_long":
        raise RenderRefused("document_pdf_too_long")
    if stopped == "limit" or proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL, -signal.SIGALRM):
        # the parent's wall limit; the CPU limit (soft, then hard); the child's own wall limit
        raise RenderRefused("document_render_limit")
    found = _STATUS.fullmatch(status.decode("ascii", "replace"))
    if proc.returncode != 0 or not found:
        raise RenderRefused("document_pdf_failed")
    if found.group(2):
        raise RenderRefused(found.group(2))
    if found.group(3):
        raise RenderRefused("document_pdf_unavailable", found.group(3))
    if not out.startswith(b"%PDF-"):
        raise RenderRefused("document_pdf_failed")
    return bytes(out), int(found.group(1))


if __name__ == "__main__":
    sys.exit(_child(int(sys.argv[1]), int(sys.argv[2])))
