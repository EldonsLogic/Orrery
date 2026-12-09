# Session log: plt-036-contract-minors

Date: 2026-12-03
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: PLT-036

## Summary
Contract minor versions from the GOV-075 answers with one ADR: Tool API 0.4.0, error catalog 0.3.0, events 0.2.0, component manifest 0.3.0, Blueprint 0.5.0.

## Files touched
- contracts/tool-api.md, events.md, README.md, tool-api-error-catalog.json and schema, component.manifest.schema.json, blueprint.schema.json: additive changes
- services/operate/toolapi/errors.py: accept catalog class `chat`, refuse to build a domain block from it; test_errors.py counts updated
- docs/decisions/ADR-0084-gov-075-contract-minor-versions.md and INDEX.md; docs/PLAN.md row claimed

## Decisions
- [ADR-0084](../decisions/ADR-0084-gov-075-contract-minor-versions.md) (Proposed).

## Tokens or cost
Unknown.

## Next step
Gateway enforcement of propose and tainted (OPR-004), chat/errors.py and web/app reading the catalog, compiler unmapped-field report, SEC-010 capabilities check, threshold view. Each needs its own plan row.
