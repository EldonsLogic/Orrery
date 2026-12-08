# Session log: sec-030-recovery-key-id-header

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Sonnet 5.5; advisor Fable)
Plan IDs: SEC-030

## Summary
Fixed the new Medium in the partner's 15:45 UTC fix-check of PR #519 (head 8cb43bbe). ADR-0092 6.8 still listed `key_id` in the shared `seshna.audit.recovery.v1` signed-bytes header, which contradicted the rule that a tenant chain's recovery statement holds no recovery `key_id` and duplicated the key ids on the platform statement. The header list now reads "export time and algorithm" and says recovery keys appear only in the platform chain statement's approver fields; the 6.8 test sentence now also asserts that a tenant statement's signed bytes have no `key_id` field. Routine `seshna.audit.head.v1` exports (4.3) keep their `key_id`.

## Files touched
- `docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md`: section 6.8 header field list and test sentence.

## Checks
- `check_docs.py` 0 errors; `check_repo_hygiene.py` OK; `git diff --check` clean; auditstore tests 41 passed.

## Decisions
- None new; follows the 2026-12-07 founder rule already in 6.8.

## Tokens or cost
Unknown.

## Next step
Partner fix-check; founder line-by-line and security approval still apply (Tier 3).
