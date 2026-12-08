# Session log: sec-030-tenant-id-grammar-adr-0099

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: SEC-030

## Summary
Folded the proposed SEC-036 (#577) into SEC-030 on PR #519, per Eldon's decision on 2026-12-07 to add no new row. The audit-store port's tenant id grammar now matches ADR-0099 1.1 to 1.3: the whole string must match `t_[a-z0-9][a-z0-9_]{1,59}[a-z0-9]`, and anything else is refused, never normalised. ADR-0092 3.2 records the alignment. A carve-out was rejected because no port caller needs an id outside 1.1, and the platform chain already sits outside the pattern (3.3, Q-768).

The known-answer vectors and the pinned chain moved from `t-a`, `T-A`, `tenant.sa:01` and `TENANT.SA:01` to valid ids. Their hashes were recomputed by a separate `hashlib` script, which reproduced the old hashes under the old ids first. The same script was then checked against the port. The conformance suite adds the refused and accepted tenant id cases.

## Files touched
- services/control-plane/auditstore/ports.py: `_TENANT_RE` is now the ADR-0099 1.1 grammar, and the docstring is updated.
- services/control-plane/auditstore/conformance.py: new tenant ids, recomputed vector hashes, refused-id list, the new length and `__` bounds test, and the rewritten case/suffix test.
- services/control-plane/tests/auditstore/test_fake_conformance.py: tenant ids `t_acme` and `t_beta`.
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: 1.5 wording, 2.6 tenant `t_vectors` and new hashes, 3.2 grammar, contract-pattern relation and test.
- docs/PLAN.md: the SEC-030 row text names the folded scope. Status stays done, and no row was added.

## Decisions
- No carve-out: the audit store follows ADR-0099 1.1 to 1.3 (ADR-0092 3.2). The coordinator relayed the scope widening and the decision to keep SEC-030 `done`.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #519 (SEC-030). The SEC-008 row still mentions case-sensitive tenant ids; that is outside this scope and has been left unchanged.
