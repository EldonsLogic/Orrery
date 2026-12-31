# Runbook: hosting conditions for the customer document PDF

Status: draft (ERP-025 slice 7c), not run yet: no production engine host exists, and every condition below is UNVERIFIED there
Owner: partner

## Purpose
A receipt or statement PDF is made in a separate, locked-down child process of the engine web worker (`apps/engine/change_engine/change_engine/print_formats/render_worker.py`), with at most 2 renders per company at once and, per engine host, 4 but never more than the processors the engine may use (`api/render_leases.py`, `host_slots`), as [ADR-0145](../decisions/ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md) section 3 asks. The lock and the slot caps hold only if the host meets the conditions below. This page is the one list of them. It adds to the switch-on list of ADR-0145 section 5: the route also stays off until every condition below is recorded as met on each engine host. No pull request or other page repeats the list.

## Preconditions
- Access to the engine host's settings: kernel, container runtime, container limits, the cache Redis settings and the hostnames.
- The route is off. Nothing here switches it on; switch-on follows ADR-0145 section 5 and the conditions on this page.

## Conditions (each one must hold on every engine host)
1. **Landlock** is enabled in the kernel (any version), and the container runtime allows Landlock and seccomp. Some locked-down runtimes may lack Landlock (UNVERIFIED); there every render refuses, it never renders unlocked.
2. **The runtime's default seccomp profile stays on.** The worker's own filter adds to it; it does not replace it.
3. **The processor is x86-64.** On any other processor every render refuses.
4. **The engine's user neither owns nor can write** the code or the site configuration.
5. **The cache Redis keeps the render slots:** its eviction policy never evicts them, and nobody flushes it while engines run. An eviction or a flush drops slots and loosens the caps. The Redis host's clock is not stepped while engines run (time sync slews it): a slot's expiry is on that clock, so a forward step frees live slots early and lets more renders run at once.
6. **Each engine instance has its own hostname, and a host's instances do not share processors.** The per-host cap counts by hostname and by the processors one instance sees, so two instances with one name share one cap, and two instances (two containers) on one machine each get their own slots: together they could run more renders than that machine's processors. Give each instance its own CPU limit, and add the instances' limits up to no more than the machine's processors.
7. **CPU:** never more renders at once than processors (both founders, card 32). The engine counts the smallest of 4, its processor affinity and its container's CPU quota (cgroup `cpu.max`, or v1 `cpu.cfs_quota_us`, rounded down), and one when it cannot read them or when it sits below the root of the cgroup tree it sees with no quota file there. Check that the container sees its own cgroup (a private cgroup namespace, the default on cgroup v2), else the quota read is the machine's. Measured on 2 CPUs: a receipt takes about 3 s alone; a statement of 250 entries (the cap, card 32) 8 s with ordinary document numbers and 17.5 s with 140-character ones, two at once, inside the 20 s limit; slower processors need that measurement again.
8. **A process limit on the container.** The child may start threads up to it (a render needs threads).
9. **Memory for 4 renders at 768 MB each,** on top of the engine's own use.

## What the lock does not cover (for the person accepting the host)
The child runs as the engine's user and can read every file that user can read. One server serves several companies, so a flaw in the PDF library could read every company's files and site configuration (their database passwords and the keys that sign "act as a user"), not only those of the company printing, and put them in the PDF it hands back. Only the "data only" rule for pictures and styles stops a page from asking for files. The full list is in the worker's notes (`render_worker.py`, "Not covered").

## Steps
1. For each condition, record on the host how it was checked (the command or setting and its answer) in a session log, with the host's name and the engine image's version.
2. Run the real-engine checks of the worker on that host's image: `test_erp_025_render_worker` (its real-render class must run, not skip).
3. A condition that does not hold keeps the route off.

## Verification
- On a host without Landlock, or on another processor, a render answers `document_pdf_unavailable`, and the engine's log line names the step (`document_pdf_unavailable:landlock`, `:processor`). The word is a hint, not proof: it names the step that was running, not the cause, so `no_library` is any import error of the PDF library (a module it needs, a file the lock refuses), and `no_new_privs` also a C library that did not load.
- With as many renders held as the host's slots (the smallest of 4 and its processors), one more refuses with `document_render_limit`.

## Rollback
Nothing to roll back: the route stays off until ADR-0145 section 5's switch-on list and every condition on this page are met.

## Who
Proposed, not settled by a founder: the partner's side checks the conditions. In any case switching the route on for real customers takes both founders and an outside security check (ADR-0164 points 2 and 3).
