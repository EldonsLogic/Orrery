# Session log: cmp-047-sam-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code
Plan IDs: CMP-047

## Summary
Fixed Sam's round 1 review of #490: scheduleRef only on accountant-boundary moves (rollback carries none), check_upgrade runs ADR-0071 items 2 and 3.2, fail-closed floor, floor equivocation and pinSeq rules, assumption 14 moved above the changelog, README 0.5.0, reference helpers extended with tests, check_contracts.py now covers change-record, registry-row and floor, nits.

## Files touched
- contracts/country-pack-store.md, contracts/country-pack-floor.schema.json, contracts/country-pack-registry-row.schema.json, contracts/README.md
- contracts/tests/test_country_pack_contracts.py, scripts/check_contracts.py (shared path, Sam named it in finding 6)
- docs/decisions/ADR-0084-country-pack-pin-side-fields-owned-by-the-control-plane.md

## Decisions
- indexDigest is verified at write time by the control plane; PinSource shape unchanged. Whether PinSource also returns it is left open for Eldon.

## Tokens or cost
Not recorded.

## Next step
Sam fix-check; Eldon decision on the PinSource indexDigest question.

## Update: PinSource returns indexDigest (Eldon decision, 2026-12-04)
Done: `PinSource` returns `{siteClass, pin, minIndexSeq, indexDigest, cohort}`; loader-side `index_equivocation` when the verified index at `minIndexSeq` has another digest, `registry_unavailable` on a missing or malformed value (reference helpers and three tests first, then floor schema rules, store doc assumption 14 and changelog, ADR-0084 decision line, check_contracts guard). ADR-0071 (Proposed, outside this PR's paths) not edited: amendment wording proposed in Q-755 for Sam. Paths added beyond the PR: docs/open-questions.md only.
