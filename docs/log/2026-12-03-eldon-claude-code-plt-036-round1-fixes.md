# Session log: plt-036-round1-fixes

Date: 2026-12-03
Author: eldon
Tool and model: claude-code (Sonnet 5.5, on Eldon's behalf; the round-1 review was Gemini 4 Neon, so a different vendor reviewed it)
Plan IDs: PLT-036

## Summary
Fixed all eight round-1 findings on #468 (events registry and tests, tool-api approval text, schema ids, guard and host patterns, chat render refusal, ADR-0084 and OPR-022 wording).

## Files touched
- services/blueprint/events/schemas/types.json, data.agent.schema.json; tests/events/ev_helpers.py: 14 new event types, schemas, samples, `component_request` reserved domain (finding 1)
- contracts/events.md: no backticked data field names in section 3 (finding 1)
- contracts/tool-api.md, ADR-0084: R3 and R4 agent denial, confirmation vs approval, taint rule, Tier 3 note, OPR-022 pointer (findings 2, 5, 8)
- contracts/blueprint.schema.json, component.manifest.schema.json: `$id` bump, guard `value` xor `money` and comparison operators only, DNS host pattern (findings 3, 4, 6)
- services/operate/toolapi/errors.py and its test: `render_message` refuses class `chat`; chat cases in the fail-closed test (finding 7)
- docs/PLAN.md: OPR-022 now tracks the Q-261 cutover (finding 5)

## Decisions
- Finding 5 resolved by the tracked-row option (OPR-022), not by doing the web cutover here. Still Tier 3: Eldon's line-by-line review is owed.

## Tokens or cost
Unknown.

## Next step
Partner round 2 on #468 once Eldon says the fixes are pushed.
