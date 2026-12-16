# Session log: gov-092-gap-f-status-column-0

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-092

## Summary
Closed gap F from the third re-check of #530 at f6066d0d: a cited ADR whose only `Status: Accepted` sat inside a math fence in a blockquote or list item still covered a tag change, because `_live_text` only knows fences that open at column 0 to 3 with no container prefix, while GitHub hands that fence to the math renderer. `_status_shown` now counts only a status line that starts at column 0 (`Status` or `**Status`; no space, tab, `>`, `-` or `* ` prefix). A column-0 line cannot sit in a container fence.
Tests: eight new shapes (`> ~~~math`, `- ~~~math` with no closer, `1.  ~~~math` with 4-space content, `1) `, `+ `, tab after the marker, `> - ~~~math`, `> ```math`), each with `Status: Accepted` inside and a visible `State: Proposed` line; all eight failed before the fix and pass after. The `1) ` and `+ ` shapes are written with no closer, because an indented closer at 2 or 3 spaces reads as a top-level fence opener to `_live_text` and refused the ADR for another reason. One test pins that every real accepted ADR keeps a shown status. 524 script tests pass (234 phase exit tests).
Real files: 48 ADRs in docs/decisions are both `_status_accepted` and `_status_shown` before and after the fix (the third re-check counted 47 at f6066d0d; main has since added one); 0 lose their status.

## Files touched
- scripts/phase_exit_check.py: `STATUS_COL0`, `_status_shown`
- scripts/tests/test_phase_exit_check.py: the eight gap F shapes and the real-ADR check
- docs/GATES.md: the column-0 status rule and the bounded-denylist statement

## Decisions
- No new plan rows.
- The guard is a bounded denylist of known shapes where the line scanner and GitHub's renderer disagree. It is not a proof that no other shape hides a line. No further container shapes are chased in this PR; this is the fourth read that found one more shape, so the denylist stops here.
- Residual: other container or renderer shapes may still hide a record or status line; the struck-through or emphasised record (`~~x` / record / `y~~`) stays visible but reads as withdrawn; front matter at the top of a log or ADR and the final typeset math output were not checked.
- Recommendation for the owner of the next GOV row (not a plan row): replace the denylist with either (1) a positional rule: the log record and the ADR `Market tag:` line start at column 0, full-match their strict pattern and form a one-line paragraph with a blank line before and after (a column-0 line after a blank line starts a top-level block in CommonMark unless inside a top-level fence or HTML block, both already handled), with the Status and `Excluded markets:` lines kept at column 0 plus the look-above, and a file whose first line is `---` refused; or (2) the tag-change record kept in a structured file the guard reads, as `excluded_markets` already is in `docs/specs/phase-exit-criteria.json`, with rule 1 still applied to the ADR status.
- Out of scope, observed: `_adr_accepted` (#512 / QA-038, market path) accepts a `Status: Accepted` or `Approved by:` line that sits only in a reference-definition title, because both are read from raw text with no look-above; same on the old and new script. Not changed here.

## Tokens or cost
Unknown.

## Next step
Sam to re-check #530 at the new head; CI not yet seen green at this head.
