# Session log: gov-092-f1-f2-fix

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-092

## Summary
Fixes F1 (Medium) and F2 (Low) from Sam's fix-check on #530 (reviews at `12d7c25c` and `f37f5c0e`), as Sam proposed them, with his six F1 cases and the U+2028 case as tests.

## Files touched
- `scripts/phase_exit_check.py`: F1 (a) `SIMPLE_LINK_DEST` no longer accepts a backslash, so `\)` does not close a link destination; (b) `_opener_may_be_taken` is also True while a bare URL or `www.` autolink or a full reference link's second bracket pair is still open; (c) no span opener on a line that holds a pipe (GFM splits table cells first); (d) once a span with a closer is declined, no further opener is taken until the paragraph ends. F2: `_adr_accepted` splits the live text on the newline character only, so a U+2028 or form feed inside the exclusion line no longer hides a qualifier.
- `scripts/tests/test_phase_exit_check.py`: the six F1 cases (1, 2, 2b, 3, 4, 5) must report HTML; the U+2028 and form-feed cases join the parametrised exclusion test. All eight fail on the old code.

## Corrections to earlier logs
- `docs/log/2026-12-07-eldon-claude-code-gov-092-inline-span-fix.md` (Still open, first bullet) says ADR-0076 is Proposed. It is Accepted (`docs/decisions/ADR-0076-phase-1-module-scope.md` Status line).

## Decisions
- None. The fixes are the ones Sam's review wrote out.

## Still open (founder action, not code)
- `pr-log-gate` stays red until #512 merges (route 1, chosen by the partner): merge #512 with a merge commit, retarget #530 to main, rerun CI.
- `docs/GATES.md:26`: the partner's written agreement is still owed (RULES 48).

## Tests
`scripts/tests/test_phase_exit_check.py`: 145 passed.

## Tokens or cost
Unknown.

## Next step
Sam re-reviews GOV-092 at the new head; then route 1 for #512 and #530.
