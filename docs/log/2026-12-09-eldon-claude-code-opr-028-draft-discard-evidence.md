# Session log: opr-028-draft-discard-evidence

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-028

## Summary
OPR-028 (Tier 3): a draft discard (`cancel_draft`) that can post is now R3 by default; it is R1 only for an entity whose L0 registry carries `draft_discard_evidence` (`posts_nothing: true` plus a reviewed `basis` reference). Generator and checker read the same evidence. Malformed evidence refuses the set.

## Files touched
- services/operate/toolapi/policy.py: stock and ledger `cancel_draft` R1 to R3; `DRAFT_DISCARD_EVIDENCE_RISK`, `DRAFT_DISCARD_EVIDENCE_KEYS`; Q-107 comment updated.
- services/operate/toolapi/classify.py: `transition_risk(..., discard_evidence=False)` floors a pure discard to R3 when it can post, R1 with evidence; evidence never rescues a posting or reversal name. `Policy` loads and validates `draft_discard_evidence` (TAPI-REGISTRY-001 on any malformed entry).
- services/operate/toolapi/generate.py, check.py, __main__.py: pass the evidence; docstrings.
- services/operate/tests/toolapi/test_draft_discard_evidence.py: new tests written first (22 of the first 35 red before the change), plus end-to-end cases for a plain entity with and without the registry ledger flag.
- services/operate/tests/toolapi/test_toolapi.py, test_toolapi_security.py: the R1 assertions now expect R3, and R1 only with evidence.
- docs/decisions/ADR-0111-draft-discard-r3-default-registry-evidence.md (Proposed) and its INDEX row: needed because `contracts/tool-api.md` states `cancel_draft` is R1 and that the registry never lowers.
- contracts/tool-api.md 0.3.3 to 0.3.4 (Registry and Transitions paragraphs), contracts/README.md row 3, contracts/tests/test_tool_api_draft_discard.py (new, red first): the contract wording, done in the same PR at the coordinator's request.
- docs/PLAN.md: OPR-028 done.

## Decisions
- ADR-0111 (Proposed) records the partner decision of 2026-12-06 (OPR-028 row, Q-107). Reading used: plain entities with no ledger effect keep R1 for a draft discard (nothing can post); the floor applies whenever the effective ledger flag is true.

## Checks
- services/operate/tests, evals/tests: 2240 passed before the end-to-end tests were added; toolapi 319 passed after. services/blueprint/tests: 3662 passed. contracts/tests: 1144 passed; check_contracts OK. Eval catalogue snapshot unchanged (it lists no posting-class draft discard).
- Nothing on main signs or enables a stored tool set yet (signing is the OPR-021 remainder), so the flip lands before that.

## Tokens or cost
Unknown.

## Next step
- The stale Q-107 interim note in docs/open-questions.md (not an acceptance point of OPR-028).
- PR #468 (PLT-036) also bumps the Tool API, to 0.4.0; whichever merges second carries both.
- QA-021 re-point slice: pass the evidence flag when it calls `classify.transition_risk` (defaults to false, fail closed).
