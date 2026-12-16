# Session log: bpl-017-promotion

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-017

## Summary
Built the BPL-017 promotion step: a verified staff reviewer who is not the requester turns a sandbox draft into a candidate component, bound to the hashes the reviewer saw; every outcome audited, fail closed.

## Files touched
- services/blueprint/factory/promotion.py: new `Promoter.promote()` (codes PRM-001 to PRM-008).
- services/blueprint/factory/scan.py: non-blocking open plus fstat regular-file check.
- services/blueprint/tests/factory/test_promotion.py: tests written first (no reviewer, reviewer is requester, changed after review, success audited, double promotion, sink failure, root in repo).

## Decisions
- A candidate keeps `certification.level: draft` (tests never ran, FAC-012; no INF-014), lives in a caller-given candidates root outside the repo, never `components/`.
- Requester and hashes come from the trusted `drafted` audit record looked up by the caller; `draft.json` in the sandbox must equal it.
- Within ADR-0065 item 7; no new ADR.

## Delegated tasks
- Advisor (Opus): approach check before code.
- Security review (Sonnet, different model): 0 High, 2 Medium, 8 Low. Fixed: agent or delegated principals refused (M1); one atomic move of the whole candidate and stale temp sweep (M2); empty folders refused (L3); Cf characters dropped before the self-review compare (L4); cleanup errors guarded and recorded (L5); FIFO-safe non-blocking open with fstat in `scan.copy_component` (L7); candidates root may not overlap the sandbox (L9); per-request Promoter and trust-only-the-audit-record documented (L6, L10). Not changed: L8 (manifest bound by parsed value, as the drafter records it).
- Tests: services/blueprint/tests 4134 passed; repo hygiene OK.

## Tokens or cost
Unknown.

## Next step
BPL-017: link from an approved BPL-016 record, i18n labels for the codes, host adapter that builds the reviewer principal from live claims; raising the level waits for INF-014 and CI.
