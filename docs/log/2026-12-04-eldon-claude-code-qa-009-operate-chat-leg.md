# Session log: qa-009-operate-chat-leg

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-009

## Summary
QA-009 stays `doing`. Added the Operate chat leg to the offline rehearsal (4 tests, written first): after the build reaches `live`, a real `ChatService` turn with the real runtime loop, Tool API port and metric service (`metric.query`, OPR-006) answers for the live Blueprint. Synthetic events carry the golden invoice (net 150.00 SAR, no tax); the model is a scripted fake. Asserts: the owner's turn gets 150.00 (equal to the simulated month's net sales) and never the raw event; a role without the metric gets no value; another tenant's principal sees nothing.

Still open (the real-bench sale is NOT done): the golden-path sale posted on the real engine bench (BPL-028 is done, but the bench run is gated on ERP-022 bench access). The chat events here stand in for the engine's event feed. Other earlier gaps stand (web screen WEB-027, review queue PLT-013, adapter fake target and `attachment` type).

## Files touched
- evals/tests/test_e2e_rehearsal.py: chat leg (4 tests, one extra sys.path entry for the event-stream package)

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Not measured.

## Next step
QA-009: real-bench golden-path sale once ERP-022 bench access exists; then flip `done`.

## Review fixes (2026-12-05)
Chat-leg tests tightened per review: events built from the simulated invoices; role test asserts tool not offered, no TOOL_CALL_RESULT, RUN_FINISHED; other-tenant test asserts the positive 0.00; seen() scans the whole request. Mutation-checked (crash, role leak, tenant filter, ignored sim events): each fails the named test.
