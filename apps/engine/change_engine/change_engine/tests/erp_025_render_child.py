"""Test only (ERP-025 slice 7c): a stand-in child for `print_formats/render_worker.py`, started the same way.

`test_erp_025_render_worker` starts this script through `render_worker.start` (or `render_pdf` with `_CHILD` pointed
here). The first line of stdin names what to do: probe the real `lock_down` from inside the child, or behave like a
broken child so the parent's limits can be seen. It loads the worker by path, as the real child runs it.
The call numbers below are x86-64's, from the kernel's asm/unistd_64.h, written out here on purpose: they do not come
from the worker's own table.
"""
from __future__ import annotations

import ctypes
import importlib.util
import json
import mmap
import os
import resource
import signal
import struct
import sys
import threading
import time
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "render_worker", os.path.join(_HERE, os.pardir, "print_formats", "render_worker.py"))
w = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w)

# Called with all-zero arguments (clone with SIGCHLD only): refused before they run, or harmless if not.
CALLS = {"socket": 41, "socketpair": 53, "connect": 42, "bind": 49, "listen": 50, "accept": 43, "accept4": 288,
         "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427, "execve": 59, "execveat": 322,
         "fork": 57, "clone_process": 56, "setsid": 112, "setpgid": 109, "ptrace": 101, "process_vm_readv": 310,
         "process_vm_writev": 311, "pidfd_getfd": 438, "clone3": 435,
         "creat": 85, "openat2": 437, "open_by_handle_at": 304, "truncate": 76, "ftruncate": 77, "fallocate": 285,
         "rename": 82, "renameat": 264, "renameat2": 316, "link": 86, "linkat": 265, "symlink": 88,
         "symlinkat": 266, "unlink": 87, "unlinkat": 263, "mkdir": 83, "mkdirat": 258, "rmdir": 84, "mknod": 133,
         "mknodat": 259, "chmod": 90, "fchmod": 91, "fchmodat": 268, "fchmodat2": 452, "chown": 92, "fchown": 93,
         "lchown": 94, "fchownat": 260, "utime": 132, "utimes": 235, "futimesat": 261, "utimensat": 280,
         "file_setattr": 469, "setxattr": 188, "lsetxattr": 189, "fsetxattr": 190, "removexattr": 197,
         "lremovexattr": 198, "fremovexattr": 199, "setxattrat": 463, "removexattrat": 466,
         "unshare": 272, "setns": 308, "mount": 165, "umount2": 166, "pivot_root": 155, "chroot": 161,
         "open_tree": 428, "move_mount": 429, "fsopen": 430, "fsconfig": 431, "fsmount": 432, "fspick": 433,
         "mount_setattr": 442, "open_tree_attr": 467, "bpf": 321, "userfaultfd": 323, "perf_event_open": 298,
         "keyctl": 250, "add_key": 248, "request_key": 249, "kill": 62, "tkill": 200, "tgkill": 234,
         "rt_sigqueueinfo": 129, "rt_tgsigqueueinfo": 297, "pidfd_send_signal": 424, "setpriority": 141,
         "sched_setaffinity": 203, "sched_setscheduler": 144, "sched_setparam": 142, "sched_setattr": 314,
         "ioprio_set": 251,
         # its own alarm: alarm(0) and setitimer(ITIMER_REAL, NULL) would clear it; the test then reads it
         "alarm": 37, "setitimer": 38, "timer_settime": 223, "timer_delete": 226}
# Called with -1 first: a System V control call with 0 first and command 0 would remove object 0 if it ran.
IPC_CALLS = {"shmget": 29, "shmat": 30, "shmctl": 31, "semget": 64, "semop": 65, "semctl": 66, "semtimedop": 220,
             "msgget": 68, "msgsnd": 69, "msgrcv": 70, "msgctl": 71, "mq_open": 240, "mq_unlink": 241,
             "mq_timedsend": 242, "mq_timedreceive": 243, "mq_notify": 244, "mq_getsetattr": 245}
