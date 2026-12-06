# Session log: qa-024-engine-app-imports

Date: 2026-12-06
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (implementation child), Claude Opus 5.5 (coordinator, commit and PR)
Plan IDs: QA-024

## Summary
Adds the QA-024 CI check: code under `apps/engine/` imports `erpnext` or `hrms` only under `tests/` and `proofs/` (ADR-0080 point 2), failing with file and line; dynamic imports with a non-constant target fail closed unless marked as a validated loader.

## Files touched
- scripts/check_engine_app_imports.py: the check (AST scan of apps/engine/).
- scripts/tests/test_check_engine_app_imports.py: 19 tests (allowed, forbidden, fail-closed, current repo OK).
- .github/workflows/ci.yml: step in the repo-hygiene job after QA-022.
- .pre-commit-config.yaml: local hook, runs only when apps/engine Python files or the check change.
- docs/PLAN.md: QA-024 done.

## Decisions
- None. Split out of a wave-29 bundle: QA-028 goes in its own PR (size); QA-029 is held on the partner's `app_license` call (hooks.py:43 is "TBD"; ADR-0083 vs licence register LEG-001/002).
- Overlap checked: #523 (QA-032) and #525 (QA-033) change only scripts/check_no_engine_imports.py and do not scan apps/engine/.

## Known limits (stated in the module docstring)
- Not followed: frappe.get_attr-style loaders, a loader assigned to another name, subprocess calls, components/ (ADR-0080 point 2 names only apps/engine/).

## Tokens or cost
Unknown.

## Next step
QA-028 PR, QA-029 after the licence call. Cross-vendor review of this PR (Codex).

## Review round 1 (cross-vendor, Codex), fixes pushed as a second commit
- Medium, assigned loaders: fixed. A loader bound to another name (assignment, chain, tuple, walrus, getattr) is followed; an import API referenced but neither called nor bound fails closed. This supersedes the Known limits bullet above on assigned loaders.
- Medium, bare marker: fixed. The marker must start the comment and carry a non-empty reason; a bare or embedded marker no longer exempts.
- Framework loaders: a constant erpnext or hrms path to frappe.get_attr, get_module or get_method now fails. A configured or computed path (for example the `record_event_sink` setting read at adapter/record_events.py:534) is still not covered, and whether anything validates it is UNVERIFIED: open decision for the founders (a fix touches record_events.py, outside this PR).
- Tests: now 37 (new ones for bindings, marker form, framework loaders).
