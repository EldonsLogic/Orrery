# Session log: plt-034-lbl-delta-pipe-g

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: PLT-034, PLT-048

## Summary
Line-by-line delta of #473 since the last review (round 3 commits 8768a1a3 and 2954da93), with an independent read. Fixed: a request could stay in applying when the failure audit also failed; the original apply error is kept; an applied change is no longer reported as denied when the applied mark fails; the founder list read is inside the notify guard; the audit detail starts with requester and approver. Follow-up row PLT-048 for lease-based reclaim and a real compare-and-set on unrestricted staff fields.

## Files touched
- services/control-plane/identity/service.py: apply failure and mark handling, detail order
- services/control-plane/tests/identity/test_plt034_round3.py: four new tests
- docs/PLAN.md: PLT-048

## Decisions
- None beyond ADR-0085.

## Tokens or cost
Unknown.

## Next step
Partner re-review; PLT-048 after merge.
