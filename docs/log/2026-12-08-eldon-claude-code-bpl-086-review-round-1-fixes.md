# Session log: bpl-086-review-round-1-fixes

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-086

## Summary
Fixed the partner's round-1 review findings on #598 (reviewed at 4bd21307; head before this session b1335ccf). Renumber: the ADR of this PR, written as ADR-0101 in the two 2026-12-07 logs of this PR, is now **ADR-0106** (`ADR-0106-compiled-artifact-certification-binding.md`). 0101 is held by #588, 0104 by #512 (`ADR-0104-sa-ae-excluded-from-sold-scope-until-release.md`, opened 2026-12-04, so the review's suggested 0104 was not free), 0105 by #601; 0102 and 0103 are on main. Every ADR-0101 in this PR outside the logs now reads ADR-0106; the old logs are left as written. The partner's ERP-046 row in docs/PLAN.md changed by the ADR number only.

## Files touched
- docs/decisions: ADR file renamed to ADR-0106, INDEX row moved after ADR-0102 (number order).
- contracts/engine-adapter.md: 4.4 states that the pre-binding refusal covers rollback (an applied 0.1.0 or 0.2.0 forward artifact on production can no longer be rolled back once binding is required; the way back is a new bound forward artifact); ADP-C-075 names the four operations and the harness extension; 15.1 adds `requires_binding()` (default False); 0.3.0 changelog names it.
- services/blueprint/adapter/harness.py, README.md: `requires_binding()` on AdapterHarness (False) and FakeHarness (the adapter's flag, kept by `without_test_hooks()`).
- services/blueprint/tests/adapter/test_adp_binding.py: ADP-C-075 on the shared `h` fixture over plan, preview, apply, rollback; the same four on a fake with `require_binding=True`; the rollback-after-apply case (production refused, sandbox accepted); inverse-part schema variants.
- services/blueprint/tests/compiler/test_cmp_props.py: a bound compile (fake's own artifactSchemaVersions) round trips: initial build, change, rollback.
- evals/tests/test_e2e_rehearsal.py: the rehearsal's fake requires binding.

## Decisions
- 4.4 rollback: kept the current behaviour (rollback refused). The choice is the partner's (owner of the real adapter); asked in the PR comment, alternative is an exemption for a forward artifact in the site's applied history.

## Tokens or cost
Unknown.

## Next step
Partner re-review and formal approval of #598 (Tier 3). Merge order with #476 is in the PR description.
