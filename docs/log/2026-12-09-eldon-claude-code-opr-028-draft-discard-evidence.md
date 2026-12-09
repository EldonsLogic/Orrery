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
- services/operate/tests/toolapi/test_draft_discard_evidence.py: new, 35 tests written first (22 red before the change).
- services/operate/tests/toolapi/test_toolapi.py, test_toolapi_security.py: the R1 assertions now expect R3, and R1 only with evidence.
- docs/PLAN.md: OPR-028 status.

## Decisions
- None new. Applies the partner decision of 2026-12-06 recorded in the OPR-028 row and Q-107. Reading used: plain entities with no ledger effect keep R1 for a draft discard (nothing can post); the floor applies whenever the effective ledger flag is true. No ADR: the evidence lowers no class (ADR-0037 raise-only is about classes) and is a registry input recorded in the set's registry hash.

## Checks
- services/operate/tests, evals/tests: 2240 passed. services/blueprint/tests: 3662 passed. Eval catalogue snapshot unchanged (it lists no posting-class draft discard).
- Nothing on main signs or enables a stored tool set yet (signing is the OPR-021 remainder), so the flip lands before that.

## Tokens or cost
Unknown.

## Next step
- Follow-ups for other owners (outside this PR's paths): update the Q-107 note in docs/open-questions.md and docs/security/action-policy-table.md to say R3 default and R1 with evidence; QA-021 re-point slice should pass the evidence flag when it calls `classify.transition_risk`.
