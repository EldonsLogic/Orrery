# Session log: web-062-practice-ask-pages-join

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
`main` at `c9abf4590` is taken into #1038. #1069 had changed the same line of Home and the words the server uses for a paid invoice.

## Files touched
- `web/app/src/components/home/HomeScreen.tsx` (in the merge `0d24d1679`, solved by hand): the links of Home hold `/records/` of `main` and `/reminders/` of this branch.
- `web/app/src/components/practice/Ask.fixture.json`: written again by `fixture_text` of the server's test. `state_entered` says "تم سداد جزء منها" now, as the server does since #1069. `chosen_which` is new. The other 22 are the same.
- `services/studio/tests/test_practice_ask.py`: the new example, an AI's pick of "the state of a document", where the visitor has to choose the document.
- `web/app/src/components/practice/Ask.test.tsx`: the test of the line "An AI picked this question" uses that example. Before, it used a pick that the server can't return.

## Decisions
- None.

## Checks
- `services/studio`, the practice tests: 3,744 pass.
- Web: 132 files, 3,757 unit tests, 280 of the scripts, 13 of the theme; types and lint clean. English and Arabic messages hold the same 3,044 keys.
- The condition behind the line taken out in two ways: the repaired test turns red both times, in both languages.
- Against `main` the change of this PR is the same before and after the merge, in all 29 files but for the one line of Home.
- `check_docs`, `check_repo_hygiene`, `check_plan_independence`: OK.
- `merge-bookkeeping` stays red: `HomeScreen.tsx` is outside the files it accepts, and older merges of this branch fail it too. The merge needs a read.

## Limits
- Not run here: the builds and the bundle check. Not checked: a browser, a real service behind the pages, the Arabic by a native speaker.
- `docs/decisions/ADR-0141-online-judge-demo.md`, line 121, still says that the hiding of supplier and item names is not built. That file is not in this PR.

## Next step
WEB-062: a read of `0ad7919b7` to the new head by another model.
