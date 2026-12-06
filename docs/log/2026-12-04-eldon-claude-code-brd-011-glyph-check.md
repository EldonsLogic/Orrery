# Session log: brd-011-glyph-check

Date: 2026-12-04
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: BRD-011

## Summary
Re-ran the glyph check (Arabic-Indic digits, tnum, riyal sign) with fontTools on the subset fonts from PR #320; results match #320. Framed the Arial decision (Q-119 area) for Eldon in the PR body. BRD-011 row left `doing`: its acceptance depends on #320 and #366 merging.

## Files touched
- docs/brand/font-glyph-check.md: new, results and method
- docs/open-questions.md: Q-119 row, update appended (marked as superseding, with tracked item)
- docs/log/2026-12-04-eldon-claude-code-brd-011-glyph-check.md: this log

## Decisions
- Q-119 (print-format fonts), option A: drop Arial, bundle Cairo and Readex Pro for PDFs, write the riyal as text "SAR". Source: Eldon's choice of option A as relayed by the coordinator session on 2026-12-04; there is no primary message in the repo. Recorded in `docs/open-questions.md` (Q-119 row, append only). An earlier version of this log said no decision was made; that was written before the answer came and is corrected here.

## Tokens or cost
Small.

## Next step
Merge #320 or #366, then close BRD-011. The print-format font stack change (ERP-007, ERP-016; its test still expects Alexandria and Arial) is a later row. Check U+20C1 on unicode.org and fix U+20C3 in #320's files.
