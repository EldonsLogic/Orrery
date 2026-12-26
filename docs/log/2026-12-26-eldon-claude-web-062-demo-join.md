# Session log: web-062-demo-join

Date: 2026-12-26
Author: eldon
Tool and model: claude / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The demo branch (#950, from 3e46890a) takes in four parts, one merge commit each: #1036 at a74a0c6c, #1091 at d537d37b, #1093 at 3e0b933c, #1083 at f5b20805.

## Conflicts
- #1036: none.
- #1091, `services/studio/decide.py`, the imports: `content_digest` and `deciding` of the demo branch, `coverage` and `planned_quote` of #1091. The file is then the same as in #1093.
- #1093, the import lines of `web/app/src/demo/demo.test.tsx` and the end of the ten judges' log: both sides kept.
- #1083, `Ask.fixture.json` and `ReminderCard.fixture.json`: written again from the joined service with `fixture_text()` of their tests. `practiceParts.fixture.json` is written again with `pages_fixture_text()`. Against the demo branch before this merge only `planDigest` differs in the three files. `answers.fixture.json` came out the same.

## The rules after the join
- `online.py` (passcode, session, limits at the door), `pace.py`, `online_store.py`, `decide.py`, `owner_approval/flow.py` and `interview/catalog.py` (Emirates ID) are the files of #1093, unchanged. `online_practice.py` differs from #1093 in one comment.
- The question to the practice company (`practice/ask.py`) holds the rules of #1036 and the states of the demo branch.

## Tests
- `services/studio/tests` 6,280; `services/discovery` 3,160 (5 expected failures) and 494; `services/blueprint/tests` 4,769; `evals/tests` 620 (22 expected failures), sets and release gate passed; all other tests passed.
- Web: 280 script tests and 3,811 unit tests passed; lint, types, the build of both apps and the build of the online demo (136 pages) passed. An earlier full run beside a build and the evals had 69 failures in three files: five tests ran into the limit of 5 seconds, one of them in `practiceParts.test.tsx`, where 64 more then found an empty page. The three files alone (251) and the second full run passed.
- Not run: the image and the ten judges against it (the job `online-demo-image` does both), a browser.

## Decisions
- None.

## Next step
WEB-062: push when the coordinator says so, then #1087. Its commit 836c55d8 meets this branch in one place, `docs/decisions/INDEX.md`: the rows of ADR-0174 and ADR-0175 here, the row of ADR-0176 there; all three stay.