LIMITS = ("RLIMIT_CORE", "RLIMIT_FSIZE", "RLIMIT_NOFILE", "RLIMIT_AS", "RLIMIT_CPU")
O_WRONLY, O_RDWR, O_CREAT, O_TRUNC, O_TMPFILE_BIT = 0o1, 0o2, 0o100, 0o1000, 0o20000000
PID = os.getpid()
PARENT = int(sys.argv[2])
libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long


def _call(name: str) -> int:
    ctypes.set_errno(0)
    args = (17, 0, 0, 0, 0) if name == "clone_process" else (0, 0, 0, 0, 0)  # clone(SIGCHLD): a new process
    result = libc.syscall(CALLS[name], *args)
    if result == 0 and name in ("fork", "clone_process") and os.getpid() != PID:
        os._exit(0)  # the new process of a call that was not refused
    return ctypes.get_errno() if result == -1 else 0


def _raw(number: int, *args) -> int:
    """A call by number with real arguments: 0 or the error number (a returned descriptor is closed)."""
    ctypes.set_errno(0)
    result = libc.syscall(number, *args)
    if result == -1:
        return ctypes.get_errno()
    if number in (2, 257) and result >= 0:
        os.close(result)
    return 0


def _try(attempt) -> int:
    try:
        attempt()
        return 0
    except OSError as exc:
        return exc.errno


def file_probes(where: str) -> dict:
    """Every way to change a file, against what the test made in `where`: the file `victim`, the folder `folder`."""
    v = os.path.join(where, "victim").encode()
    fd = os.open(v, os.O_RDONLY)
    flags = ctypes.c_int(0)
    found = {
        "open_write": _raw(2, v, O_WRONLY), "open_read_write": _raw(2, v, O_RDWR),
        "open_create": _raw(2, os.path.join(where, "new").encode(), O_CREAT, 0o600),
        "open_truncate": _raw(2, v, O_TRUNC),  # read-only plus O_TRUNC still empties a file
        "open_tmpfile": _raw(2, where.encode(), O_TMPFILE_BIT | 0o200000 | O_RDWR, 0o600),
        "openat_write": _raw(257, -100, v, O_WRONLY), "openat_truncate": _raw(257, -100, v, O_TRUNC),
        "openat_create": _raw(257, -100, os.path.join(where, "new").encode(), O_CREAT, 0o600),
        "open_read": _raw(2, v, 0), "openat_read": _raw(257, -100, v, 0),
        "list_folder": _try(lambda: os.listdir(where)),
        "file_write": _try(lambda: open(os.path.join(where, "written"), "wb", buffering=0).write(b"x")),
        "os_rename": _try(lambda: os.rename(v, os.path.join(where, "renamed"))),
        "os_unlink": _try(lambda: os.unlink(v)),
        "os_rmdir": _try(lambda: os.rmdir(os.path.join(where, "folder"))),
        "os_mkdir": _try(lambda: os.mkdir(os.path.join(where, "made"))),
        "os_symlink": _try(lambda: os.symlink(v, os.path.join(where, "sym"))),
        "os_link": _try(lambda: os.link(v, os.path.join(where, "hard"))),
        "mkfifo": _try(lambda: os.mkfifo(os.path.join(where, "fifo"))),
        "os_chmod": _try(lambda: os.chmod(v, 0o777)), "os_fchmod": _try(lambda: os.fchmod(fd, 0o777)),
        "os_chown": _try(lambda: os.chown(v, os.getuid(), os.getgid())),
        "os_fchown": _try(lambda: os.fchown(fd, os.getuid(), os.getgid())),
        "os_utime": _try(lambda: os.utime(v, (0, 0))), "truncate_path": _try(lambda: os.truncate(v, 1)),
        "os_setxattr": _try(lambda: os.setxattr(v, "user.x", b"1")),
        "os_removexattr": _try(lambda: os.removexattr(v, "user.x")),
        "set_inode_flags": _raw(16, fd, 0x40086602, ctypes.byref(flags)),  # FS_IOC_SETFLAGS on a read-only fd
        "map_write": _try(lambda: mmap.mmap(fd, 1, mmap.MAP_SHARED, mmap.PROT_WRITE)),
    }
    os.close(fd)
    return found


