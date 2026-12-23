# Session log: erp-013-live-posting

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for coordinator 223); advisor consulted twice
Plan IDs: ERP-013

## Summary
ERP-013 slice 1 of part A (offline answers not yet on main): Q-556 twin and blank-symbol refusal, Q-551 stated stock line value, and the Q-303 entry point that hands the importer plain `json.loads` output. Q-550 (one opening claim with several parts) is the next slice. Live posting (B) and bench evidence (C) are not started.

## What was on main before this slice
- Q-550 (a): absent; one opening claim per (tenant, company).
- Q-551 (a): absent; stock compared `qty * valuation_rate` rounded half up.
- Q-556: partly there (default-ignorables, `Cf`, `U+2800`, codes changing under NFKC, NFC name keys). Missing: case, space and Arabic-Indic digit code twins, NFKC name keys, other blank-rendering symbols.
- Q-303 entry point: `bounded()` refused dict subclasses; no entry function and no test.

## Files touched
- `apps/engine/change_engine/change_engine/importer/validation.py`: code twin keys (case fold, space runs, Arabic-Indic digits), NFKC name keys without case folding, exact link spelling, stored-master spelling guard for codes, blank-rendering set plus unassigned/private/surrogate refusal, Stock `amount` replaces `valuation_rate`, exact reconciliation on stated values, `derived_rate` helper.
- `apps/engine/change_engine/change_engine/importer/entry.py` (new): `load_batch` and `call` for raw request bodies.
- `apps/engine/change_engine/change_engine/importer/README.md`: the three answers, entry point, still-open items, accountant confirmations not done.
- `apps/engine/change_engine/change_engine/tests/test_erp_013_offline_answers.py` (new) and updates to the existing ERP-013 tests (Stock `amount`, folded keys, one flipped residual test).
- `.github/workflows/tests.yml`: the new test file added to the ERP-013 list.

## Delegated tasks
- None (no subagents).

## Decisions
- Extended Arabic-Indic digits (`U+06F0` to `U+06F9`) are not folded: the Q-556 answer does not name them. Recorded as a residual.
- The five safe Arabic marks stay allowed in names, pending a founder decision (literal Q-556 wording would refuse them).
- ADR-0045 sentence on stock rounding needs a new text; given in the coordinator result, no ADR file written.

## Tests
- ERP-013 suites: 494 passed (433 before the slice).
- Deliberate breaks in a scratch copy: each of 14 new checks broken one at a time; every one caught by at least one test.
- Advisor found a lone surrogate (a JSON `\ud800` escape) raised a raw error from preview; fixed in `bounded` with a test.
- check_docs (0 errors, 1 old warning), scan_secrets (0), check_repo_hygiene OK, check_plan_independence OK.

## Tokens or cost
Unknown.

## Next step
ERP-013 slice 2: Q-550 (a) multi-part opening claim (backend staging, one overall balance and reconciliation check, ADR-0046 claim text). Then B (live posting adapter) and C (bench evidence).
