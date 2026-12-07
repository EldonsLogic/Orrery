# Session log: qa-023-gateway-asset-routes

Date: 2026-12-06
Author: partner
Tool and model: claude-code / sonnet-5.5, reasoning effort 10 (low); implementation sub-agent for the coordinator
Plan IDs: QA-023

## Summary
Added the QA-023 CI check: a gateway test that 852 engine asset, UI, website, file, engine API, template and well-known paths (a hand-picked list plus generated percent-encoded, mixed-case, trailing-slash and query-string variants of every base path; each with GET, HEAD and POST, 2556 requests) all get exactly our 404, with no handler call and one `path_denied` outcome audit record, while registered `/v1/` routes still return 200. No path escaped the 404, so no path-level xfail. One registration-level finding is recorded as an `expectedFailure` test: a route may declare `text/javascript` or `text/css` as its own content type and the gateway passes the upstream bytes through unscanned. No gateway code was changed. A mutation check (routing `/assets/` in `Gateway._match`) turns the main test red (259 failures).

## Files touched
- services/gateway/tests/test_qa_023_no_engine_asset_routes.py: new test file (8 tests: 7 pass, 1 expected failure for the finding; picked up by `unittest discover -s services/gateway/tests` in tests.yml; workflow untouched).
- docs/log/2026-12-06-partner-claude-code-qa-023-gateway-asset-routes.md: this log.

## Decisions
- None. Plan row status not edited (the coordinator flips it). Inputs read on origin/main: QA-023 row (docs/PLAN.md:574), ADR-0080 point 2 and 5, engine-adapter.md "Licence boundary" ("No engine assets reach a customer's browser").

## Tokens or cost
Unknown.

## Next step
Coordinator: flip QA-023 once the PR is merged. QA-016 (staging crawl) still verifies the engine marker lists, which stay UNVERIFIED until then.

## Fix round 1 (review of a316d4d8)
Test only (9 tests now: 8 pass, 1 expected failure): a guard-sensitive `/v1/` case (GUARDED_V1 with a SAFE_V1 control and an in-test guard-off control, covering both the trace and the engine-route half of the guard via a `/v1/items~` route) and exact required `/` and `/app/` base paths. edge/ unchanged. Guard disabled: the new test fails (51 subtests), the old one passed; route half dropped from the regex: 21 fail.
