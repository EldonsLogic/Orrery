# Session log: cmp-046-party-facts-bench

Date: 2026-12-29
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder, sub-agent of the coordinator); advisor consulted
Plan IDs: CMP-046

## Summary
CMP-046, PR #1161: the real-bench check was red because the ERP-014 probe's refusal case was not real: on save the engine fills a blank customer and company address with an address linked to the record, and the probe's customer has one. The case now uses a customer with no address at all, and checks that the invoice is refused at posting with `uae_buyer_details_missing` (and not `uae_supplier_details_missing`, as the company address is filled from the UAE company's own), stays a draft without a copy and writes no ledger line. Bench run here with the repo's own runner (longer time limits in a scratch wrapper outside the repo, own compose project, stack and image removed after): exit 0; the ERP-014 live layer ran 7 tests, all OK, and every other phase passed.

## Files touched
- `apps/engine/change_engine/change_engine/tests/erp_014_bench_probe.py`: `_check_refused` only (test code, no product code).
- `docs/decisions/ADR-0183-uae-party-facts-as-built.md`: the answers line says which sentences rest on the card text and not on the public comment (the rounding refusal too) and what of point 5 is answered; the engine fills a linked address on save, so "no address" means no address linked to the customer; the URL and access date of the UAE source as the compliance doc has them.
- `docs/decisions/INDEX.md`: the ADR-0183 row says what the code does now (refused at posting, the draft warned).

## Decisions
- None. The two open questions of ADR-0183 (no TRN, no customer address) stay open for both founders.

## Tokens or cost
Unknown.

## Next step
CMP-046: Eldon's line-by-line read of #1161 (ADR-0031) once the real-bench check is green.
