# Session log: plt-041-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-041

## Summary
Applied the 11 changes Eldon requested in his line-by-line review of PR 494 (items 3, 4, 5, 6, 7, 8, 9, 14, 16, 18, 22). Contract wording, schema rule 2 (redact item requires pd_none and forbids pd), `$id` 0.4.0, read-only PROFILES with an explicit `ref` spec, fixed output field list, redact_json re-check, non-list parents refuse, exact refusal codes in the fake-port tests.

## Files touched
- contracts/model-call.md, model-call.schema.json: items 3-7
- contracts/tests/test_model_call_redact_contract.py: items 8, 9
- services/operate/runtime/redact.py: items 14, 18
- services/operate/tests/runtime/test_redact.py: items 14, 16, 18, 22
- Nothing else pins the old `$id` (grep of the repo found only the schema).

## Decisions
- None beyond Eldon's review comment on PR 494.

## Tokens or cost
Not measured.

## Next step
- Eldon re-review of the changed lines. Still outside this task's paths: contracts/README.md lists model-call 0.3.0.
