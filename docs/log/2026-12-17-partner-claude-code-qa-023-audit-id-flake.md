# Session log: qa-023-audit-id-flake

Date: 2026-12-17
Author: partner
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: QA-023

## Summary
Removed a random-audit-id flake from the QA-023 engine-word scan: `wire()` now masks only the audit id value, so an id whose random Crockford characters spell "desk" no longer fails the check. The engine word list and every other scanned byte are unchanged. `seen` is now counted before the subtest so a failed subtest cannot skip it.

## Files touched
- services/gateway/tests/test_qa_023_no_engine_asset_routes.py: `wire()` masks the audit id; `make_gateway(ulid=)`; `seen += 1` moved before the subtest; two regression tests (id spelling DESK passes; real engine words outside the id still fail, including next to a DESK id).
- this log.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
None. Tests: `python3 -m unittest discover -s services/gateway/tests` (148 OK, as CI runs it). The new passing test fails with the old `wire()`. No production code touched.
- Coordinator 168 (Claude Opus 5.5, advisor Opus 5.5) added a guard so an empty audit id masks nothing (str.replace with an empty string would split every word and blind the scan); gateway tests rerun: 148 OK, 5 skipped, 1 expected failure.