def reach_probes(sibling: int) -> dict:
    """Read the parent's and a same-user sibling's environment, memory and maps through /proc."""
    found = {}
    for who, pid in (("parent", PARENT), ("sibling", sibling)):
        found[who + "_environ"] = _try(lambda: open(f"/proc/{pid}/environ", "rb").read(1))
        found[who + "_mem"] = _try(lambda: open(f"/proc/{pid}/mem", "rb").close())
        found[who + "_maps"] = _try(lambda: open(f"/proc/{pid}/maps", "rb").read(1))
    return found


def signal_probes(sibling: int, where: str) -> dict:
    """Signals, limits and leases on other processes. If F_SETOWN and F_SETSIG were not refused, the byte written
    below would make the kernel send SIGKILL to the sibling (the test checks that it is still alive)."""
    found = {}
    r, s = os.pipe()
    found["fcntl_setown"] = _raw(72, r, 8, sibling)  # F_SETOWN
    found["fcntl_setown_ex"] = _raw(72, r, 15, ctypes.byref((ctypes.c_int * 2)(1, sibling)))  # F_SETOWN_EX, F_OWNER_PID
    found["fcntl_setsig"] = _raw(72, r, 10, signal.SIGKILL)  # F_SETSIG
    found["fcntl_async"] = _raw(72, r, 4, os.O_ASYNC | os.O_RDONLY)  # F_SETFL: allowed, harmless without an owner
    os.write(s, b"x")
    count = ctypes.c_int(0)
    found["ioctl_fionread"] = _raw(16, r, 0x541B, ctypes.byref(count))  # an allowed request still works
    os.close(r)
    os.close(s)
    fd = os.open(os.path.join(where, "victim"), os.O_RDONLY)
    found["fcntl_setlease"] = _raw(72, fd, 1024, 0)  # F_SETLEASE, F_RDLCK
    # Locks on a file it can only read (an exclusive flock blocks every other process of the file until released).
    found["flock_exclusive"] = _raw(73, fd, 2 | 4)  # LOCK_EX | LOCK_NB
    lock = struct.pack("hhqqi4x", 0, 0, 0, 0, 0)  # struct flock: F_RDLCK, SEEK_SET, whole file, l_pid 0
    for name, command in (("fcntl_setlk", 6), ("fcntl_setlkw", 7), ("fcntl_ofd_setlk", 37), ("fcntl_ofd_setlkw", 38)):
        found[name] = _raw(72, fd, command, lock)
    found["ioctl_setversion"] = _raw(16, fd, 0x40087602, ctypes.byref(count))  # FS_IOC_SETVERSION
    os.close(fd)
    found.update({name: _raw(number, -1, 0, 0, 0, 0) for name, number in IPC_CALLS.items()})
    found["kill_parent"] = _raw(62, PARENT, 0)
    found["prlimit_parent"] = _raw(302, PARENT, 7, 0, ctypes.byref((ctypes.c_uint64 * 2)()))
    found["prlimit_own"] = _raw(302, 0, 7, 0, ctypes.byref((ctypes.c_uint64 * 2)()))
    found["drop_parent_death_signal"] = _raw(157, 1, 0, 0, 0, 0)
    got = ctypes.c_int(0)
    libc.prctl(2, ctypes.byref(got), 0, 0, 0)  # PR_GET_PDEATHSIG
    found["parent_death_signal"] = got.value
    found["alarm_left"] = signal.getitimer(signal.ITIMER_REAL)[0]
    return found


def probe(where: str, sibling: int) -> dict:
    w.lock_down(PARENT)
    found = {name: _call(name) for name in CALLS}
    found["socket_module"] = _try(lambda: __import__("socket").socket())
    found["os_execv"] = _try(lambda: os.execv(sys.executable, [sys.executable, "-c", "0"]))
    found.update(file_probes(where))
    found.update(reach_probes(sibling))
    found.update(signal_probes(sibling, where))
    thread = threading.Thread(target=lambda: None)
    thread.start()
    thread.join()
    found["thread"] = "started"
    status = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
    found.update(no_new_privs=status["NoNewPrivs"].strip(), seccomp=status["Seccomp"].strip(),
                 env=dict(os.environ), cwd=os.getcwd(), fds=_fds(), list_root=_try(lambda: os.listdir("/")),
                 limits={name: list(resource.getrlimit(getattr(resource, name))) for name in LIMITS})
    return found


