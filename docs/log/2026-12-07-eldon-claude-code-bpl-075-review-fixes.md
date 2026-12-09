# Session log: bpl-075-review-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-075

## Summary
Applies the changes Eldon requested in the line-by-line review of PR #588 (items 5, 8, 11, 12): the gap kinds and rigid kinds move to the data contract `contracts/gap-analysis-kinds.json` (ADR-0101), read with `json.loads` by both services; the by-path loader and the lazy package import are gone; the one-source guard scans all production code in discovery and the component request pipeline.

## Delegated tasks
- Read-only advisor review of the diff before done. Verdict ready, no blocking defect. Hardening applied: both readers refuse a repeated JSON key (a second `rigid` would win silently) and any kind outside `[a-z_]+` (`"VAT"`, `"vat "`); the guard also catches `case "vat":`. Left as accepted heuristics: a compare on a variable not named `kind`, a one-element literal on a name not ending in `KINDS`.

## Files touched
- contracts/gap-analysis-kinds.json (new, 0.1.0): `kinds` (report order) and `rigid`; contracts/README.md lists it.
- services/discovery/gap_kinds.py (new): discovery's reader; refuses a missing, unparsable or inconsistent file at import.
- services/discovery/gap_analysis/kinds.py: deleted (item 11).
- services/discovery/gap_analysis/__init__.py: back to main's eager import (item 8).
- services/discovery/gap_analysis/analyse.py, quote/generate.py, owner_approval/sections.py: import from `gap_kinds`; two stray blank lines removed in sections.py (item 13 note).
- services/blueprint/component_request/pipeline.py: `importlib` loader replaced by a JSON reader with the same checks (item 5).
- services/discovery/gap_analysis/tests/test_kinds_one_source.py: guard over every non-test `*.py` under `services/discovery` and `services/blueprint/component_request`, with positive and negative cases for the guard itself, both readers fed malformed files, and the import-order regression in a clean subprocess (item 12).
- services/discovery/gap_analysis/README.md: points to the contract.
- docs/decisions/ADR-0101-gap-analysis-kinds-contract.md and INDEX.md.

## Decisions
- ADR-0101 (Proposed): the kinds are a data contract read by each service; no cross-service code loading.

## Security review (ADR-0101)
- Kind sets unchanged (same ten kinds, same four rigid), so no pricing, drafting or production-block behaviour changes.
- Fail closed: both readers raise ImportError on a missing file, bad JSON, a repeated JSON key, a non-list, an empty list, a kind that is not `[a-z_]+`, a repeat, or `rigid` not a subset; the service does not start with an empty or partial set. Checks are explicit `raise`, not `assert`, so they hold under `-O`.
- No code execution across services: the pipeline reads JSON only, so #523's engine-import guard has nothing to flag and needs no exemption (checked against its branch).
- The file is repo-owned, not tenant input; a change to `contracts/` runs every test suite in CI.

## Correction to the BPL-075 log
That log says "no behaviour change"; the lazy import did change behaviour for one import order (`gap_analysis.analyse` resolved to the module). This session restores the eager import and pins it with a test that fails on the lazy version.

## Tokens or cost
Moderate; one session plus one advisor review.

## Next step
Partner's Tier 3 review of #588.
