# Session log: plt-036-events-0-4-0

Date: 2026-12-09
Author: eldon
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: PLT-036

## Summary
Merged origin/main into plt-036 as one merge commit. Main took event stream 0.3.0 for the ADR-0078 messaging types (`message.*`, `consent.*`, `meter.message_sent`), which collided with this PR's own 0.3.0; both sides' event types are kept and this PR's event types move to events 0.4.0. No open PR head used events 0.4.0.

## Files touched
- services/blueprint/events/schemas/types.json: both sides' types and reserved domains (`component_request`, `consent`) kept; the PR's 12 `assumed` strings say events.md 0.4.0
- contracts/events.md: `Version: 0.4.0`; changelog line for 0.4.0; "0.4.0 changes" note; memory note and the component request and amendment section headings say 0.4.0
- contracts/README.md: PR's versions kept (Blueprint 0.11.0, manifest 0.3.0, Tool API 0.4.0, catalog 0.4.0); event row keeps main's 0.2.0 and 0.3.0 notes and adds 0.4.0
- contracts/blueprint.schema.json, contracts/blueprint-modules.md: 0.11.0 kept; main's 0.10.0 (BPL-081) changelog entry kept below the 0.11.0 entry
- contracts/tests/test_blueprint_isadmin.py: main's exact 0.10.0 pin now accepts 0.10.0 or later, with `$id` and README in step
- docs/decisions/ADR-0084-gov-075-contract-minor-versions.md (Proposed, this PR's ADR): event row 0.3.0 to 0.4.0 and the rationale (0.3.0 went to ADR-0078 messaging); INDEX row says events 0.4.0

## Decisions
- None new; follows the coordinator brief: this PR's event additions take events 0.4.0.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #468 on the new head.
