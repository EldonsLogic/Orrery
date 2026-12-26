# Session log: bpl-025-recovery-required

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-025

## Summary
The engine adapter contract says that `recovery_required` also covers a site whose saved state cannot be read, as the partner's #1047 returns it (contract 0.4.1, ADR-0171 Proposed, Tier 3). Text only.

## Files touched
- `contracts/engine-adapter.md`: principle 6, 5.2, the tables of 5.6, 5.6.1, new 5.6.5, the error table, changes
- `contracts/README.md`: version 0.4.1
- `docs/decisions/ADR-0171-recovery-required-covers-a-damaged-state-copy.md` and the index

## Decisions
- ADR-0171 (Proposed): widen the code, no new code. BPL-025 is `done` and is the row that owns this contract; the plan is unchanged.

## Review round 1
- First review and security review by claude-sonnet-5-6 at 6d7a92af: RULES 42 PASS, three Lows, all wording. Closed: the old behaviour in ADR-0171, when the block holds (only while the adapter's store has no record of the site), and the run book case that comes with #1047.

## Tokens or cost
Unknown.

## Next step
- Security review by a different model, Eldon's line-by-line review, the partner's review.
- For that review: #1047 reads the state before it checks the caller's permission, so a service without the right gets `recovery_required` for a damaged copy.
