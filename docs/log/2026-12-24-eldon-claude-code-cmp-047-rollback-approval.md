# Session log: cmp-047-rollback-approval

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: CMP-047

## Summary
A scheduled roll-back of a country pack moves a pin only with the founder approval stored for that schedule, read again at the moment of the move and used once per tenant (ADR-0093 section 6, Q-655, Q-792). Before this, the pin writer took the five approval fields from the caller and never looked at the schedule.

## Delegated tasks
- Coordinator brief (CMP-047, Tier 3): done by one worker, tests first, no sub-agents.
- Independent security review of c568720b6 by Claude Sonnet 5.6 (`claude-sonnet-5-6`): changes requested, no Blocker or High, 3 Medium, 2 Low.
- Fix round for that review: done by one worker (Claude Opus 5.6), tests first, no sub-agents. See "Review round 1".

## Files touched
- `services/control-plane/packupgrade/approval.py` (new): the stored-approval check and the per-move check; `action_statement` and `ROLL_BACK` moved here from `scheduler.py`.
- `services/control-plane/packupgrade/pinregistry.py`: `rollback` reads the committed schedule and the step-up service and refuses `approval_missing`, `approval_invalid`, `approval_not_bound`, `approval_used` or `rollback_held` with nothing written; the use is stored in the pin's own write; the audit entry names the schedule.
- `services/control-plane/packupgrade/scheduler.py`: `advance` runs the stored-approval check before a roll-back step (`PU-013`, nothing written); the roll-back record keeps its `requestId`.
- `services/control-plane/packupgrade/{ports,fakes,errors}.py`: `StepUpVerifier.spent_on` (read only), `ScheduleReader`, `PinStore.approval_used` and `commit_pin(approval_use=)`, `PU-013`.
- `services/control-plane/packupgrade/README.md`: the check, its limits, the open list.
- `services/control-plane/tests/packupgrade/test_rollback_approval.py` (new), `test_pinregistry.py` (its direct roll-backs now have a stored approval).

## Review round 1
- M1: the founder's step-up names no tenant, market or version, and those stood only in the schedule store. `check_upgrade` now stores each forward move (schedule, tenant, market, from-version, to-version) in the pin's own write, and `rollback` requires that record to match. A tenant that someone else moved to the target is refused and the schedule holds; the README says what a person has to do.
- M2: the README said that a refused approval holds the schedule. True only for a refusal by the registry; a `PU-013` leaves the schedule open and the market blocked (`PU-023`). Corrected; Q-947 asks whether another founder may approve again.
- M3: `packpublish/workflow.py` `rollback_pin` does write a roll-back without a schedule (fakes only), and contract assumption 14 says that an emergency roll-back needs none. Texts corrected; Q-948. No contract change, `packpublish` untouched.
- L1: the approval is checked again after the audit intent, just before the pin write. L2: a tenant on the target again after its roll-back holds at every release; in the README.
- Files: `pinregistry.py`, `ports.py`, `fakes.py`, `approval.py` (docstrings), `README.md`, both test files, `docs/open-questions.md` (Q-947, Q-948).
- Checks: 16 new tests; 12 failed on the code of c568720b6 first, the other 4 guard behaviour it already had (a lost answer still rolls back, a won race is answered, the two README limits). Then 11 rule removals, one at a time: each fails at least one test. `packupgrade` 298 passed, `services/control-plane/tests` 1733 passed.

## Checks
- New tests against the old code: 38 of the first 40 failed. Then each rule was removed on its own in a copy of the code: every new rule fails at least one test.
- `uv run --no-project --with pytest --with jsonschema --with referencing python -W ignore -m pytest services/control-plane/tests/packupgrade -q`: 282 passed.
- The same command on `services/control-plane/tests`: 1717 passed.

## Decisions
- No new ADR and no contract change: ADR-0093 section 6 leaves to CMP-047 how the pin writer checks the binding. It asks the step-up service what the founder's step-up was spent on, because a digest kept in the schedule record can be recomputed by whoever changes the record.

## Tokens or cost
Unknown.

## Next step
- For the founders: Q-947 (approve a running roll-back again) and Q-948 (emergency roll-back without a schedule).
- CMP-054: the real `StepUpVerifier` must provide `spent_on`, the real `PinStore` `approval_used` and `schedule_move`; an alert on `PU-013`, as for `PU-030` and `PU-031`.
- CMP-047 stays `doing`: live checks for overrides, `compatibilityRange` and `migrationRequired`; the answer or cancel for a forward request id and its race; the tenant-side `country_pack.pin_changed` event; initial and repo pins.

## Review round 2 (partner's review of 8005efd2d: approved, one Medium, two Lows)
Done by one worker (Claude Opus 5.6), tests first, no sub-agents. These three points and nothing else.
- M1: the CMP-054 row and the `rollback_pin` docstring name Q-947 and Q-948 as preconditions, with the duties for `spent_on`, `approval_used` and `schedule_move`. Both questions stay open.
- L1: `test_pinstore_contract.py` (new) writes to a `PinStore` directly, twice with one approval and a correct `rowSeq`; CMP-054 adds its real store to the list in that file.
- L2: the forward-move record also holds the content, the pin's new `pinSeq` and the one it replaced; a roll-back needs the tenant to stand on that pin, else `approval_not_bound`. A roll-back writes a new pin, so it stores which move the tenant stands on again. Without that, an earlier schedule could not be rolled back after a later one was, and its market would be held.
- Records from before the field: none exist (no real `PinStore`); one would be refused `approval_not_bound`, with a test.
- Read for L2: a retry replays before the record is read; the record, the pin and the use are one write, so a crash leaves all or none; a hold changes no pin; a roll-back that ended `current` or superseded no longer lets the approval undo a later move.
- Files: `pinregistry.py`, `ports.py`, `README.md`, `packpublish/workflow.py` (docstring), `docs/PLAN.md` (CMP-054), `test_rollback_moved_pin.py` (new), `test_pinstore_contract.py` (new), two existing test files (the record's new fields).
- Checks: 8 new tests; 6 failed on the code of 8005efd2d, the other 2 hold rules that worked (the store's refusal, schedules rolled back one after the other). 7 rule removals, one at a time: each fails at least one test. `packupgrade` 311 passed, `packpublish` 49 passed. The full suites run on GitHub.
