# Session log: cmp-047-rollback-approval

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: CMP-047

## Summary
A scheduled roll-back of a country pack moves a pin only with the founder approval stored for that schedule, read again at the moment of the move and used once per tenant (ADR-0093 section 6, Q-655, Q-792). Before this, the pin writer took the five approval fields from the caller and never looked at the schedule.

## Delegated tasks
- Coordinator brief (CMP-047, Tier 3): done by one worker, tests first, no sub-agents.

## Files touched
- `services/control-plane/packupgrade/approval.py` (new): the stored-approval check and the per-move check; `action_statement` and `ROLL_BACK` moved here from `scheduler.py`.
- `services/control-plane/packupgrade/pinregistry.py`: `rollback` reads the committed schedule and the step-up service and refuses `approval_missing`, `approval_invalid`, `approval_not_bound`, `approval_used` or `rollback_held` with nothing written; the use is stored in the pin's own write; the audit entry names the schedule.
- `services/control-plane/packupgrade/scheduler.py`: `advance` runs the stored-approval check before a roll-back step (`PU-013`, nothing written); the roll-back record keeps its `requestId`.
- `services/control-plane/packupgrade/{ports,fakes,errors}.py`: `StepUpVerifier.spent_on` (read only), `ScheduleReader`, `PinStore.approval_used` and `commit_pin(approval_use=)`, `PU-013`.
- `services/control-plane/packupgrade/README.md`: the check, its limits, the open list.
- `services/control-plane/tests/packupgrade/test_rollback_approval.py` (new), `test_pinregistry.py` (its direct roll-backs now have a stored approval).

## Checks
- New tests against the old code: 38 of the first 40 failed. Then each rule was removed on its own in a copy of the code: every new rule fails at least one test.
- `uv run --no-project --with pytest --with jsonschema --with referencing python -W ignore -m pytest services/control-plane/tests/packupgrade -q`: 282 passed.
- The same command on `services/control-plane/tests`: 1717 passed.

## Decisions
- No new ADR and no contract change: ADR-0093 section 6 leaves to CMP-047 how the pin writer checks the binding. It asks the step-up service what the founder's step-up was spent on, because a digest kept in the schedule record can be recomputed by whoever changes the record.

## Tokens or cost
Unknown.

## Next step
- For the founders (ADR-0093): the step-up statement of a roll-back does not cover each tenant's earlier version, so a later change of that value in the schedule store is not seen; and a running roll-back cannot be approved again when its approver stops being a founder.
- CMP-054: the real `StepUpVerifier` must provide `spent_on`; an alert on `PU-013`, as for `PU-030` and `PU-031`.
- CMP-047 stays `doing`: live checks for overrides, `compatibilityRange` and `migrationRequired`; the answer or cancel for a forward request id and its race; the tenant-side `country_pack.pin_changed` event; initial and repo pins.
