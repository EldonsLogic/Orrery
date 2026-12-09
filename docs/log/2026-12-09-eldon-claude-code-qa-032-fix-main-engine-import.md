# Session log: qa-032-fix-main-engine-import

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-032,DSC-020

## Summary
Main was red: the QA-032 engine-import guard (ADR-0080, hardened in #523) refused the by-path confusables loader that #464 (DSC-020) added to `services/discovery/connectors/sanitise.py`. Removed that loader instead of adding a marker site: the one reviewed loader in `services/operate/runtime/untrusted.py` now loads `confusables.py` by path and hands it to `sanitise.py` before exec. `sanitise.py` fails closed (re-raises the ImportError) when loaded outside its package with nothing handed in. No guard change, no new MARKER_SITES entry.

## Files touched
- services/discovery/connectors/sanitise.py: by-path loader removed; fallback only accepts an injected `confusables`, else raises.
- services/operate/runtime/untrusted.py: `_load(name, **deps)` sets deps on the module before exec; loads confusables for sanitise.
- services/operate/tests/runtime/test_untrusted_confusables.py: new test, by-path sanitise without injection raises ImportError; injected module and full table in use.
- docs/log/2026-12-09-eldon-claude-code-qa-032-fix-main-engine-import.md: this log.

## Checks
- `python3 scripts/check_no_engine_imports.py`: OK (was failing at sanitise.py:13 on main).
- Guard tests 89 passed; discovery tests 740 passed, 5 xfailed; operate tests 1606 passed, 1 skipped.
- Delegated tasks: none (single worker session).

## Decisions
- None. Removing the dynamic import was preferred over a new marker site (smaller trusted surface).

## Tokens or cost
Unknown.

## Next step
Sam reviews (Tier 3, security tooling); once merged, open PRs rebase on main to clear repo-hygiene.
