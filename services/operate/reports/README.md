# Report builder (OPR-008)

Natural-language request to a Blueprint `report` definition, then figures computed by code. Spec: [04-operate](../../../docs/specs/04-operate.md) item 6. Schema: `report` in [blueprint.schema.json](../../../contracts/blueprint.schema.json). Figures: [semantic layer](../../../docs/product/semantic-layer.md).

- `ReportBuilder.draft(principal, text)`: an injected drafter port (the model) sees the caller's metric catalog and the request as data. Its output is untrusted: unknown keys, formulas, filters, groupBy, schedule or entity (not supported until the semantic layer has dimensions) are refused; metric refs must exist and be readable by the caller; `visibleToRoles` may not widen access beyond a metric's roles; provenance is set by code.
- `ReportBuilder.run(principal, report, params)`: re-validates the report, checks the caller's role against `visibleToRoles`, then gets every value from `MetricService` (tenant, permission, Decimal maths). Money stays a string.
- `ReportBuilder.check_narrative(result, text)`: every number in model-written text must equal a computed figure or a period/date param (Arabic-Indic digits normalised); otherwise `RPT-008`.
- Saving: the returned definition is the payload of an add-report edit for the existing change path (OPR-009 `change/`, then Blueprint validator and approval). This package never writes the Blueprint or the engine; wiring the edit is a follow-up.
- Refusals are coded `RPT-001..008` (`errors.py`), without data values; customer text comes from the i18n catalog by code. Follow-ups: i18n catalog entries for `RPT-` codes, bilingual labels from the model are length-checked only, dimensions and filters, wiring into the agent runtime allow-list.

Tests: `python3 -m pytest services/operate/tests/reports -q` (the schema check needs `jsonschema`, skipped if absent).
