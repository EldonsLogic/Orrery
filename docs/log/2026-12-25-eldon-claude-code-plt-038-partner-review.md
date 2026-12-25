# Session log: plt-038-partner-review

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (author; no advisor, no sub-agents)
Plan IDs: PLT-038

## Summary
Round 5 of PR #1023: the review of ee9b104f from the partner's side (Claude Sonnet 5.5: 2 Medium, 6 Low, RULES 42 passed) is closed in one push, and what PLT-038 leaves to others has a row.

## Brief (ADR-0031 condition 4)
From Eldon's coordinator session, shortened: close the review points in one push, tests first, one commit per topic. F1: go through all codes the event store can answer, decide for each whether it refuses the event for good or is a fault of our own, and keep the list as a table with a test that turns red for a new code. F2: build here what belongs to the row's own text if it fits into about 300 changed lines without a new service; what does not goes as one short clause into an existing row of Eldon's lane that really fits; no new row; if none fits, PLT-038 stays `doing`. F3 to F7 as the review proposes. F8: main in, DSC-023 as one row with both sentences. Every claim without a test gets one or goes out of the PR text.

## What was done
| Finding | Change | Test |
|---|---|---|
| F1 | `STORE_CODES`: 17 codes refuse for good, 8 hold the event without a try; a code without a row counts as held | `test_dead_letters.py`, first part |
| F2 drop | `ask_drop`, then `drop` by another person; the row stays in the outbox as `dropped` and its record goes on | `test_dead_letters.py`, second part |
| F2 host | `host.py`: `outbox_scheduler` (hourly, a run ledger of its own) and `serve` (one step per process, SIGTERM stops like Ctrl-C) | `test_host.py`, with a real SIGTERM to a process of its own |
| F3 | `requeue(event_id, person_id, audit)`; the entry is written first | the same file |
| F4 | `owners.person_ok`, used by `run_again` and the three acts on an outbox | `test_scheduler_recovery.py`, `test_dead_letters.py` |
| F5 | known limits in the docstring of `scheduler.py` and in record-ownership section 8 point 1 | two cases in `test_scheduler_recovery.py` |
| F6 | `Scheduler.enrol_all`, used by `outbox_check.enrol` | two cases in `test_outbox_checks.py` |
| F7 | reserved fact types, no colon in a type | three cases in `test_reconciliation.py` |
| F8 | merge of main 50e821d5b; the only conflict was the DSC-023 row | none, text |

## Decisions
- No founder decision taken. Points (a) to (e) of record-ownership section 8 point 11 stay as they were: Eldon's side on the general word of 2026-12-24, the partner's side pending.
- A code nobody has sorted holds the event instead of using a try: a valid event that waits is reported and loses nothing, a valid event that dies needs a person.
- An event that waits for its cause can be dropped too, because a dropped cause never comes. Not asked for by the review; named in the answer to it.
- The staff screen is not built here: the staff roles are undecided (Q-225 b) and the support grant is PLT-019's. So PLT-019 (G3) takes the screen, and GTM-006 (G2) the start of the host with the real lease store and run ledger, next to the chat host it already holds.
- The answer on ERP-047 (2026-12-24) was posted by the partner's coordinator session. record-ownership 4.5 and section 8 now say so, and that the partner has not confirmed it yet. The ERP-047 row is not touched.

## Files touched
- `services/control-plane/reconciliation/`: `outbox.py`, `outbox_check.py`, `owners.py`, `reconcile.py`, `scheduler.py`, `host.py` (new)
- `services/control-plane/tests/reconciliation/`: `test_dead_letters.py` and `test_host.py` (new), cases added to `test_outbox_checks.py`, `test_reconciliation.py`, `test_scheduler_recovery.py`. Two older cases call `requeue` with the person and an entry now.
- `services/control-plane/README.md`, `docs/architecture/record-ownership.md` 4.5 and section 8, `docs/PLAN.md` (PLT-038, PLT-019, GTM-006, DSC-023)

## Checks
- The new and changed cases against the code of ee9b104f first (Python 3.11, macOS): 59 failed, 256 passed, and `test_host.py` could not load because `host.py` did not exist. The two cases on the known limits passed there: they hold what the code already did.
- With the change: the whole `services/control-plane/tests` 2276 passed on this Mac, 321 of them in `reconciliation/`.
- 38 rules broken one at a time on a copy, from a green start: 37 were caught. The other one (a released letter still showed the wish to drop it) had no test; it has one now and is caught.
- `check_docs.py` (0 errors, 1 old warning), `check_repo_hygiene.py`, `check_plan_independence.py`: OK.
- Not checked: real stores, two scheduler hosts, the interval of the engine's relay. No second model has read this push yet.

## Tokens or cost
Unknown.

## Next step
A review of this push by a different model (RULES 42), Eldon's line-by-line, the partner's review. The partner's side adds its points to ERP-047 in its next plan edit.
