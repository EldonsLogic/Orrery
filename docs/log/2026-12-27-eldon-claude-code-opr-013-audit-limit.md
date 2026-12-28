# Session log: opr-013-audit-limit

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
When the audit or the notice channel of one company gave no answer, the whole round of scheduled agents stood still until the watchdog ended the process after 11 minutes. Now such a call is given up, only that company's step fails, and the others keep their drafts and their slots (PR #1098, ADR-0173 item 9). `main` at ec22eaf8, with #1097 in it, is taken in.

## Files touched
- `services/operate/runtime/limited.py` (new): a call in a thread of its own with a limit, for each company apart.
- `services/operate/runtime/schedule.py`: `Scheduler.audit` is the one way to the audit sink (2 s); a notice as a whole has 10 s; the alert `audit_no_answer`.
- `services/operate/agentdefs/host.py`: the record of the host and that of its notifier take the same way.
- `services/operate/runtime/admin_notice.py`, `runner.py`: descriptions only.
- ADR-0173 (items 4 and 9, Consequences), ADR-0169 (item 8, Consequences), ADR-0064 (item 9), `services/operate/README.md`.
- `contracts/updates-stream.md`: 0.3.0, because `main` took 0.2.0 for another change (#1013); the note is in the changelog that `main` added. `contracts/README.md` and the OPR-027 row of `docs/PLAN.md` clashed too and hold both sides.
- `tests/agui/test_agent_notices.py`, `test_updates_rights.py`: #1013 asks the host for the roles of a surface with a call, and its rights open the surface `agents` to nobody. The text merge was clean there; nine tests were red until these two files and the contract were adapted.
- Tests: `test_limited.py` and `test_pilot_audit_hang.py` (new). `test_schedule_store.py`: the helper that locks the store may be closed from another thread. `test_schedule_run_end.py`: the check of the run's lock also sees a lock that another thread holds.

## Checks
- The tests of the hang were written first and were red: the round did not end.
- 22 breakages of the repair, one at a time: all noticed. The first round missed one (the scheduler without its round) and got a test for it.
- The test runs are in the text of the PR.

## Decisions
- None by a founder. The numbers (2 s for a record as for a look into a store, 10 s for a notice, 300 calls waiting in all) follow the limits that are there.

## Next step
- To decide before a real audit is connected: what makes a record that arrives after it was given up harmless (ADR-0173, Consequences).
- `Session.close` in `agentdefs/desk.py` settles the usage of a run without a time limit. That store is one for all companies.
