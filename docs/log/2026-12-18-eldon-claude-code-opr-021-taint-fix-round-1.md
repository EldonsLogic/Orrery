# Session log: opr-021-taint-fix-round-1

Date: 2026-12-18
Author: eldon
Tool and model: claude-code (Claude Opus 5.5, worker for the coordinator)
Plan IDs: OPR-021

## Summary
Fix round 1 on PR #830 (Tool API 0.6.0, ADR-0132): contract text for the partner's review (M1, M2, L1 to L5) and the RULES 42 security review (M3 as Low, new N1). No gate logic changed; `toolapi/calls.py` already refuses every case the new text names.

## Findings and what was done
- M1 (tainted human R3/R4 liftable by a recorded approval): fixed. 4.1 now refuses a tainted human R3 or R4 call outright; ADR-0132 item 3 matches.
- M2 (source of a human `tainted=false`): fixed. 4.1 and ADR item 1 take it only from the server-side thread taint state (prompt-injection-defence 2.4 item 4, PI-009), never a client field; thread taint does not clear on a later turn.
- N1 (`propose: true` with a tainted call): fixed. 4.1 and new ADR item 8: outright refusals (tainted human R3/R4, tainted `approval.decide`) are refused with `propose: true` too, and an approval from a tainted call stores and shows the taint. No code reads `propose` yet.
- L1: fixed. One bullet per refusal; the error code `approval_required` is named, with a line that it names the stop only for outright refusals.
- L2: fixed. Test cases for `effects.export` = `None` and a non-boolean, a mixed-case `.EXPORT` name, and agent `approval.decide` (tainted and clean).
- L3: fixed. The contracts test loads `services/operate/toolapi` by file path under a private package name; `sys.path` is no longer changed.
- L4: fixed. Stale comments in `calls.py` (`_gate` docstring) and `test_tool_calls.py` now cite 4.1 0.6.0 and ADR-0132.
- M3 (contracts suite skipped for a code-only change): recorded, not fixed here. `.github/` is outside this round's paths, and the security review showed `services/operate/tests/toolapi` already pins `_gate` (three mutations each failed those tests).
- L5 (PLAN row OPR-021 and Q-900 text): recorded, not fixed here. `docs/PLAN.md` and `docs/open-questions.md` are outside this round's paths; the reviewer asks for the update when this merges.

## Files touched
- contracts/tool-api.md: section 4.1 (default source, propose, split refusal bullets) and section 10 summary line.
- contracts/tests/test_tool_api_taint_rule.py: new text pins, L2 cases, load by file path.
- docs/decisions/ADR-0132-tainted-human-calls-by-risk-class.md: items 1, 3, 7 and new item 8 (ADR still Proposed).
- services/operate/toolapi/calls.py, services/operate/tests/toolapi/test_tool_calls.py: comments only.

## Tests run
- `contracts/tests` (Python 3.12): 1362 passed.
- `services/operate/tests/toolapi/test_tool_calls.py`: 637 passed.
- `scripts/check_docs.py`: 0 errors, 1 warning (an old log's broken link, not from this PR). `scripts/check_repo_hygiene.py`: OK. `scripts/check_lanes.py`: OK.
- M3 gap check: `services/operate/tests/toolapi/test_tool_calls.py` already covers export as `None`, non-boolean and case-insensitive (lines 918-935), so no operate test was added.

## Decisions
- None new; ADR-0132 (Proposed) amended in its own PR.

## Next step
- OPR-021: Eldon's line-by-line review and re-review of PR #830; on merge update the OPR-021 row and Q-900 (L5), and consider selecting `contracts/tests` in CI when `services/operate/toolapi/` changes (M3).
