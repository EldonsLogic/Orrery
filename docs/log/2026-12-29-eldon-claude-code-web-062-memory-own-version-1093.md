# Session log: web-062-memory-own-version-1093

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The join read of #1093 (review 6548796291, point 9; comment 8194128340) names three things that must be true once main with #942 is in. Two held, the second needed a change.

## Checked
- A plan is checked again: yes, since a19cff5c3. All 32 cases of `test_the_least_said_ends_in_an_approved_plan` pass; at the bare merge all 32 failed.
- The memory answers for one schema only: it did not hold. Any schema of the registry counted, under one name, so a plan accepted under its own version was also taken as accepted when `run_schema` was asked for the other version's schema directly. `validate()` never asks that, since it picks the schema by the plan. An overriding schema file was already read each time.
- `test_no_other_service_code_opens_a_blueprint_schema_file` and `test_a_company_reads_each_document_against_its_schema_once`: both green.

## Changed
- `services/blueprint/validator/schema_step.py`: `_its_own()`; the memory is asked and filled only for the schema of the version the plan names.
- `services/blueprint/tests/test_accepted.py`: `test_the_memory_answers_only_for_the_schema_of_the_version_the_plan_names`, for both versions. It is red with the old line.

## Point for the reader
The review says "the current version". The plans of the demo name 0.1.0, and the current version is 0.17.0. With the memory for 0.17.0 alone, `test_a_company_reads_each_document_against_its_schema_once` and ten tests of `test_accepted.py` are red. So it is the version the plan itself names.

## Tests
`services/blueprint/tests` 7,672 passed, `services/studio/tests` 6,980, `services/discovery` 3,800 (5 expected failures), `contracts/tests` 1,488. No file under `web/` changes.

## Tokens or cost
Unknown.

## Next step
#1087 takes in this head, then #1083 takes in #1087. Lows A and B of the review stay open for the follow-up PR of the demo.
