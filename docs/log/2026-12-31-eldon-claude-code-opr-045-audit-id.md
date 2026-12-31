# Session log: opr-045-audit-id

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-045

## Summary
PR #1053, second round of the day: Q-906 holds in Operate now. The server makes the audit id of a run; the run id that a client sends is an ordinary field. The fake port follows Q-904 and Q-906, and the texts follow both founders' answers of 2026-12-30.

## Q-906 in code
- **Before:** Operate used the run id of the AG-UI client as `correlation_id`. A client that sent the run id of another run, also of another company, wrote its lines under that id.
- **Now:** `new_audit_id()` (`services/operate/agui/ports.py`) makes one id for each run, in the shape of the platform's other audit ids. It is on the endpoint's `agent.run_*` and usage events, on the loop's events (`correlation_id`, `trace.audit_id`), on every span (new field `correlation_id`), in the verified context of the model port and in `ModelCallRequest.audit_id`, so also on the gateway's usage event.
- **What joins a run with its audit lines:** `agent.run_started` holds the run id (`data.run_id`) and the audit id (`correlation_id`); in the chat, the message lines do.
- **Unchanged:** stopping a run and the idempotency key of a tool call still use the run id. Resume uses approval ids. The review queue and the spending ledger of scheduled runs use the scheduler's own run id, which the server makes; that id stays the audit id of a scheduled run, and it now stands in the verified principal instead of only in the agent's copy.
- The live updates stream and the demo host's model calls have an audit id of their own too.
- About 100 changed lines without tests.

## Texts
- ADR-0160: question 1 answered (Eldon by button, "Yes, after own checks (Recommended)"; the partner, "A"); how Operate meets Q-906; what stays open for the partner. No status line changed.
- Contract: the answers on case 2 of section 5 (Eldon "Leave it (Recommended)", the partner "A"); the audit id sentence is as narrow as the code.
- EG-RD1 and O9 of the real-data checklist name the acceptance of the legal risk, with its limits.
- `docs/architecture/model-gateway.md`, `docs/architecture/agent-runtime.md`, rows Q-904 and Q-906.
- Every founder's word was compared with its comment on PR #950 or #1053.

## Found on the way, not changed here
- **Open for the partner (gateway):** `trace.audit_id` comes from the calling code, not from the verified context. No gateway test sends a body `caller.correlation_id` that differs from the context.
- **Chat lines and the event registry (already on `main`):** the chat writes `text_sha256` with the prefix `sha256:`, the registry accepts 64 hex characters only. With the real event store, `chat.message_received` and `chat.message_sent` are refused and only logged. No host connects the two yet.
- Spans are looked up by company and run id, so a repeated run id still shows the spans of both runs together; the new field tells them apart.
- The evaluation runner (`evals/model_arm/run.py`) leaves `ModelCallRequest.audit_id` empty.

## Files touched
- `services/operate/agui/` (ports, core, audit, updates), `services/operate/runtime/` (gateway_port, agui_adapter, loop, memory, models, schedule, model_call_fake), `services/operate/chat/service.py`, `services/studio/demo_ai.py` and their tests; new `services/operate/tests/runtime/test_audit_id.py`
- the texts above, and this log

## Checks
- New tests first: 6 of 12 cases of `test_audit_id.py` and 2 of the fake port were red on the old code; the other 6 cases there guard what already held. 10 of 10 guards taken out one at a time turned a test red.
- On a Mac, all pass: Operate's runtime (without the limit store, Valkey and process runner files), agui, chat, privacy, reports, agentdefs, metrics and memory tests; the model-call contract tests; the drafting tests; the gateway's budget and redaction tests; the demo's free text tests; the agent behaviour evaluation.
- `check_docs`, `check_repo_hygiene`, `scan_secrets`, `check_plan_independence`, `check_lanes`, `check_contracts`: pass.
- Security read of the own diff: the id is random, never on the wire, and no request field reaches it.
- GitHub only: the full suites, PostgreSQL, Valkey and the web tests. Not checked: the law, any real gateway or model.

## Decisions
- None new. ADR-0160 (Proposed) records the founders' answers.

## Next step
OPR-045: a second model reads the whole pull request at this head. Then both founders decide on ADR-0160.
