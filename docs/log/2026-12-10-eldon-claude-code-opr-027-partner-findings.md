# Session log: opr-027-partner-findings

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / sonnet-5.5 (advisor consulted)
Plan IDs: OPR-027

## Summary
Fixed the partner's review findings on PR #633 (head 78f5e8e5): M1 and L1 to L4, tests first. No new plan rows; OPR-027 stays `doing`.

## Delegated tasks
- None.

## Files touched
- services/operate/agui/outbox.py: L1, a resolver error is logged by type only. L2, a badly shaped event is skipped, counted and alerted like a resolver failure; a page with no usable sequence is not read again in the same call. L4, noted in the module docstring.
- services/operate/tests/agui/test_outbox_faults.py: new, 15 tests, all failing before the fix. `services/operate/tests` after it: 1694 passed, 1 skipped.
- docs/decisions/ADR-0097 (still Proposed): M1 and L3, item 8 adds bounded retry, non-blocking rate-limited alert hooks, and timeouts with the load measurement as switch-on conditions. L4, in Consequences.
- After the delta review of 11cff0f4, Low A: services/operate/agui/outbox.py and updates.py log a failing alert hook by type only, so the chained resolver or authorizer error text stays out; one test each.

## Decisions
- See ADR-0097 item 8. L5 (PR size) is not acted on.

## Tokens or cost
Unknown.

## Next step
Delta review of PR #633. The OPR-027 row text still describes the old thread-per-stream design. Before the endpoint is switched on: every condition in ADR-0097 item 8.
