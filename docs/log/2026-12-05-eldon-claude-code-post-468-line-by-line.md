# Session log: post-468-line-by-line

Date: 2026-12-05
Author: eldon
Tool and model: claude-code, Opus 5.5
Plan IDs: PLT-036

## Summary
Applied the change requests from Eldon's line-by-line review of PR #468 (items 2, 4, 6, 9, 13, 14, 16, 17, 20), with tests written first.

## Files touched
- contracts/blueprint.schema.json, contracts/README.md, docs/decisions/ADR-0084-gov-075-contract-minor-versions.md, docs/decisions/INDEX.md: Blueprint `money` moves to 0.6.0 (0.5.0 already shipped with `modules`); ADR consequences name the ADR-0079 step shift and the compiler's currency-mismatch enforcement.
- docs/decisions/ADR-0079-engine-core-modules-in-the-blueprint.md (Proposed, amended in place) and its INDEX row: BPL-053 to BPL-055 move to 0.7.0, 0.8.0 and 0.9.0.
- contracts/tool-api.md 4.1: caller class comes only from the authenticated principal; for agent callers `tainted` defaults to true and the body can only raise it; one line mapping `approval_required` to `needs_approval`.
- contracts/component.manifest.schema.json: `fields` capped at 500.
- services/blueprint/events/schemas/data.agent.schema.json: `memory_audit` closed, using the memory service's field names (`entry_id`, `entry_ids`, `count`, `length`, keyed `hash` or null, `kind`, `author`, `source_turn`, `expires_at`, `reason_code`); `chat_rate_limited` and `component_request_event` closed.
- services/blueprint/events/schemas/types.json: `chat.message_*` stay operational (item 17 option B); the assumption now records why (client message ids up to 128 characters and possibly all digits would fail the personal-data checks).
- services/blueprint/tests/events/: tests for the emitter payloads, closed objects, real client message ids and `amended_from_id`; chat samples use hex with letters (an all-digit sample matched the phone pattern).
- services/operate/tests/toolapi/test_errors.py: `chat_rate_limited` case carries a valid `minutes`, so the test exercises the chat guard.

## Decisions
- Eldon's line-by-line answers on PR #468 (recorded in the PR comment); no new ADR.

## Tokens or cost
Unknown.

## Next step
- Follow-up row needed: the memory service's keyed hash (`hmac-sha256:` plus 64 hex, 76 characters) exceeds the event sink's 64-character string cap for personal data (EVS-DATA-006), so `memory.read` with a query, `memory.confirmed`, `memory.written` and `memory.write_quarantined` fail once the sink validates. Marked strict xfail in test_ev_schemas.py.
- Follow-up: the existing `memory_event` schema (`memory.written`, `memory.expired`) requires `memory_id`, while the service emits `entry_id`.
- Follow-up: to classify chat messages as personal, first cap client message ids at 64 characters and require a letter (services/operate/chat/service.py `_MSG_ID`).
- SEC-010 row: a missing `capabilities` block counts as all empty, any undeclared host, secret or file use fails, and egress is also enforced at the network layer.
