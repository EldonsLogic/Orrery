# Session log: qa-032-engine-import-guard

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-032,QA-022

## Summary
Hardened the QA-022 engine-import check against the nine demonstrated bypasses plus relative, `.pyi`/`.pyw` and wrong-root gaps (PR #397 review items 41-45, 47, 55); Tier 3, security tooling.

## Files touched
- scripts/check_no_engine_imports.py: alias, star-import, getattr, subscript, exec/eval/compile, runpy, pkgutil, importlib.util loader tracking; relative-import segment check; `.pyi`/`.pyw`; fail on missing trees; full gap list and scope decision in the docstring
- scripts/tests/test_check_no_engine_imports.py: failing-first planted tests for every bypass
- services/blueprint/adapter/harness.py, services/studio/engine.py: shared `refuse_engine_module` guard in both marked loaders, with tests in services/blueprint/tests/adapter/test_engine_guard.py and services/studio/tests/test_studio_security.py
- Marker-only comments (no code change) on four existing loader or eval lines the stricter check now reports: services/blueprint/tokens/brand_tools.py, services/discovery/interview/catalog.py, services/operate/runtime/untrusted.py, services/blueprint/tests/test_engine_mapping.py. A bare compile() of a non-constant source is not flagged (inert; its exec or eval is), which keeps partner-lane services/gateway/tests untouched. These are outside the brief's path list; Eldon to confirm.
- docs/PLAN.md (QA-032), docs/open-questions.md (Q-736)

## Decisions
- Q-736 (scope of scripts/, evals/, web/, infra/) left open for Eldon; SCANNED not widened.

## Tokens or cost
Unknown.

## Next step
Eldon line-by-line review (Tier 3); decide Q-736; partner cross-model review.
