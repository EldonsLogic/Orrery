# Session log: gov-092-lbl-delta-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-092

## Summary
Fixed eight findings of an independent review of the market-release tag guard (#530), test first: every new test failed against the previous script (24 failures) and passes now.

## Files touched
- `scripts/phase_exit_check.py`: `git()` decodes stdout as UTF-8 explicitly and a non-UTF-8 file is skipped (ADR) or reported (plan, log); `UnicodeDecodeError` is caught where only `OSError` was; `--draft` without `--tag-guard` is an argument error; `_live_text` opens a fence from the raw line (a comment in the info string no longer hides it) and splits on `\n` only after normalising `\r\n` and `\r`; `ADR_TAG_LINE` allows no indentation; both record regexes use `[ \t]*` and `[^)\n]*`; a raw HTML block (`script`, `style`, `template`, `textarea`, `title`, `<?`, CDATA) in a counted log or cited ADR is refused; `_status_accepted` needs a `Status:` line in the live text and every raw `Status:` line (also `**Status:**`, ` Status :`) must say exactly Accepted; `_adr_covers` needs one distinct stated tag for the row, equal to the head tag (`SA, SA` is refused); `tag_change_problems` needs every cited ADR file Accepted.
- `scripts/tests/test_phase_exit_check.py`: new tests for each item; the indentation test now expects refusal for 3 spaces; one test reads all 77 real ADRs and checks the status result is unchanged.
- `docs/GATES.md`: wording for the stricter record line.

## Decisions
- Fail closed on raw HTML blocks rather than model the renderer exactly. This tightens a gate criterion: both founders' written agreement under RULES 48 is still needed and is not recorded here.

## Checks
- `scripts/tests/`: 225 passed; `scripts/check_repo_hygiene.py`, `check_docs.py`, `scan_secrets.py`, `check_plan_independence.py` and the other CI scripts OK; `phase_exit_check.py --help` works.
- `--tag-guard --draft` still lists #512's newly tagged rows without records, as before; expected until #512 lands its ADR and log line.

## Tokens or cost
Unknown.

## Next step
- Founders: written agreement on the criterion change (RULES 48); Eldon's line-by-line reread of this delta (Tier 3).
- GOV-088 (#512): ADR with `Market tag:` lines plus the `Market tag change` log line.
