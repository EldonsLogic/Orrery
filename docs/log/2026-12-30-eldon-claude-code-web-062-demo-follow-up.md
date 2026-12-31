# Session log: web-062-demo-follow-up

Date: 2026-12-30
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
What the merged demo chain (#1093, #1087, #1083) left open is on one branch: the later commits of the installed demo, the Lows of the join reads, and the report filters that nothing enforces.

- **Demo commits e89a0aa1..f2007333.** Three were missing and are cherry-picked with their logs: 8e9987cdc, 625eb63d1, f20073336 (a sentence about the chat itself). Of 0cfe5a169 only the end day in the runbook was missing (1 June 2027). The content of the other nine is on `main` through #1036 and #1038, but for two logs that tell of joins on the demo branch only (dcb7a4f39, 33bb8e896); they stay there.
- **#1093:** a VAT number from before the country is asked for again when a plan there needs one of another length (Egypt, Saudi Arabia, the UAE). In Qatar it stays with the answers and the review says it is not used, as before. "TRN 123456789" or "CR 1010123456", with nothing but its own name in front, is read as the number on its own. Tests hold the sentence guard for Egypt and the refused version in the memory of accepted plans (Low C).
- **#1083:** the made-up person `staff-fixture-8` is Nadia Aziz / نادية عزيز, the Arabic line on tool loans is a statement, and a test holds the names in the approvers' row.
- **#1087:** the runbook says what the try on GitHub runs and what the run of 2026-12-26 has shown. A sign-in, restart or sign-out that the front door turns away with its own page reads "busy". The "&&" in the try is held by a test.
- **Demo build check:** it reads every exported page but ten named ones without company data.
- **Report filters:** out of the trading template (six reports), its fixture copy (six) and the example Blueprint (one). The assistant's report tool no longer offers these arguments either.

## Files touched
- `services/discovery/interview/free_text.py`, `agent.py`; `services/studio/` (chat, labels, prompt, runbook, tests)
- `services/blueprint/tests/test_accepted.py`, `tests/registry/test_report_library.py`, the fixture and its compiler snapshot, the expected artifact, the hash in `test_cmp_link_order.py` and `tests/adapter/golden_export_hashes.json`
- `services/discovery/templates/trading-distribution/blueprint.template.json`, `contracts/examples/blueprint-trading-minimal.json` and the six `compiled-artifact-*` samples sealed over it
- `services/operate/tests/toolapi/test_toolapi_security.py` (one test brings its own filter)
- `web/app/src` (names, factory fixture, demo API, tests, two regenerated fixtures), `web/app/messages`, `web/scripts/check-demo-gate.mjs`
- `docs/decisions/ADR-0175` (Proposed: header), `INDEX.md` (row of ADR-0174)

## Decisions
- None. ADR-0174 is accepted, so its "Open question" stays as written; its INDEX row and Q-989 carry the answer.
- Kept, because they are applied: the branch filter of a report saved in the chat (ADR-0168) and the filters of marketing segments (`BP-MOD-006`).

## Checks
- `services/studio/tests` without the practice files: 3,150 passed (in three runs on the final code). The first whole run had one red test: the VAT rule dropped a number in Qatar that the review keeps and marks. Corrected in a commit of its own.
- `services/studio/tests`, practice files: 4,126 passed.
- Discovery (its five test folders) and `services/datasets/tests`: 4,149 passed, 5 expected failures.
- `contracts/tests` and `services/blueprint/tests` without the three folders below: 8,321 passed. Compiler and its snapshots: 638 passed and one red (the recorded hash in `test_cmp_link_order.py`); recorded again after the steps were compared, 25 passed. Adapter: 386 passed on the stand-in, on `make_harness` and on `make_frappe_harness`.
- `services/operate/tests`: 7,513 passed, 158 skipped, one red: `test_t10_report_filter_without_field_is_coded` added its bad filter to the list of the fixture. It now brings its own list (red when the rule is taken out); the tool API tests ran again, 1,765 passed.
- `evals/tests`: 936 passed, 22 expected failures. `services/control-plane/tests/blueprintmigration`: 90 passed. Eight test files of the engine app that read these files: 157 passed, 33 skipped.
- Web: 142 files with 4,139 tests, 292 script tests, lint and typecheck green. The demo build stopped at its own check, because `/design-system/` was not on the list of pages without company data; with it on the list the check passes on that same export (137 pages). The whole build was not run again.
- `pnpm test` ends with exit 1 on this machine, because its Node does not take a folder in `node --test scripts/`; the script tests were run by file.
- Red without the fix: each fix was taken out once and at least one test turned red. With the code of `main`, 99 of the 377 tests in the three files of the cherry-picked commits are red.
- `check_docs` (one old warning), `check_repo_hygiene`, `check_plan_independence`, `check_contracts` (32 schemas), `check_licences`, `check_licence_inventory`, `scan_secrets`, `check_lanes`: OK.
- Not run: Docker, a real AI, a browser.

## Limits
- The AI is a stub in every test; no test shows what a real AI answers to the new prompt. The new Arabic was not read by a native speaker.
- At the VAT question in Egypt, nine digits behind the name of another number ("TEL 123456789") still hear "I can only store one with 9 digits". Nothing is stored.
- Older Lows that were not in this task are open: `apphost.py:157`, `decide.py:58-64`, ADR-0124 line 15, the heading of ADR-0139, Q-985 and Q-986.

## Tokens or cost
Unknown.

## Next step
WEB-062 stays open. The partner's side can switch on the refusal of report filters (BPL-033 slice C2, Q-961).
