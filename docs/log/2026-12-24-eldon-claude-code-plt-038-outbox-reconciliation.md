# Session log: plt-038-outbox-reconciliation

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (author; no advisor, no sub-agents)
Plan IDs: PLT-038

## Summary
The last part of PLT-038 on fakes: an event refused for good becomes a dead letter that holds up its own record only, `R-OUTBOX` reports waiting events, dead letters and sequence gaps per tenant, and the review findings of this row that were still open on main are closed. The row goes to `done` with this PR.

## Brief (ADR-0031 condition 4)
From Eldon's coordinator session, shortened: finish PLT-038. An audit found one rest, `R-OUTBOX` (record-ownership.md 4.5 and 6.4). Check each audit statement against main. Tests first, on fakes and made-up data. (1) An event refused for good goes to a dead letter with reason, time and tenant; later events of other records go on; it never overtakes an earlier event of the same record; a passing fault is tried again and never dead-lettered. (2) The job reports the age of the oldest waiting event, dead letters and sequence gaps per tenant, under the time limit of #937. (3) Nothing of one tenant reaches another, no payload in logs, fail closed when a store does not answer. Rules as named constants with their source; a number that is a founder's choice gets a careful default and becomes a question in the PR. Only this plan row may change, to `done` if its whole scope is met. Draft PR only.

## Audit statements checked on main (5755f9569)
- True: `relay` stops at the first failure of any kind; no dead letter, no age, no gap check; `outbox.py` says so itself.
- Not complete ("one rest"): Eldon's answers on #937 also promise the partner's M1 and L1 to L4 of that review "with the next PLT-038 pull request". And four findings of the partner's last review of #692 are still true on main, reproduced with made-up data: N1 (a changed amount is a mismatch for one run only, then a proposal with the old amount stands without an alert), N2 (a fact that never becomes final never alerts), N3 (an unknown attempt state opens a proposal), N4 (an answer that cannot be hashed stops the whole list). N2 is against the row's own text, "alerts on aged discrepancies". No log or question entry had them.

## Files touched
- `services/control-plane/reconciliation/outbox.py`: refusal, dead letter, order per record, `requeue`, one relay per store, a checked acknowledgement; the rows of a transaction are built before anything commits.
- `services/control-plane/reconciliation/outbox_check.py`: new, the `R-OUTBOX` jobs.
- `services/control-plane/reconciliation/reconcile.py`: four results for `R-OUTBOX`, whole-number figures in an alert; N1 to N4 of the partner's last #692 review.
- `services/control-plane/reconciliation/scheduler.py`: M1, L1 (text), L2, L3 of the partner's #937 review.
- `services/control-plane/tests/reconciliation/`: `test_outbox_checks.py` new; cases added to `test_reconciliation.py` and `test_collector_limit.py`. Two older cases changed with their rule: the fake event store now answers with a sequence, and the two "not final" cases lie inside the grace period.
- `services/control-plane/README.md` (PLT-038 section), `docs/architecture/record-ownership.md` 4.5 (how a service store keeps the order, where it is built), `docs/PLAN.md` (this row only).

## How the order of one record is kept
A refused event and a dead letter hold up the later events of their own record (`subject` in the events contract) and of no other record, also when they are written later. The dead letter keeps its place in the outbox, so a released one goes out before the events that waited behind it. Chosen over letting later events pass, as the engine outbox does: a consumer would see an update of a record whose creation it never got, and a released event would come last. The price is that one record waits until a person acts; `R-OUTBOX` reports both the dead letter and the events that wait.

## Decisions
- No founder decision taken. `MAX_WAIT_SECONDS` (one hour) is a placeholder next to those of record-ownership.md section 8 point 1. `MAX_REFUSALS` (5) is the number of the engine outbox, held equal by a test. Open questions are in the PR: the waiting time, how often the check runs, who may release or drop a dead letter, one number for both outboxes.
- Refused means an error code of the event store (`EVS-...`), as in `record_events.py`. `EVS-CAUSE-001` is the exception: the event it waits for may still be in another outbox.
- #937 L4: the third push of that PR (the test) was written by Claude Sonnet 5.6; that log's own text does not say so, and logs are append-only.

## Found, not changed
The engine outbox (ERP-009, partner's lane) lets later events of a record pass its dead letter and counts faults of the event store as tries. No sink is configured there today (ERP-047).

## Checks
- The new cases against main's code first (Python 3.11, macOS): 10 failed, one or more for each of N1 to N4, L2 and L3; 136 others passed. `test_outbox_checks.py` could not load there, because `outbox_check.py` did not exist.
- `services/control-plane/tests/reconciliation` with the change: 201 passed. `test_outbox_checks.py` and `test_collector_limit.py` five times more: 87 passed each time.
- 54 rules broken one at a time on a copy, from a green start: 53 made at least one named test fail. The one that did not (the gap numbers are whole numbers) was a second check of what `run_job` already refuses; it is removed, and two cases were added for the behaviour. A first round of this proof was thrown away: the unbroken code had one red test (a wrong expectation of mine). It hid three gaps: no test that events without a record do not hold each other up, a record that could commit without its event when the event's subject was bad (now fixed, with a test), and a check that did nothing (removed).
- After that last edit the three test files run on CI only; a small script outside the repo showed the two new cases end as `failed`.
- Draft PR #1023. The whole control-plane suite runs on CI only (the Mac is loaded): every check green at 456774182, the edited test files included. The commit after it changes this log and the test command in the README (it needs `jsonschema` and `referencing` now).
- `check_docs.py` (0 errors, 1 old warning), `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py`: OK.

## Tokens or cost
Unknown.

## Next step
Independent review by a different model (RULES 42), Eldon's line-by-line, the partner's review. Before a real event store: its own time limit, a decision on who releases a dead letter, and the list in the scheduler docstring.
