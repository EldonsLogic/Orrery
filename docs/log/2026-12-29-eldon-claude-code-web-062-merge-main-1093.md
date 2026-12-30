# Session log: web-062-merge-main-1093

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
main (20bd0bd8d, with #981) is joined into #1093 (42eb8c70e), the first of the three merges that bring the judges' demo to main.

## Resolved by hand (the merge commit 68b354ab0; `git show --remerge-diff 68b354ab0` shows exactly these)
- `services/discovery/templates/instantiate.py`: the chain had one length for the VAT number everywhere (15), main has one for each country (#1099, ADR-0170). Main's table and its refusal for a country without VAT stand; the chain's one rule for chat and plan stays as `number_digits` and `number_fits(key, value, country)`.
- Merged by git without a conflict, but built on the length that is gone: `interview/free_text.py` (`unfit_number`, `vat_number_in`, `_registration_facts` take the country), `interview/agent.py` (`country`), `studio/talk.py` (the reply names the country's length), `studio/apphost.py` (one call). In Egypt nine digits are read on their own; in a sentence they can be a phone number (main's reason), so the chat asks for them on their own.
- Tests of the same: `test_template.py`, `test_online_countries.py` (Egypt: nine digits fit, fifteen do not; one new test for nine digits in a sentence; the test of the old wording of the question is gone, main's `test_vat_number.py` holds the new one), `test_vat_number_length_places.py` (the two places in the chat code, with their reasons).
- `questions.json`, `patient.ts`, `test_practice_ask.py` (`HEARD`): main's. `demo.test.tsx`: both imports. `en.json`, `ar.json`: the same keys in another order, main's order.
- `Ask.fixture.json`: written again with `fixture_text()`; only the plan's digest differs from main's.
- `requirements-online.txt`: made again with the command in its head, for anthropic 2.25.0 (main raised `requirements-ai.txt` to it); only that package changed.
- `licence-register.md`: both sides' rows; asyncpg as on main; the anthropic row has main's version and source and the chain's sentence on the container. `INDEX.md`, `open-questions.md`: both sides' rows, none doubled. `services/discovery/README.md`: both halves of the row, one sentence on Egypt.

## Decisions
- ADR-0174: Accepted; both founders' words for points 1 and 2 (#950, 8106020849 and 8161380391).
- ADR-0175: both founders' words, which name items 1 and 2. Items 3 and 4 were not in the question, so its status stays Proposed.

## Tests
- `services/studio/tests`: 6,975 passed and 4 failed at first. The four asked the AI for a pick about sales; since #981 such a pick is a button. The example in `test_online_answers.py` is now the VAT, or what waits for a person, and all 69 tests of that file pass.
- `services/discovery` 3,769 passed, 5 expected failures. `services/blueprint/tests` 7,488, `services/datasets/tests` 298, `scripts/tests` and `contracts/tests` 3,002 passed, 1 skipped.
- Web: 3,891 vitest tests, 291 script tests, typecheck, lint and build pass. `en.json` and `ar.json` hold the same 3,156 keys, and every key of main.
- `check_docs`, `check_repo_hygiene`, `check_plan_independence`, `check_contracts`, `check_licences` pass. `check_merge_bookkeeping` fails on this merge ("7 merge bases; resolve by hand"): it cannot judge a join that was resolved by hand. A script compared the rows: none of either side is missing, and main's are unchanged.

## Tokens or cost
Unknown.

## Next step
#1087 takes in this head, then #1083 takes in #1087. Both sides read the joins.
