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

## Fix round 1 on PR #922 (coordinator 226; Claude Opus 5.5, advisor consulted twice)
Closes the round 1 review (H1, M1 to M4, L1, L2). No review from Eldon was on the PR when this round started.
- Void: the earlier decision "the five safe Arabic marks stay allowed in names, pending a founder decision". The recorded Q-556 answer refuses any code or name with a default-ignorable symbol. ZWNJ, ZWJ, LRM, RLM and ALM are now refused in names as in codes (`IMP-SCHEMA`), before anything is stored. Names still accept non-NFC spelling (vocalised Arabic) and keep the double-space rule.
- Void: the earlier decision "Extended Arabic-Indic digits are not folded". Code keys now fold every Unicode decimal digit (category Nd) to ASCII; superscript and circled digits stay refused by the NFKC check.
- M1: the offline store carries a key-rule marker (`import_meta`, `key_rules` = 1). A store with records and no marker, or with another marker, is refused with `IMP-RECOVERY` when opened, before any write. Only `import_records` counts as "records": the older legacy-migration tests (failures and distinct confirmations without records) keep passing.
- M4: ADR-0045 (Proposed) now carries the full Q-551 answer; status and approvals unchanged.
- L1: `entry.load_batch` refuses non-finite and over-long (more than 60 characters) numbers (`IMP-NUMBER`) and lone surrogates (`IMP-SCHEMA`). L2: `derived_rate` refuses qty zero or below, a negative amount and any non-Decimal or non-finite input (`IMP-NUMBER`).
- Older tests: 17 failed after the H1 change, as the reviewer counted. Flipped those whose purpose was "marks allowed"; removed the mark from incidental fixtures and kept their assertions.
- New test file `test_erp_013_review_fix1.py`, added to `.github/workflows/tests.yml`.
- Tests: ERP-013 suites 592 passed. 19 deliberate breaks in a scratch copy, all caught.
- Residuals not decided (Latin/Cyrillic look-alike codes, tatweel, case-only account names, warehouse_name as a code): one question row proposed to the coordinator as Q-946; open-questions.md not edited.

## Fix round 2 on PR #922 (coordinator 227; Claude Opus 5.5, advisor consulted twice)
Closes Eldon's line-by-line review of 00:17Z (changes 1 to 6) and the round 2 fix-check Low.
- Change 1: `derived_rate` takes a required `currency_precision` and refuses a rate whose booked value (qty x rate, half up at currency precision) does not give the stated value back (`IMP-PRECISION`); this replaces the zero check. 66.67 for 200.00 / 3 is now refused (books 200.01). No caller yet.
- Change 2: twins in one batch are found in `master_context` before any link is matched, so a twin with balances is `IMP-DUPLICATE`, not `IMP-REFERENCE`. Every `IMP-DUPLICATE` names the list and 1-based rows only (confirm and apply keep them through the coordinator's two-line `engine.py` change) (`{"list": "Customer", "rows": [1, 3]}`; a twin of a stored record adds `"existing": true`), never a value. New message text from the review; Arabic marked unreviewed. README: false twins and names with signs like `™` need a code. An exact twin row (`Buyer`, `Buyer`) now gets `IMP-DUPLICATE` with rows before the report's quarantine; the quarantine test now uses a missing required field.
- Change 3: Eldon's sentence and the Q-551 clause "so totals reconcile exactly" in ADR-0045 (Proposed, status untouched).
- Change 4: `entry.call` asks the backend's identity for a signed-in human with `opening_import` before the body is read (`IMP-AUTH`).
- Change 5: `U+13441`, `U+13442` refused as blank; `U+20C1` passes by name in every field.
- Change 6: already met in round 1 (str body test); a deliberate break confirms the test catches it.
- Low: a read-only store is written only when unmarked; a write failure there is `IMP-RECOVERY`. A marked read-only store opens.
- Tests: ERP-013 suites 645 passed. 17 deliberate breaks in a scratch copy, all caught. Docs, secrets, hygiene and plan independence checks pass.
- Added by the coordinator (Claude Opus 5.6) before the push: `importer/engine.py`, confirm and apply keep the list name and row numbers when they rebuild a duplicate refusal (two lines, given by the fixer), and the twin test checks both calls.

## Fix round 3, two Lows (coordinator 229; Claude Opus 5.5, advisor consulted once)
Closes the two new Lows of the round 3 fix-check; nothing else moves.
- Low 1: `importer/engine.py` confirm and apply hand on the list name and row numbers only when the caught error is our own `ImportFailure`; any other error (a backend error that happens to carry a `duplicate` attribute) becomes `IMP-WRITE` with nothing of it in the refusal. Test: a backend error with `duplicate` set, at confirm and at apply.
- Low 2: a test pins half up on the booked line: 2.5 pieces for 0.03 at rate precision 2 passes (rate 0.01 books 0.025, half up 0.03).
- Tests: ERP-013 suites 648 passed. 3 deliberate breaks in a scratch copy (confirm reads any `duplicate`, apply reads any `duplicate`, booked line half even), each caught by its new test only.
