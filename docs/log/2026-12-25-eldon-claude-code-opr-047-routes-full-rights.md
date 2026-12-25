# Session log: opr-047-routes-full-rights

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-047

## Summary
The report and department routes and the chat's `metric.query` ask the same check as a report run from the chat: they refuse when a role's full rights are not known or do not cover the figures (ADR-0126 item 17, Proposed). Stands on #1096. The routes stay off.

## Files touched
- `services/operate/metrics/rights.py` (new): the check, moved out of `reports/run.py`, which now calls it.
- `services/operate/readroutes/core.py`: a new required port `blueprint(tenant_id)`, the live setup; asked before a report, a metric or a record is looked up.
- `services/operate/runtime/metric_tool.py`, `runtime/host.py`: `metric.query` reads the live setup at every call; `wire_metrics` needs `live`.
- `services/studio/demo_reports.py`: the demo host hands over the setup of its one synthetic owner.
- `contracts/report-routes.md` 0.2.1: one rule in section 1. No new code, field or status.
- Docs: ADR-0126 item 17, the OPR-047 row, the semantic layer, the Operate README.

## Decisions
- ADR-0126 item 17 (Proposed). The refusals are the ones the routes had: empty lists, `RPT-005`, `DEP-001`. The screens have words for them in both languages.
- A role that the setup does not have, or has twice, counts as one that hides something. This holds for a report run from the chat too.
- Condition of the switch-on, in the OPR-047 row: the host gives the live setup of the tenant.

## Checks
Results are in the PR.

## Tokens or cost
Unknown.

## Next step
Security review by a different model and Eldon's line-by-line read. #1101 changes the same function of the routes and the version of the same contract; the PR that merges second joins them.
