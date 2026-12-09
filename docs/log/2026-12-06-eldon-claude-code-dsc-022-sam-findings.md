# Session log: dsc-022-sam-findings

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: DSC-022

## Summary
Fixed the partner's six findings at 556638f6: N1 send worker alone reads tokenRef and does the binding, rotation and expiry checks; M2 afterRevocation prose limited to contact or provider revokes, tenant-only re-grant case added; N2 path-secret SMS callbacks compare the account stored at connect time; N3 early statuses are parked and the dedup key is committed only when the status applies; N4 old send helper uses the capability channel and utility-only revoke rules; N5 purpose and textVersion mismatch cases added.

## Files touched
- contracts/connector-messaging.md, contracts/connector-messaging.schema.json: wording for N1, M2, N2, N3 (version stays 0.1.0, unreleased draft)
- contracts/tests/test_messaging_rules.py: N4, N5 and new tests for N1, M2, N2, N3

## Decisions
- None. Q-720 acceptance and a separate checker identity for tokenRef stay with the founders.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Partner re-review of #394 (DSC-022).
