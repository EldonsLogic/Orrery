# Session log: sec-031-review-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5 (advisor: Opus, read-only)
Plan IDs: SEC-031

## Summary
Fixed the partner's round-1 review of #586 (one High, two Medium, three Low) on the `S27` address-hash key row and the email contract; merged main first.

## Files touched
- docs/security/secrets-management.md: `S27` row rewritten: no exports or tenant payload backups in any form, secret-store backup only with restore reconciliation (ADR-0038 item 15, SEC2-044); suppression service is the only reader under a per-tenant workload identity, callers audited and rate-capped, admin/use split (SEC2-019); verify-before-rehash with erased or changed contacts, chains re-hashed together, versions held while a payload backup names them, destruction after D-3 (SEC2-038); tenant deletion by `destroy_secrets` by tenant path, no retention exception; threats T14, T58. `S27` added to the SEC2-T27 list.
- contracts/connector-email.md: section 7 readers and rehash rule; section 12 names `S27`.

## Task trail
- Fix session dispatched by the coordinator for #586 (partner review 6220298530 at 7ffd513d).
- Advisor (Opus, read-only) before editing: plan is a defect fix, no founder decision; added the backup-restore rule, all callers through the suppression service with audit and rate cap, whole-chain fallback, SEC2-038 at deletion. All applied.
- Checks: check_docs, check_contracts, check_repo_hygiene, check_plan_independence pass.

## Decisions
- None new. The verify-before-rehash fallback narrows the literal rehash rule in `connector-email.schema.json` `x-validator-rules`; that string is left for DSC-026 to align (schema not in this PR's paths).

## Tokens or cost
Unknown.

## Next step
Partner re-review of #586; DSC-026 aligns the schema rehash rule string.

## Advisor before done
- Opus read-only check of 8dafe3ba: three must-fixes applied in the next commit: backup hold ends at tenant deletion (crypto-shred, data-retention section 8); legal-hold cite to data-retention section 5; section 12 "All three are C4". Should-fix applied: per-tenant service certificate issued under `S03`.