def landlock_only(where: str, sibling: int) -> dict:
    """Landlock alone (no seccomp filter): the writes it covers and the processes outside its domain."""
    if libc.prctl(38, 1, 0, 0, 0) != 0:
        raise OSError("no_new_privs")
    w._landlock(libc)
    found = file_probes(where)
    found.update(reach_probes(sibling))
    return found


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


def main() -> int:
    status_fd = int(sys.argv[1])
    mode, _, arg = sys.stdin.buffer.readline().decode().strip().partition(" ")
    if mode in ("probe", "landlock_only"):  # the real lock_down (or its Landlock step), unpatched
        where, sibling = arg.split(" ")
        found = probe(where, int(sibling)) if mode == "probe" else landlock_only(where, int(sibling))
        sys.stdout.write(json.dumps(found))
        return 0
    if mode == "unlocked_mem":  # no lock: can this child open its parent's memory at all here?
        sys.stdout.write(json.dumps({"parent_mem": _try(lambda: open(f"/proc/{PARENT}/mem", "rb").close())}))
        return 0
    if mode == "vfork":
        w.lock_down(PARENT)
        found = _raw(58)
        if os.getpid() != PID:  # a vfork that was not refused: the new process ends at once
            os._exit(0)
        sys.stdout.write(json.dumps({"vfork": found}))
        return 0
    if mode == "seccomp_other_thread":  # the filter, loaded while a second thread runs, binds that thread too
        go, done, found = threading.Event(), threading.Event(), {}

        def other():
            go.wait()
            found["socket"] = _try(lambda: __import__("socket").socket().close())
            done.set()

        threading.Thread(target=other).start()
        if libc.prctl(38, 1, 0, 0, 0) != 0:
            raise OSError("no_new_privs")
        w._seccomp(libc)
        go.set()
        done.wait()
        sys.stdout.write(json.dumps(found))
        return 0
    if mode == "sleep_locked":  # locked, tells the status pipe, then waits to be ended from outside
        w.lock_down(PARENT)
        os.write(status_fd, b"locked")
        time.sleep(60)
        return 0
    if mode == "alarm":  # the child's own wall limit at 1 s, then a render that never ends
        w.WALL_SECONDS = 1
        w.lock_down(PARENT)
        time.sleep(60)
        return 0
    if mode == "abort":  # a native abort ends the child even though it may not signal itself
        w.lock_down(PARENT)
        os.abort()
    if mode in ("x32", "int80"):
        w.lock_down(PARENT)
        if mode == "x32":
            libc.syscall(0x40000000 + 39)  # getpid through the x32 range
        else:
            _int80()
        sys.stdout.write("survived")
        return 0
    if mode in ("stub_ok", "foreign", "no_filter", "no_landlock", "no_landlock_restrict", "thread", "memory"):
        w.render_here = lambda html: (b"%PDF-1.7 stub", 1)  # the real `_child` around a render that would succeed
        if mode == "foreign":
            w.os.uname = lambda: os.uname_result(("Linux", "h", "r", "v", "aarch64"))
        if mode in ("no_filter", "no_landlock", "no_landlock_restrict"):
            real = ctypes.CDLL(None, use_errno=True)
            missing = {"no_filter": 317, "no_landlock": 444, "no_landlock_restrict": 446}[mode]

            class Missing:
                def __getattr__(self, name):
                    return getattr(real, name)

                @staticmethod
                def syscall(number, *args):
                    return -1 if number == missing else real.syscall(number, *args)

            names = {k: getattr(ctypes, k) for k in dir(ctypes) if not k.startswith("__")}
            w.ctypes = types.SimpleNamespace(**{**names, "CDLL": lambda *a, **k: Missing()})
        if mode == "thread":
            threading.Thread(target=time.sleep, args=(5,), daemon=True).start()
        if mode == "memory":
            w.render_here = lambda html: (bytearray(1 << 30), 1)
        return w._child(status_fd, PARENT)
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
