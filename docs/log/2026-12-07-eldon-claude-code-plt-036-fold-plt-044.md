# Session log: plt-036-fold-plt-044

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: PLT-036,PLT-044

## Summary
Acted on the partner's decision on #468 (option A, 2026-12-07): retargeted #468 to main, merged main, folded PLT-044 into #468 with its full scope, and did the PLT-044 memory emitter work here, so the two strict xfails in `services/blueprint/tests/events/test_ev_schemas.py` now pass as plain cases.

## Files touched
- docs/PLAN.md: conflict resolved to main's rows; Folded rows gains `PLT-044: folded into #468` with its full scope
- contracts/blueprint.schema.json, contracts/blueprint-modules.md, contracts/README.md, docs/decisions/ADR-0084-gov-075-contract-minor-versions.md, docs/decisions/INDEX.md: main shipped Blueprint 0.6.0 and 0.7.0 (BPL-053, BPL-054) and events 0.2.0 (OPR-013), so typed `money` moves to Blueprint 0.8.0 and this PR's event types to events 0.3.0; ADR-0079 back to main's text
- contracts/events.md: both sides kept; 0.3.0 note
- services/blueprint/events/schemas/types.json, data.agent.schema.json: three-way JSON merge, both sides kept; `memory_audit` uses `memory_id`/`memory_ids` (as `memory_event` does) and a bare 64-hex keyed hash, maxLength 64
- services/operate/memory/service.py: audit hash is the bare HMAC-SHA256 hex digest (64 characters, within EVS-DATA-006); audit data names `memory_id`/`memory_ids`
- services/operate/memory/tests/test_memory_events.py: new end-to-end test, every emitted memory event builds and validates through `evstream`
- services/blueprint/tests/events/test_ev_schemas.py, services/operate/memory/tests/test_memory.py: xfails dropped, tests follow the new field names and hash

## Review (Opus, different model from the author)
- Applied: hash checked as 64 hex in the end-to-end test; schema test indexes `memory_audit` directly; `memory_audit` says the hash is always HMAC-SHA256 under the tenant key (a change needs a new schema_version) and that `memory.read` ids are content ids (`mem_` plus the memory_id).
- Not applied, for the partner: `memory.written` still uses main's open `memory_event` schema (closing it breaks main's redaction tests that put free data on it), and it requires a trace the service never emits (see Next step).

## Decisions
- Contract minors follow main's merge order: the first PR to merge takes the next free minor. Open PRs that claim Blueprint 0.8.0 or later (#398 BPL-055, #412 BPL-066, #532 BPL-081) move up if they merge after #468 (recorded in ADR-0084).

## Tokens or cost
Unknown.

## Next step
#468 waits for #472 (OPR-022). When main is merged after #472, the end-to-end test also covers #472's new memory types (`memory.purge_halted`, `memory.purge_override_used`, `memory.admin_listed`): register them or the test fails. Open point: `memory.written` requires a trace and the service emits none (the test supplies the host's run trace); a real `StoreEventSink` drops such an event, so the trace must come from the run.
