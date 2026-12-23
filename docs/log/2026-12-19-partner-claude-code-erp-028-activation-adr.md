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
- docs/open-questions.md: Q-919 (should support ever be able to switch the pack on; reworded in fix round 1 as following from our proposal, not from the partner's answer); Q-920 (fix round 1: does the ban on direct database writes allow our own tracking rows, owner Eldon)
- docs/log/2026-12-19-partner-claude-code-erp-028-activation-adr.md: this log

## Decisions
- Recorded as given: the partner's "9. A" on card 9 of 2026-12-19 (five rules), and Eldon's "A: agreed, `component.enable` goes first (ERP-028)." on #674, which covers the order only.
- Everything else in the ADR is a proposal. These proposals differ from the slice plan:
  - Operation identity is a row committed with the engine write, not a lookup by natural key, because ERP-029 accepts `applied` only with the exact request id and payload hash.
  - The trading id enters the production registry after the bench tests (S8), not in S7.
  - A repeated idempotency key is refused as a replay, and a worker death at any point in an apply ends `recovery_required`. That is what the code does today.
  - A sandbox-class site on a production host is no longer registered early. The plan had S5b register the pack for dev, test and sandbox; the ADR registers it for dev and test only, and a sandbox site is refused like any other until the production entry is added.
  - The "can the person see everything" check also covers item prices. This goes beyond F5, which names volume discounts only.
  - The fixture move cannot put the pack in an initial build (fix round 1, below).
- Support, system and agent callers cannot switch the pack on. That is a proposal that follows from the mechanism, not part of the partner's answer (Q-919).

## Fix round 1 (2026-12-19)
Round-1 review and RULES 42 review by Claude Sonnet 5.5 at a1abee39: APPROVE, RULES 42 PASS, posted as a comment; no Blocker or High, M1 to M7 and L1 to L12. Fixed by Claude Opus 5.5, text only. Each finding was checked against the code; none was wrong.
- M1: the code registry holds a trusted level and plan and execute check it. M2: the undo of each step is defined, with a phase flag and a re-read. M3: the operator reads id, phase and state together; compensation rows and a repair added. M4: the reader stays read-only and the reconciler closes a key after the deadline. M5: S6 must carry refusals to the caller. M6: the lock covers pack calls only, and other writers are gated in section 8. M7: an initial build with the pack is refused at plan.
- L1 to L12: labels, scope of F4, digest and version rules, id match for disable, where `ready` is read, recovery wording, lock order, Q-920, the ADR-0027 reading, the environment definition, and the record id as customer data.

## Tokens or cost
Unknown.

## Next step
Founder acceptance, Eldon's line-by-line record and a RULES 42 review by a different model. Then S2b and S4 (ERP-028). The number is ADR-0137 because open PR #879 uses ADR-0136; the PLT-011 decision takes the next free one.

## Question number changed (2026-12-20, coordinator 212)
- The question this log calls Q-919 (who may switch the pack on) is now Q-928. Eldon's PR #882 uses Q-919 for another question. Only the number changed; no rule in ADR-0137 changed.

## Fix round 2 (2026-12-20, Claude Opus 5.5)
Eldon's side reviewed e242bf29 (Claude Sonnet 5.5, APPROVE; M1, L1 to L5). Text only. Each finding was checked against the code; none was wrong.
- M1: a change of digest or certification level counts like a version change, and section 8 gates it while rows exist. How a row moves is open: Q-929 (both founders), with a recommendation, not decided.
- L1 (and N1 of our own round 2): the repair uses a native save and covers only this operation id with phase `execute`. L2: enable writes the operation id, phase and previous values before the setting, and an undo writes its phase last. L3: the person is re-checked after the lock. L4: the ADR says that disable checks no permission of the person, and why. L5: binary key columns. N2 and N3 are fixed too.
- Q-930 was not needed: contract 4.2 already lets an agent or system caller apply on a sandbox site, and disable only takes access away.
- Q-928 answered by the partner on 2026-12-20, card 11, verbatim "11. A": support staff may not switch the pack on; the customer's own person does it. The card did not name system or agent callers, so refusing them stays a proposal. Eldon's acceptance of ADR-0137 is still open.

## Line-by-line fixes and founder answers (2026-12-23, coordinator 215, Claude Code)
Text only, after Eldon's line-by-line review at e6ab79c0 (22 items, changes on 2 and 3; items 10 and 11 open then, accepted by him later the same day).
- Item 2: the code line references into `adapter/frappe_backend.py` that he listed are now function names, because main moved the lines again.
- Item 3: the partner's answer "1. A" (2026-12-20, who may switch the pack off) is under "Founder answers" as F6 and cited in section 5.
- Item 10: Q-920 answered (a) by Eldon. Item 11: his concurrency condition is met by the lock plus the section 8 list; both recorded in the ADR.
- Q-929 answered (a) by Eldon (2026-12-20) and the partner (2026-12-23, "2. A"): a person of the customer switches the pack on again after a version or digest change. The rule is not built; section 8 still gates the change.
- Eldon's acceptance of the ADR as a whole is still open; status stays Proposed.

## Line-by-line item 5 at e600592b (2026-12-23, coordinator 215, Claude Opus 5.6)
Text only. Eldon's review at e600592b accepted everything but item 5; our check at that head (Claude Sonnet 5.5, RULES 42 PASS) found the same gap (N1).
- An enable at the registered version and digest moves an older row, also an `enabled` one; the row stores the previous version and digest (table of S5a); undo puts them back. Slice S9 builds it, with the tests named in section 8. The interim refusal is unchanged.
- L1: `persist_site_state` instead of a line range. L2: what goes beyond F6 is labelled a proposal.
