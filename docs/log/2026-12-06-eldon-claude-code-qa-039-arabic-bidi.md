# Session log: qa-039-arabic-bidi

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-039

## Summary
QA-039: added the 60-case arabic_bidi eval set (mixed direction, digit shapes, bidi controls, Hijri dates) and its offline tests; oracle scores 100%, null 0%.

## Files touched
- evals/sets/arabic_bidi/ (cases.jsonl, thresholds.json, README.md): new set
- evals/tests/test_arabic_bidi.py: 21 tests incl. strict echo, mod-97 and scorer-gap checks
- docs/PLAN.md: QA-039 set to doing
- docs/log/: this log

## Decisions
- None. Finding: the harness answer scorer folds Arabic-Indic digits, so shape is not scored; a strict check lives in the test, a scorer fix needs its own harness row.

## Advisor
Opus review found: valid IBAN checksums (fixed, test added), phone ranges (dummy pattern, caveat noted), scorer limits understated (README and tests now state them), dead reversed-text guards (removed), KWD locale (set to ar).

## Tokens or cost
Unknown.

## Next step
Native-speaker review of the set; harness row for shape-aware answer scoring; set QA-039 done after merge.
