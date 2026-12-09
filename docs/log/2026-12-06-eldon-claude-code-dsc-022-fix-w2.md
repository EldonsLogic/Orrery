# Session log: dsc-022-fix-w2

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: DSC-022

## Summary
Fixed Sam's fix-check on #394: parked status reconciled in both arrival orders (M1), signed-callback scoping of tenant resolution (L1), unsigned or undated SMS opt-in refused by the binding helper (L2).

## Files touched
- contracts/connector-messaging.md (section 8 item 2), connector-messaging.schema.json (two x-validator-rules): park key, both-order reconciliation, sweep; signed-body rule scoped
- contracts/tests/test_messaging_rules.py: interleaving model with a careless control; unsigned and undated SMS opt-in negatives

## Decisions
- None new; open items are listed in the PR comment.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Tier 3 (consent, messaging): a different-model security review follows. test_m4 needs rfc3339-validator (not installed offline here; CI has it).
