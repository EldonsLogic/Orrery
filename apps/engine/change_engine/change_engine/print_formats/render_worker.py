"""ERP-025 slice 7c: the PDF is made in a spawned, locked-down child process (ADR-0145 3.2).

Parent (`render_pdf`, in the web worker): starts `sys.executable -I -B <this file> <status fd>` by exec, never fork,
with an empty environment, cwd `/`, a new session and process group, and no file descriptor but its three pipes and
the status pipe. It writes the HTML and reads the PDF under one wall limit, reads at most `MAX_PDF_BYTES` + 1 bytes,
then kills the child's whole process group before it reaps the child, in every path.

Child (this file run as a script; it imports nothing of the app package, only the standard library and WeasyPrint):
`lock_down` first sets no_new_privs, then the limits (no core file, no file writes, address space, CPU, few files),
then loads a seccomp filter through ctypes, and only then imports WeasyPrint and reads the HTML. The filter runs on
x86-64 only; on any other processor, or if the filter does not load, the child refuses and nothing is rendered.
The filter kills the process on a foreign architecture field (the 32-bit `int 0x80` path) and on the x32 call range,
and refuses, with `REFUSED_ERRNO`, every way to open or use a socket (socket, socketpair, connect, bind, listen,
accept, accept4, io_uring), new programs (execve, execveat), a new process (fork, vfork, clone without
CLONE_THREAD; clone3 answers ENOSYS so the C library falls back to clone), leaving the process group (setsid,
setpgid) and reaching into another process (ptrace, process_vm_readv, process_vm_writev, pidfd_getfd).
WeasyPrint and fontconfig need none of these: they read font files and write only to the pipes. With no HOME,
fontconfig finds no cache it may write and rescans the fonts (about 1.4 s, measured); its messages go nowhere.
Not covered: the child runs as the web worker's user and can read the files that user can read; the data-only URL
fetcher is what keeps the page from asking for them.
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
_STATUS = re.compile(r"pages:([1-9][0-9]{0,5})|code:(" + "|".join(CODES) + r")")

_AUDIT_ARCH_X86_64 = 0xC000003E
_X32_BIT = 0x40000000
_CLONE, _CLONE3, _CLONE_THREAD = 56, 435, 0x00010000
_REFUSED = (41, 53, 42, 49, 50, 43, 288,  # socket socketpair connect bind listen accept accept4
            425, 426, 427,  # io_uring_setup io_uring_enter io_uring_register
            59, 322, 57, 58, 112, 109,  # execve execveat fork vfork setsid setpgid
            101, 310, 311, 438)  # ptrace process_vm_readv process_vm_writev pidfd_getfd
_LD, _JEQ, _JGE, _JSET, _RET = 0x20, 0x15, 0x35, 0x45, 0x06
_KILL, _ALLOW, _ERRNO = 0x80000000, 0x7FFF0000, 0x00050000


class RenderRefused(ValueError):
    """No PDF; ``code`` is one of ``CODES`` or ``document_pdf_too_long``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _filter() -> list[tuple[int, int, int, int]]:
    prog = [(_LD, 0, 0, 4), (_JEQ, 1, 0, _AUDIT_ARCH_X86_64), (_RET, 0, 0, _KILL),  # architecture field
            (_LD, 0, 0, 0), (_JGE, 0, 1, _X32_BIT), (_RET, 0, 0, _KILL)]  # call number; x32 range
    for nr in _REFUSED:
        prog += [(_JEQ, 0, 1, nr), (_RET, 0, 0, _ERRNO | REFUSED_ERRNO)]
    prog += [(_JEQ, 0, 1, _CLONE3), (_RET, 0, 0, _ERRNO | 38),  # ENOSYS
             (_JEQ, 0, 4, _CLONE), (_LD, 0, 0, 16), (_JSET, 0, 1, _CLONE_THREAD),  # clone: flags, low word
             (_RET, 0, 0, _ALLOW), (_RET, 0, 0, _ERRNO | REFUSED_ERRNO), (_RET, 0, 0, _ALLOW)]
    return prog


def lock_down() -> None:
    """no_new_privs, limits, then the seccomp filter, in this order; raises if any step fails."""
    if os.uname().machine != "x86_64":
        raise OSError("the render filter supports x86-64 only")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        raise OSError(ctypes.get_errno(), "no_new_privs")
    for limit, value in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_NOFILE, OPEN_FILES),
                         (resource.RLIMIT_AS, ADDRESS_SPACE)):
        resource.setrlimit(limit, (value, value))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1))  # SIGXCPU first, then SIGKILL
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)  # a file write fails instead of killing the child

    class Prog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    code = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *ins) for ins in _filter()))
    prog = Prog(len(_filter()), ctypes.addressof(code))
    # seccomp(SECCOMP_SET_MODE_FILTER, SECCOMP_FILTER_FLAG_TSYNC, &prog): every thread, or nothing
    if libc.syscall(317, 1, 1, ctypes.byref(prog)) != 0:
        raise OSError(ctypes.get_errno(), "seccomp")


def render_here(document_html: str) -> tuple[bytes, int | None]:
    """The WeasyPrint call itself: A4 from the page rule, `data:` URLs only, no producer name; pages or None."""
    try:
        import weasyprint  # type: ignore[import-not-found]
        from weasyprint.urls import FatalURLFetchingError, URLFetcher  # type: ignore[import-not-found]
    except ImportError:
        raise RenderRefused("document_pdf_unavailable") from None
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


def _child(status_fd: int) -> int:
    try:
        lock_down()
    except Exception:  # another processor, or the filter did not load: nothing is read or rendered
        os.write(status_fd, b"code:document_pdf_unavailable")
        return 0
    try:
        html = sys.stdin.buffer.read().decode("utf-8")
        pdf, pages = render_here(html)
        if type(pages) is not int or pages < 1:
            raise RenderRefused("document_pdf_failed")
    except RenderRefused as exc:
        status = "code:" + exc.code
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
    """Exec (never fork) `script` in a new session: empty environment, cwd `/`, only its pipes and `status_w`."""
    return subprocess.Popen([sys.executable, "-I", "-B", script, str(status_w)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={}, cwd="/", close_fds=True,
                            pass_fds=(status_w,), start_new_session=True)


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
    if stopped == "limit" or proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL):  # wall, CPU soft or hard
        raise RenderRefused("document_render_limit")
    found = _STATUS.fullmatch(status.decode("ascii", "replace"))
    if proc.returncode != 0 or not found:
        raise RenderRefused("document_pdf_failed")
    if found.group(2):
        raise RenderRefused(found.group(2))
    if not out.startswith(b"%PDF-"):
        raise RenderRefused("document_pdf_failed")
    return bytes(out), int(found.group(1))


if __name__ == "__main__":
    sys.exit(_child(int(sys.argv[1])))
