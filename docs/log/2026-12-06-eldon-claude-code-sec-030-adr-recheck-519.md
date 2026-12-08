# Session log: sec-030-adr-recheck-519

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-030

## Summary
Independent re-check of #519 at 56ccc385 against every finding of the partner's three review rounds (6ae4daa5, 5cce8f91, 8182c0b8) plus the one-commit delta check (94709015). All earlier findings are fixed in ADR-0092 text; four small consistency gaps in the round-4 delta are fixed here.

## Files touched
- `docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md`:
  - 6.6: reconciliation required a confirmation for every tenant entry, so a two-database fault at step (3) (tenant entry written, confirmation not) failed reconciliation for ever although the attempt was correctly closed by "abandoned". Now exempted, with a named fault-at-(3) test; "closed as below" pointed the wrong way.
  - 4.6: the stale "past its first export window" rule contradicted export 1 at tenant creation (4.3). Removed. A tenant id now counts as issued only after export 1 is read back, so a refused creation cannot leave a registry id that fails the verifier for ever.
  - 4.3: the newer-key rule now says it covers routine export keys only (recovery keys, 6.8), matching 6.8.

## Decisions
- None new.

## Checks
- `scripts/check_docs.py`, `scripts/check_repo_hygiene.py`; `services/control-plane/tests/auditstore` 39 passed; the five 2.6 vectors recomputed from formula 1.1 independently (all match).

## Tokens or cost
Unknown.

## Next step
- Eldon's line-by-line review of the delta (Tier 3), the RULES 42 security review, founders answer Q-801. Base `sec-030-audit-store-port` has moved (47245a09, d8db7261); merge it before merge.
