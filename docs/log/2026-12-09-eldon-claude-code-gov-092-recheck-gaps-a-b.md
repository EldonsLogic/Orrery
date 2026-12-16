# Session log: gov-092-recheck-gaps-a-b

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-092

## Summary
Closed the two gaps a re-check of #530 at bbfe1cc6 found in scripts/phase_exit_check.py. Gap A: `_live_text` now closes a fence only when the rest of the closer line is spaces and tabs (`.strip(" \t")`), as CommonMark says, so a closer followed by U+00A0 or a form feed no longer puts the guard out of step with the renderer and a real `<details>` after it is seen. Gap B: a counted line (`Market tag change:` in a log, `Market tag:` in a cited ADR, `Excluded markets:` in an ADR header) does not count when it, or a line above it back to the nearest blank line (spaces and tabs only), holds a `[`: such a line may sit in a multi-line link or image title, a link reference definition (title or label) or a footnote, which GitHub does not show as text. A counted log gets a plain refusal message.
Tests added: U+00A0 and form feed closers with backtick and tilde fences (log, ADR tag line, ADR exclusion line); reference title, single-quoted title, reference label, footnote body, inline link title, image title and a U+00A0-only "blank" line (each for all three counted lines); a link on the record line itself; ASCII-space closers and links in another paragraph or below the record still count; no real ADR or log counted line sits under a `[` (only ADR-0104 has one today). One existing test now puts a blank line between its link and the record. 183 phase exit tests pass (168 before).

## Files touched
- scripts/phase_exit_check.py: `_live_text` closer test, `_bracket_above` and `BRACKET_PROBLEM`, used in `tag_change_problems`, `_adr_covers`, `_adr_accepted`
- scripts/tests/test_phase_exit_check.py: tests above

## Decisions
- No new plan rows. Refusing a `[` in the record's paragraph is cheaper and safer than modelling link and footnote parsing; cost: a record needs a blank line above any link and may not hold one.
- Not covered (visible, not hidden): a record inside a `$$` math block shows as garbled math text.

## Tokens or cost
Unknown.

## Next step
Sam to re-check #530 at the new head.
