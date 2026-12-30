"""Test only (ERP-025 slice 7c): a stand-in child for `print_formats/render_worker.py`, started the same way.

`test_erp_025_render_worker` starts this script through `render_worker.start` (or `render_pdf` with `_CHILD` pointed
here). The first line of stdin names what to do: probe the real `lock_down` from inside the child, or behave like a
broken child so the parent's limits can be seen. It loads the worker by path, as the real child runs it.
The call numbers below are x86-64's, written out here on purpose: they do not come from the worker's own table.
"""
from __future__ import annotations

import ctypes
import importlib.util
import json
import mmap
import os
import resource
import signal
import sys
import threading
import time
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "render_worker", os.path.join(_HERE, os.pardir, "print_formats", "render_worker.py"))
w = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w)

CALLS = {"socket": 41, "socketpair": 53, "connect": 42, "bind": 49, "listen": 50, "accept": 43, "accept4": 288,
         "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427, "execve": 59, "execveat": 322,
         "fork": 57, "clone_process": 56, "setsid": 112, "setpgid": 109, "ptrace": 101, "process_vm_readv": 310,
         "process_vm_writev": 311, "pidfd_getfd": 438, "clone3": 435}
LIMITS = ("RLIMIT_CORE", "RLIMIT_FSIZE", "RLIMIT_NOFILE", "RLIMIT_AS", "RLIMIT_CPU")


def _call(libc, name: str) -> int:
    ctypes.set_errno(0)
    args = (17, 0, 0, 0, 0) if name == "clone_process" else (0, 0, 0, 0, 0)  # clone(SIGCHLD): a new process
    result = libc.syscall(CALLS[name], *args)
    if result == 0 and name in ("fork", "clone_process") and os.getpid() != PID:
        os._exit(0)  # the new process of a call that was not refused
    return ctypes.get_errno() if result == -1 else 0


def probe(where: str) -> dict:
    libc = ctypes.CDLL(None, use_errno=True)
    found = {name: _call(libc, name) for name in CALLS}
    for name, attempt in (("socket_module", lambda: __import__("socket").socket()),
                          ("os_execv", lambda: os.execv(sys.executable, [sys.executable, "-c", "0"])),
                          ("file_write", lambda: _write(where))):
        try:
            attempt()
            found[name] = 0
        except OSError as exc:
            found[name] = exc.errno
    thread = threading.Thread(target=lambda: None)
    thread.start()
    thread.join()
    found["thread"] = "started"
    status = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
    found.update(no_new_privs=status["NoNewPrivs"].strip(), seccomp=status["Seccomp"].strip(),
                 env=dict(os.environ), cwd=os.getcwd(), fds=_fds(),
                 limits={name: list(resource.getrlimit(getattr(resource, name))) for name in LIMITS})
    return found


def _write(where: str) -> None:
    with open(os.path.join(where, "written"), "wb", buffering=0) as handle:
        handle.write(b"x")


def _fds() -> list:
    found = []
    for fd in range(256):
        try:
            os.fstat(fd)
            found.append(fd)
        except OSError:
            pass
    return found


def _int80() -> None:
    page = mmap.mmap(-1, mmap.PAGESIZE, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
    page.write(b"\xb8\x14\x00\x00\x00\xcd\x80\xc3")  # mov eax, 20 (getpid, 32-bit table); int 0x80; ret
    ctypes.CFUNCTYPE(ctypes.c_int)(ctypes.addressof(ctypes.c_char.from_buffer(page)))()


PID = os.getpid()


def main() -> int:
    status_fd = int(sys.argv[1])
    mode, _, arg = sys.stdin.buffer.readline().decode().strip().partition(" ")
    if mode == "probe":  # the real lock_down, unpatched
        w.lock_down()
        sys.stdout.write(json.dumps(probe(arg)))
        return 0
    if mode in ("x32", "int80"):
        w.lock_down()
        if mode == "x32":
            ctypes.CDLL(None, use_errno=True).syscall(0x40000000 + 39)  # getpid through the x32 range
        else:
            _int80()
        sys.stdout.write("survived")
        return 0
    if mode in ("stub_ok", "foreign", "no_filter", "memory"):  # the real `_child` around a render that would succeed
        w.render_here = lambda html: (b"%PDF-1.7 stub", 1)
        if mode == "foreign":
            w.os.uname = lambda: os.uname_result(("Linux", "h", "r", "v", "aarch64"))
        if mode == "no_filter":
            real = ctypes.CDLL(None, use_errno=True)

            class NoSeccomp:
                def __getattr__(self, name):
                    return getattr(real, name)

                @staticmethod
                def syscall(number, *args):
                    return -1 if number == 317 else real.syscall(number, *args)

            names = {k: getattr(ctypes, k) for k in dir(ctypes) if not k.startswith("__")}
            w.ctypes = types.SimpleNamespace(**{**names, "CDLL": lambda *a, **k: NoSeccomp()})
        if mode == "memory":
            w.render_here = lambda html: (bytearray(1 << 30), 1)
        return w._child(status_fd)
    if mode == "flood":  # a "PDF" of exactly `arg` bytes and a good status
        size = int(arg)
        sys.stdout.buffer.write(b"%PDF-" + b"0" * (size - 5))
        sys.stdout.buffer.flush()
        os.write(status_fd, b"pages:1")
        return 0
    if mode == "status":
        sys.stdout.buffer.write(b"%PDF-1.7 x")
        sys.stdout.buffer.flush()
        os.write(status_fd, arg.encode())
        return 0
    if mode == "not_pdf":
        sys.stdout.buffer.write(b"<html>")
        os.write(status_fd, b"pages:1")
        return 0
    if mode == "exit_early":  # ends without reading the rest of stdin
        os._exit(3)
    if mode == "sleep":
        time.sleep(60)
    if mode in ("xcpu", "kill9"):
        os.kill(os.getpid(), signal.SIGXCPU if mode == "xcpu" else signal.SIGKILL)
    if mode == "grandchild":  # a grandchild keeps stdout open; it writes its pid to `arg`
        pid = os.fork()
        if pid == 0:
            time.sleep(60)
            os._exit(0)
        with open(arg, "w") as handle:
            handle.write(str(pid))
        sys.stdout.buffer.write(b"%PDF-1.7 x")
        sys.stdout.buffer.flush()
        os.write(status_fd, b"pages:1")
        return 0
    return 9


if __name__ == "__main__":
    sys.exit(main())
