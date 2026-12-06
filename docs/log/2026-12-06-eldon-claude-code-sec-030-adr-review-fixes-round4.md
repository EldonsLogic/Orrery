# Session log: sec-030-adr-review-fixes-round4

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-030

## Summary
Merged the base `sec-030-audit-store-port` into #519 and fixed the six open findings of the partner's fix-check at 8182c0b8 in ADR-0092 (Proposed); every earlier finding was already marked fixed or answered by the partner's own rounds.

## Files touched
- `docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md`: 3.3 lists the platform intent's `event_hash` in the tenant entry and keeps platform `seq`, heads, `prev_hash` and exports away from tenants (6.6 step 2 no longer carries the platform `seq`); 4.3 refuses tenant creation until export 1 is written and read back; 4.6 takes the tenant list from the identity registry plus the exports; 6.6 closes every intent with exactly one "abandoned" or outcome record, retries a failed outcome append, alerts on an old intent with no closing record, removes the tenant-chain emergency exception (fail closed) and names the dual-write fault tests; 6.1 runs them; 6.8 gives the recovery statement's fields in 4.3's terms and puts recovery keys outside the routine newer-key rule.
- `docs/open-questions.md`: Q-801 (fail-closed emergency path when the platform chain is broken; needs both founders).

## Decisions
- Default written into ADR-0092 6.6: no staff action while the platform chain is broken (fail closed); open for the founders as Q-801.

## Checks
- `scripts/check_docs.py` 0 errors; `check_repo_hygiene.py` OK; `services/control-plane/tests/auditstore` 39 passed (unchanged code, after the base merge).

## Tokens or cost
Unknown.

## Next step
- Eldon's line-by-line review of this delta (Tier 3) and the RULES 42 security review; founders answer Q-801.
