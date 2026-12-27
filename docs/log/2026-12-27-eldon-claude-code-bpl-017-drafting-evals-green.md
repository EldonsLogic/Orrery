# Session log: bpl-017-drafting-evals-green

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-017

## Summary
The drafting evaluation runs again on main: its synthetic staff principal names the data-class ceiling that the model-call contract has required since 0.6.0.

## Cause
- PR #1004 (merged 2026-12-27 01:34) made the fake model port refuse a run token that names no data-class ceiling. It added `"grant_max_data_class": "C1"` to the principal in `services/blueprint/tests/factory/test_drafting.py`.
- PR #1018 (merged 05:50) brought a second principal of the same kind, `STAFF` in `evals/harness/factory_drafting.py`, with a `run_id` and no ceiling. Every drafting call of the evaluation was refused.
- The last checks of #1018 started at 01:31, before #1004 was on main. The two PRs touch different files, so there was no merge conflict.

## Files touched
- `evals/harness/factory_drafting.py`: `STAFF` names the ceiling C1.
- `evals/tests/test_factory_drafting.py`: one test, two cases: with C0 or with no ceiling the call is refused and nothing is kept, so C1 is the lowest value that works.

## Decisions
- The set-up of the evaluation was out of date; the product code was right. Both drafting calls label their block C1, as before #1018.
- Why C1: contracts/model-call.md 0.6.0 says "a missing ceiling is never \"no limit\""; docs/security/data-classification.md gives "Eval sets and golden files" the class C1; #1004, approved by the partner's side, set the same value for the same kind of principal. ADR-0054 and ADR-0065 are still Proposed, and data-classification is a draft.
- No label, limit, threshold or product file changed.

## Tokens or cost
Unknown.

## Next step
- The host that wires the drafter must put a ceiling in its run token (BPL-017, still open).
