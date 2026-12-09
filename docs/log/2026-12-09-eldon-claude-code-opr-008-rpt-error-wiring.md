# Session log: opr-008-rpt-error-wiring

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-008

## Summary
Wired the `RPT-` report refusals into the agent runtime (the folded OPR-042 slice of OPR-008): class and `retryable` come from the error catalog, unknown codes fail closed. Tier 2.

## Files touched
- services/operate/runtime/errors.py: `map_report_error`; `map_tool_error` routes report errors to it.
- services/operate/runtime/loop.py: a `ReportError` raised by a tool port takes the same path; the tool result event carries `message_key`.
- services/operate/runtime/agui_adapter.py: passes `message_key` to the chat stream.
- services/operate/reports/errors.py, __init__.py, README.md: `catalog_id`; builder now imports lazily (the runtime import otherwise clashed with `services/blueprint/metrics`).
- services/operate/tests/reports/test_report_error_wiring.py: new tests, written first.

## Decisions
- None. No catalog flag, class or text changed.

## Tokens or cost
Unknown.

## Next step
OPR-008 stays `doing`: the folded OPR-039 part (settle `retryable` and class of `report_draft_failed` and `report_unverified_figure`; Tier 3, ADR and different-model security review) is owed, after #468 because both edit the catalog. As wired, the runtime offers no retry for `report_draft_failed` although its text says "try again", and `report_unverified_figure` reaches the model as `invalid_arguments`.
