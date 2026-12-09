# Session log: fix-597-lbl

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-025

## Summary
Fixed the Request-change items of Eldon's line-by-line walkthrough of PR #597 (items 1, 4, 7, 9, 12, 13, 15, 18, 19, 25) and merged origin/main and #592's head (ed39f5e0) into the branch (plain merges).

## Files touched
- services/operate/search/normalise.py: one-letter fragments dropped, not refused (13); invisible operators, deprecated format and annotation controls stripped (9); stored words also count without a leading وال، بال، كال، فال or لل (12); `NORMALISER_VERSION` 2.
- services/operate/search/memory.py: `delete`; results ordered by whole-word term matches then id before the limit (25); contract sentence on current scope facts, recipient/status and values (7); stored side indexes every `words` form (4).
- services/operate/search/service.py: `SearchService(tenant_id, ...)` refuses another tenant's principal (`caller_invalid`), duplicate names (`definition_invalid`), definitions copied at construction (19); differing role scopes on one tool leave the entity out, RM-015 (18); docstring says entity rows go through `filter_result`, inbox rows through the fixed allow-list (15).
- services/operate/search/README.md: the same, plus the adapter has no plan row yet (1), debounce and fan-out note (25).
- services/operate/tests/search/: conformance cases for re-put, delete, re-routed or decided approvals and order; normaliser and service tests for each item.
- docs/PLAN.md: OPR-025 row says the adapter is not built and has no row yet (1, partly: no new row, per the session brief).
- docs/open-questions.md: Q-840 (multi-role scope: tenancy-and-identity.md:32 vs role-and-permission-mapping.md:47,98), owner partner.

## Decisions
- Item 18: differing role scopes on one tool leave the entity out until Q-840 is answered (fail closed).

## Tokens or cost
Unknown.

## Next step
A plan row for the database search adapter (founders add it). Partner review of the fix commit (OPR-025).
