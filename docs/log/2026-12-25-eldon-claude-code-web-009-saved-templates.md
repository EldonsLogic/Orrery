# Session log: web-009-saved-templates

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-009

## Summary
Document template settings are kept on the server with rights, versions and an audit event, the screen uses the real port, and one door checks the buyer's VAT number before a branded tax invoice is printed. The routes stay off.

## Files touched
- contracts/document-templates.md, .schema.json, examples/document-templates-*.json: the routes (0.1.0, draft)
- services/operate/doctemplates/: settings rules, store, routes, print gate; tests in services/operate/tests/doctemplates/
- web/app/src/settings/documents/, components/settings/documents/, messages/{en,ar}.json: real port, version conflict, read-only view, texts
- services/studio/tests/test_product_samples.py: the sample invoice goes through the print gate
- docs/decisions/ADR-0162 (Proposed), docs/PLAN.md (WEB-009), services/operate/README.md

## Decisions
- ADR-0162 (Proposed): a versioned record in the Blueprint's own shape until the Blueprint store exists.
- Two questions for the founders are in the ADR: the temporary table, and a UAE buyer who is not registered.

## Tokens or cost
Unknown.

## Next step
WEB-009: the open list is in its plan row. First the founders' answers and the security review of ADR-0162, then the contract change that lets branding reach the engine.
