# Session log: opr-021-650-review-fixes

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5 (coordinator-launched agent)
Plan IDs: OPR-021

## Summary
Fixed all findings of Eldon's line-by-line review of #650 (issue comment 7567207037) in the same PR, tests first. The row stays `doing`.

## Files touched
- services/operate/toolapi/signing.py: required `expected_digest` (TAPI-SIG-007, finding 1); digest and recheck guarded, `sign_set` raises SetRefused on unencodable text (finding 2); revision and `v` must be positive integers (finding 3); docstrings name where `tenant_id` comes from (finding 7)
- services/operate/toolapi/provenance.py: `blueprint.target.hash` required and well formed, no extra keys in target or components, `packageHash` checked (finding 4); fullmatch (finding 5); publish-path requirements stated (findings 4 and 6)
- services/operate/tests/toolapi/test_signed_set.py, test_compiled_source.py: tests for each finding
- docs/decisions/ADR-0116-signed-stored-tool-sets.md, docs/decisions/INDEX.md, docs/log/2026-12-09-eldon-claude-code-opr-021-generator-followups.md: stale-revision and same-revision cases, codes 001 to 007 (finding 7)

## Decisions
- Finding 1 answered with the recommended option: a required `expected_digest` (the tenant's live set digest from the caller's own records), not a narrowed ADR.

## Tokens or cost
Unknown.

## Next step
Re-review of #650 by Eldon. Open as before: Q-104 (contract change first), Q-157/Q-162 (publish wiring, which must also compare `target.hash` and require the artifact), Q-613, Q-557, the SEC-026 key-service adapter, the `contracts/tool-api.md` note.

## Partner review round (sayegh9 APPROVE at 5c747c70, 1 Medium, 6 Low)
- Medium 1: ADR-0116 item 5, Consequences and the loader docstring now say the live revision and digest come from a record the tool-set store's writers cannot change (publish record or audit trail) or a signed record. No code change.
- Low 1: the loader and `sign_set` catch any checker failure (TAPI-SIG-005, SetRefused). Low 2 and 3: `provenance.py` matches the revision only as an integer, refuses a missing Blueprint id when an artifact is given, and checks `blueprint.id` against the schema pattern. Low 4: `canonical` uses `allow_nan=False`; the generator (TAPI-INPUT-001) and checker (TAPI-SHAPE-001) refuse instead of raising. Low 5: limits stated in `provenance.py` (artifact integrity not checked; publish must require the artifact). Low 6: contract note listed as a follow-up in the PR body (contracts/ is outside this slice). Note: an empty key id is never trusted.
- Files: services/operate/toolapi/{signing,provenance,generate,check,result}.py, tests test_signed_set.py and test_compiled_source.py, ADR-0116.
