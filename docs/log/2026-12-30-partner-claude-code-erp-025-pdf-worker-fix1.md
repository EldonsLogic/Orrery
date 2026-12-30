# Session log: erp-025-pdf-worker-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5.5, effort high as configured (advisor, two calls)
Plan IDs: ERP-025

## Summary
Fix round 1 of 2 on the ERP-025 slice 7c part 1 PR (the receipt PDF made in a locked-down child process). It closes the first read's High, three Mediums and five Lows, and the Low of Eldon's side on the slice 7b part 2 PR (engine words searched only in the raw PDF bytes). Each finding was reproduced by a run before the code changed, on this host and in the engine image.

## Correction to the earlier log of this slice
The log `2026-12-30-partner-claude-code-erp-025-render-worker.md` says the child has "no file writes". That was false at that head: with the lock loaded, the child could empty a file (open with O_TRUNC), change it through a shared map, and rename, remove, make, link and chmod files of the web user, in the engine image too. It could also read the web worker's environment (the internal token) through /proc, and, found during this round, make the kernel send any signal to another process of the same user through fcntl (F_SETOWN with F_SETSIG; a sibling was killed in the test). All are closed now (below).

## Files touched
- apps/engine/change_engine/change_engine/print_formats/render_worker.py: a Landlock domain (every first-version write right, no rule) before the seccomp filter; the filter also refuses every write-mode open and openat, creat, openat2, open_by_handle_at, the truncate, fallocate, rename, link, symlink, unlink, mkdir, rmdir and mknod calls, the chmod, chown, utime, extended-attribute and inode-flag calls, unshare, setns, the mount calls, chroot, bpf, userfaultfd, perf_event_open, the key calls, every signal call and fcntl's F_SETOWN, F_SETOWN_EX, F_SETSIG and F_SETLEASE, prlimit64 on another process, the priority and scheduling calls, and System V and POSIX shared memory, semaphores and message queues; ioctl is an allow-list of five terminal and descriptor requests; the child locks only with one thread, sets a parent-death kill (and refuses if its parent is already gone) and its own 20 s alarm; the parent maps the alarm to `document_render_limit`. The docstring now says what is and is not covered.
- apps/engine/change_engine/change_engine/api/act_as_hook.py: a comment that the read after the slot has no time limit of its own; part 2 bounds the statement read (the first read's Low 7).
- apps/engine/change_engine/change_engine/tests/erp_025_render_child.py and test_erp_025_render_worker.py: a probe for each way in (files, other processes with Yama's rule lifted, signals including fcntl's, limits, leases, shared memory and queues), a Landlock-only probe, live probes for vfork, the filter on a second thread, the one-thread rule, a missing Landlock, a wrong parent, the parent-death kill, the child's alarm and a native abort.
- apps/engine/change_engine/change_engine/tests/test_erp_025_document_reader_real_bench.py: an engine-word check over the PDF's extracted text, every decoded stream and object, and the properties, in ASCII and UTF-16BE; used for the receipt and the long statements; a new test plants a word in a Flate stream and in a UTF-16 title and shows that the raw search misses it and the check finds it.

## Decisions
- Landlock and the parent: making the web worker not dumpable was rejected. The internal token is in the container's environment, so PID 1, the master and every sibling web worker hold it too; only a lock on the child closes them all. Landlock refuses ptrace-type access to every process outside its domain, so no check of the kernel's ptrace setting is needed.
- Landlock's first-version rights only, so no version check. The rest (chmod and similar) is the filter's.
- A memory kill by a crash signal stays `other`: mapping a crash to the limit code would hide a real crash or an exploit.
- Every proposed value is kept (20 s, 20 s, 768 MB, 8 MiB, 2, 4, 40 s, 500). No limit or filter rule is looser than before.

## Tests
- Offline: render worker 32 OK (2 real renders skip without WeasyPrint), hook 54, method 22, reader 61: 169 OK.
- Engine image, no site, scratch containers started with an init process (without one the existing grandchild test fails because nothing reaps it): render worker 32 OK, including the 2 real renders; a real Arabic receipt renders in about 4 s with the new lock, text checked; the engine-word check finds nothing in a real receipt or a 41-entry statement and finds both planted words; the bodies of the real-engine test_08 and test_12 pass with an offline receipt in place of the site's.
- 138 changes to copies of the worker, one at a time (each refused call number, each argument rule and each refused fcntl command, each Landlock right group, the one-thread rule, the parent-death kill, the parent check, the alarm and its mapping, the TSYNC flag, the Landlock error checks): 137 red. The one green is the first of two Landlock error checks: without it the second still refuses, as the kernel refuses a bad descriptor.
- Not run: the real-engine document class with a site (left to the real-bench job).

## Tokens or cost
Unknown.

## Next step
A different model checks the fixes (round 2 of 2). Hosting must provide Landlock, the runtime's seccomp profile and x86-64 before the route is switched on.
