# Session log: web-062-long-name

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-062

## Summary
A company name of 121 to 200 characters passed the interview but not the instantiator (120), so the demo chat dead-ended on "Restart the demo host". The demo host now asks the question that a validation error names again. Merged main into PR #751 (conflict in `docs/open-questions.md`, both rows kept) and recorded Eldon's answer to Q-896. A worker subagent of the coordinator; no subagents of its own.

## Files touched
- services/studio/apphost.py: when the draft is not ready, map `validation_errors` to the question they name (shared `_question_for`) and ask it again.
- services/studio/tests/test_apphost.py: a 150-character name case in the refused-draft test (failed first).
- services/studio/apphost.py, apphost_labels.json (round 2): an over-long company name also gets `refused_name_length` (en, ar) naming the instantiator's `MAX_NAME`; `_build` returns (blueprint, question, error) and its docstring says so.
- docs/open-questions.md: Q-895 from main kept next to Q-896; Q-896 marked answered ("Accept, local only").

## Decisions
- Q-896 answered by Eldon 2026-12-16: the local demo token is an exception for local use with synthetic data only; a hosted preview still waits for the gateway cookie session.

## Checks
- New case failed first, then the studio tests pass (132 passed, 3 skipped); round 2: Arabic limit test added, failed first, then 133 passed, 3 skipped. Discovery tests not run here (missing local test dependencies).

## Tokens or cost
Unknown.

## Next step
Different-model re-review of PR #751 at the new head.
