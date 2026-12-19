# Session log: erp-028-activation-adr

Date: 2026-12-19
Author: partner
Tool and model: claude-code / Opus 5.5 (author); advisor Opus 5.5
Plan IDs: ERP-028

## Summary
Wrote ADR-0137 (Proposed) for ERP-028 slice S2: how components are switched on and off at runtime, and how trading pack calls run, commit and recover. Documents only; nothing was built or run on a bench.

## Files touched
- docs/decisions/ADR-0137-runtime-component-activation-and-pack-calls.md: new, Proposed
- docs/decisions/INDEX.md: its line
- docs/open-questions.md: Q-919 (should support ever be able to switch the pack on)
- docs/log/2026-12-19-partner-claude-code-erp-028-activation-adr.md: this log

## Decisions
- Recorded as given: the partner's "9. A" on card 9 of 2026-12-19 (five rules), and Eldon's "A: agreed, `component.enable` goes first (ERP-028)." on #674, which covers the order only.
- Everything else in the ADR is a proposal. Three proposals differ from the slice plan:
  - Operation identity is a row committed with the engine write, not a lookup by natural key, because ERP-029 accepts `applied` only with the exact request id and payload hash.
  - The trading id enters the production registry after the bench tests (S8), not in S7.
  - A repeated idempotency key is refused as a replay, and a worker death at any point in an apply ends `recovery_required`. That is what the code does today.

## Tokens or cost
Unknown.

## Next step
Founder acceptance, Eldon's line-by-line record and a RULES 42 review by a different model. Then S2b and S4 (ERP-028). The number is ADR-0137 because open PR #879 uses ADR-0136; the PLT-011 decision takes the next free one.
