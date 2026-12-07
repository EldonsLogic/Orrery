# Session log: sec-031-address-hash-key

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5 (advisor: Opus, read-only)
Plan IDs: SEC-031

## Summary
Added the per-tenant email suppression address-hash key (`addressHashKeyId`, HMAC-SHA256) to the secrets inventory as `S27` (proposed id): scope, readers, yearly and on-exposure rotation, re-keying without losing suppression.

## Files touched
- docs/security/secrets-management.md: inventory row S27 after S26.
- contracts/connector-email.md: section 7 "Address-hash key" now links the S27 entry instead of naming a follow-up row (text only, no schema change). The row text says section 6; the paragraph is in section 7.
- docs/PLAN.md: SEC-031 done.

## Task trail
- Coordinator dispatch (row-audit.md, SMALL-NOW PR 3).
- Advisor (Opus, read-only) before done: row meets every part, no contradiction with the contract. Applied: tenant-deletion destruction (Medium), rotator and incident lead, backups, exposure logging, threats cell. Not applied: re-hashing an address-only entry when the address is seen again; the contract does not allow it yet, so it is left to DSC-026.

## Decisions
- None new; follows the rotation rules already in connector-email.schema.json `x-validator-rules`. S24 is unused in the inventory; the number stays a proposal for the coordinator, like S25 and S26.

## Tokens or cost
Unknown.

## Next step
DSC-026 (email connector service) implements the key and rotation job.
