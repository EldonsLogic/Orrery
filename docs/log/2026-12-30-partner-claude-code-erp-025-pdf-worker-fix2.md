# Session log: erp-025-pdf-worker-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5.5, effort high as configured (advisor, two calls)
Plan IDs: ERP-025

## Summary
Fix round 2 of 2 (the last) on the ERP-025 slice 7c part 1 PR (the receipt PDF made in a locked-down child process). It closes the fix-check's three new points (N1 the child could clear its own alarm, N2 it could take an exclusive file lock, N3 threads were not named) and its wording Low (the "only writable descriptors" sentence). Each point was shown by a run at the old head first.

## Correction to the PR card of this slice
The PR card said the child could take "a shared lock on a file it can read". It could take an exclusive one: at the old head, `flock(LOCK_EX|LOCK_NB)` on a read-only descriptor returned 0 under the lock and another process then got EAGAIN. fcntl's lock commands worked too, and `alarm(0)` and `setitimer` cleared the child's own alarm (0 s left). All are refused now.

## Files touched
- apps/engine/change_engine/change_engine/print_formats/render_worker.py: the filter also refuses flock, alarm, setitimer, timer_settime and timer_delete, and fcntl's F_SETLK, F_SETLKW, F_OFD_SETLK and F_OFD_SETLKW. The docstring now says exactly which descriptors the child holds (its pipes and /dev/null; a memory file from memfd_create holds no data), that a taken-over child can still block its alarm signal (so ignoring or catching it is not refused either) and ignore SIGXCPU, and what ends it then, and that it may start threads up to the container's process limit.
- apps/engine/change_engine/change_engine/tests/erp_025_render_child.py and test_erp_025_render_worker.py: probes for each refused lock command (real arguments, on a file it can read), for alarm(0), setitimer, timer_settime and timer_delete, run before the alarm left is read; one new test.

## Measurements (engine image, scratch containers, no site)
- Before the change, traced with every thread followed: a receipt and statements of 4 and 41 entries from the test data, put through the real renderer, make no flock, no fcntl lock call, no alarm, setitimer or timer call after the lock. With the new filter all three render the same bytes as at the old head (sha256 equal, 1, 1 and 3 pages, about 4 to 4.6 s both).
- Threads: a render starts threads (61 and 85 started under the trace, at most 3 alive at once without it). With new threads refused (answer 131 or EAGAIN) all three renders fail. Threads stay allowed.

## Decisions
- No limit per user on processes or threads in code: it would count every other worker of the same user. Hosting sets the container's process limit and memory for 4 renders at 768 MB each.
- Ignoring or catching the alarm signal is not refused (a filter could read the signal number of rt_sigaction): the signal mask lives in the child's memory, which a filter cannot read, so blocking stays possible whatever else is refused, and a refusal there would add nothing.
- No limit or filter rule is looser than before.

## Tests
- Offline: render worker 33 OK (2 real renders skip without WeasyPrint); hook, method, reader and worker files 170 OK.
- Engine image: render worker 33 OK, including the 2 real renders.
- 9 changes to copies of the worker, one guard taken out at a time: 9 red.

## Tokens or cost
Unknown.

## Next step
The coordinator posts the fixes. Hosting must provide Landlock, the runtime's seccomp profile, x86-64, a container process limit and memory for 4 renders before the route is switched on.
