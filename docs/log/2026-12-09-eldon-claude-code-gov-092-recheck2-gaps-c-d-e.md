# Session log: gov-092-recheck2-gaps-c-d-e

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-092

## Summary
Closed the three ways a second re-check of #530 at 5834f87f found to count a record the reader does not see, and replaced the one-shape-at-a-time `[` rule for record lines with an allowlist. Gap C (a footnote with a second paragraph takes the record as a lazy line and is not shown): `_ambiguous_hiding` now refuses any `[^` in the raw text. Gap D (a GFM table drops the cells that held the row ID and ADR): the ID group of `TAG_CHANGE_LINE` (and `ADR_TAG_LINE`) takes only row IDs, commas and spaces (`ROW_IDS`, which also fits the 21 `CE-SEC-nnn` plan IDs the old ADR pattern missed). Gap E (math, `\phantom{...}` typesets its text as blank space): `_ambiguous_hiding` refuses `$$` and `_bracket_above` treats `$` like `[`.
Structural step: a log `Market tag change` line and an ADR `Market tag` line now count only when their whole paragraph (up and down to blank lines) is plain text: no `[`, `]`, `$`, `|`, backtick, `<` or `!`, no line starting with `>` or indented by a tab or 4 spaces (`_plain_paragraph`, `PLAIN_PROBLEM`). The ADR `Excluded markets:` line keeps the `[`/`$` look-above, because ADR-0104's real header holds backticks. The cited ADR's `Status:` line must also be shown (`_status_shown`: live, no `[` or `$` on or above it in its paragraph), so a status only in a reference title, footnote or math no longer covers.
Tests: every probe shape in the re-check (footnote second paragraph, with a list, quote or empty first line; one-column table with and without leading pipes; display and inline `\phantom` math; status hidden in a reference title, footnote or math), plain-paragraph breakers above and below the record, ADR-0104's real header still covering, every real plan ID fitting `ROW_IDS`. 225 phase exit tests pass (183 before); 38 of the new or changed tests fail on 5834f87f. Four existing tests changed expectation (the record's paragraph must now be plain): `test_an_escaped_backtick_does_not_open_a_code_span`, `test_an_unrelated_escaped_backtick_no_longer_refuses_the_whole_line`, `test_legitimate_logs_still_pass` (a blank line now separates the code span from the record) and `test_a_link_in_another_paragraph_still_lets_the_record_count` (a link directly below the record in its paragraph now refuses it).
Real files: over all 972 files in docs/decisions and docs/log, `_live_text`, `_adr_accepted` (no market and each market), `tag_change_problems` and the found record lines give the same results as at 5834f87f, and SA and AE stay excluded via ADR-0104. Only `_ambiguous_hiding` flips, on four files with no record line (ADR-0051, the 2026-11-21 partner INF-015 log and two GOV-092 logs), so no outcome changes; ADR-0051 could no longer be cited as a covering ADR. No real log or ADR holds a record line yet, so that part of the comparison is vacuous.

## Files touched
- scripts/phase_exit_check.py: `ROW_ID`, `ROW_IDS`, `TAG_CHANGE_LINE`, `ADR_TAG_LINE`, `_ambiguous_hiding`, `_bracket_above`, `_plain_paragraph`, `_status_shown`, `PLAIN_PROBLEM`, uncovered-row message
- scripts/tests/test_phase_exit_check.py: tests above
- docs/GATES.md: the plain-paragraph rule and the footnote and math refusals

## Decisions
- No new plan rows. Correction to the 2026-12-09 gaps A and B log (logs are append-only, so corrected here): its footnote claim was too wide (a footnote with a second paragraph still counted), and "a record in a math block is visible, not hidden" was wrong for `\phantom`; both are now refused.
- Cost of the rule: a record needs its own plain paragraph; a neighbouring bullet with a backtick or link refuses it, with a message saying how to fix it. Fails closed.

## Tokens or cost
Unknown.

## Next step
Sam to re-check #530 at the new head.
