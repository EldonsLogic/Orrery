# Session log: opr-045-merge-main

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-045

## Summary
PR #1053 has `main` at `7fbad8c0f` (with #1060, #1064 and #1066). No code was changed.

## Findings
- **Why `python-tests` was red at `8ffb59ed2`:** four cases of `evals/tests/test_factory_drafting.py`. The fault was on `main` and #1107 repaired it there; with this `main` they pass.
- **The clash:** `docs/decisions/INDEX.md` only, joined by row with `scripts/merge_bookkeeping.py`. Every row of both sides is there.
- **Nothing lost:** the files of `services/` and `contracts/` that this PR changes are the same as before the merge, except one new row of `main` in `contracts/README.md`. All other files are those of `main`.

## Files touched
- The merge, and this log.

## Checks
- `services/operate` (tests and tenant memory), `contracts/tests`, `evals/tests/test_factory_drafting.py` and the redaction check of `services/gateway`: all pass.

## Decisions
- None.

## Next step
OPR-045: both founders answer ADR-0160; the partner answers the line count (ADR-0088, decision 8) and the words for the usage event (`contracts/model-call.md`).
