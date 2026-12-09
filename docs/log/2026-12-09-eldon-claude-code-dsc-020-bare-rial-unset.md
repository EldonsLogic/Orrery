# Session log: dsc-020-bare-rial-unset

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-020

## Summary
Built the last DSC-020 item, Q-117: document intake no longer reads a bare rial sign as SAR. `find_currency` returns no code for it (flagged ambiguous), so the `currency` value keeps its OCR text and `#meta` (needs_human_check=true, ambiguous_symbol) but has no `#norm`; a human chooses SAR or QAR. Explicit codes (SAR, QAR, ر.س, ر.ق and the others) still win. Tests written first and seen failing. DSC-020 set done: every item in the row is now on main (see the 2026-12-03 log for Q-93 to Q-423).

## Files touched
- services/discovery/connectors/intake/parse.py: bare rial sign returns code None (Q-117).
- services/discovery/connectors/intake/fields.py: currency with no code gets no `norm` and no `norm_kind`.
- services/discovery/tests/connectors/intake/test_intake_extract.py, test_intake_parse.py: expectations flipped from SAR to unset; new tests for the unset value and same-line explicit code.
- docs/PLAN.md: DSC-020 done.

## Decisions
- None new; applies the answered Q-117. Across lines the first currency found still wins, so a bare sign on an earlier line leaves the currency unset even if a later line names a code (safe side: a human chooses).

## Tokens or cost
Unknown.

## Next step
- Not in the DSC-020 row and not built: the rest of Q-117's wording (RTL lines in logical order or flagged; tables beyond three number columns flagged). Listed in the PR body as a follow-up, no new row.
- Q-137 audit sink becomes mandatory once persistence exists (waits for persistence).
- Tier 3 (money field, untrusted documents): needs a different-model review and Eldon's line-by-line before merge.
