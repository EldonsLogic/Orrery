# Session log: opr-045-caller-and-ceiling

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-045,OPR-004

## Summary
Operate names its verified caller on every model call (Q-905), a run token with no data-class ceiling is refused (was PLT-045), the redaction step has bounds (was PLT-046), and a stop because an AI charge is not confirmed yet has its own code and sentence instead of "budget used up".

## Files touched
- services/operate/runtime/gateway_port.py, services/operate/agui/ports.py: `caller` and the verified token id; the session id is now the stable one from the claims (Q-609), it was the token id. The unused `agent_id` option is gone: the router refuses an agent id that the verified context does not have.
- services/operate/runtime/loop.py, ports.py, errors.py, agui_adapter.py; services/operate/agui/errors.py, chat/errors.py; web/app messages and ChatError: code `ai_charge_unconfirmed` with one sentence in English and Arabic (Arabic unreviewed, ADR-0033), sent as a typed code (Q-233).
- services/operate/runtime/model_call_fake.py: missing or unreadable ceiling refuses.
- services/operate/runtime/redact.py: bounds per number field, 7 digits over all number fields, digits before the decimal point only, `source` scanned, no `assert`.
- contracts/model-call.md 0.6.0 (text only, schema stays 0.4.0), ADR-0054 and ADR-0088 dated additions, docs/specs/owner-error-messages.md E12, docs/architecture/agent-runtime.md, PLAN, Q-905.

## Decisions
- Bounds and a digit cap together: bounds alone let a ten-digit number be split over total and line count.
- The platform's own audit id is left out of the `source` scan: 78 percent of 20,000 generated ids looked like an identifier.

## Tokens or cost
Unknown.

## Next step
- OPR-045: the `placeholder` transform in the next model-call version and the wiring, after the partner's gateway accepts a placeholder item (PLT-043).
- services/operate/runtime/schedule.py: its run principal names no data-class ceiling, so a scheduled run is refused until the run token (port factory) sets one.
- Partner lane: the gateway has no ceiling check; every router requires `caller` once services/studio/demo_ai.py sends one.
