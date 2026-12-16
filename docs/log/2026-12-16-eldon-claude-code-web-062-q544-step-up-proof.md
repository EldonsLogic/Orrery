# Session log: web-062-q544-step-up-proof

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-062

## Summary
The owner approval flow now requires the host's non-consuming step-up proof (Q-541, Q-544) before it seals a decision, and it records that proof in the sealed decision (ADR-0124, Tier 3). The coordinator widened the scope to `services/discovery/owner_approval/` under the "fix it in the PR where it turns up" rule. The demo's approval step is not built: the real identity service's step-up cannot run in the local demo without test-only parts (Q-897).

## Files touched
- services/discovery/owner_approval/flow.py: `decide` calls `identity.step_up_available(claims)` before any consumption or sealing; only exactly True passes (otherwise OA-003 `step_up`); every decision seals `stepUp: "available"`, and the fold reads a record without it as OA-009.
- services/discovery/owner_approval/ports.py, README.md: port contract and rules.
- services/discovery/tests/owner_approval/test_oa_q544_step_up_proof.py (new); support.py (fake `step_up_available`); two older tests now expect OA-003 for a session without a step-up and keep the gate-refusal path for the race case.
- docs/decisions/ADR-0124 and INDEX row; docs/open-questions.md Q-897.

## Decisions
- ADR-0124 (Proposed): identity port gains `step_up_available`; proof sealed in every decision.

## Delegated tasks
- Advisor (Opus) consulted before the approach and after the scope widened.

## Tests
- `services/discovery/tests`: 819 passed, 5 xfailed. `services/blueprint/tests/build_state`: 257 passed.

## Tokens or cost
Unknown.

## Next step
WEB-062: founders answer Q-897; then the Q-505 identity adapter (`step_up_available` plus a ticket-redeeming `resolve`) and the demo's approval step.
