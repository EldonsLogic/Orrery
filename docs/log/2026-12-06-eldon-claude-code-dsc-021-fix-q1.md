# Session log: dsc-021-fix-q1

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: DSC-021

## Summary
Sam's last #393 finding: a released refund reservation after a capped redraft now re-sizes the open code draft by code (cap 0 voids it, the rest stays unallocated); manual allocation is a human draft, not re-sized, its freed amount returns to the balance. New contract text in 4.2, section 11 and the 5.6 table, with a test.

## Files touched
- contracts/connector-payments.md: 4.2, 5.6 table, section 11 resize rule and manual allocation
- contracts/tests/test_payments_contract.py: resize test and doc test

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
Sam re-check.
