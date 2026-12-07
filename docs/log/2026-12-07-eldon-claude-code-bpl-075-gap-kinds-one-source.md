# Session log: bpl-075-gap-kinds-one-source

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (author); opus subagent (read-only review)
Plan IDs: BPL-075

## Summary
BPL-075: gap-report kinds and rigid kinds now come from one module, `services/discovery/gap_analysis/kinds.py`. Gap analysis, quote, owner approval and the component request pipeline read them from there; their four private lists are deleted, and a test fails if any of them defines its own. BPL-083: the draft checks in `component_request/draft.py` use `re.fullmatch`, with a trailing-newline refusal test per check.

## Delegated tasks
- Opus subagent, read-only review of the diff (Tier 3, rigid kinds). Result: no behaviour change for today's kinds; one defect and three nits.
  - Defect fixed: `from gap_analysis.kinds import ...` ran the package `__init__`, which loaded `analyse` and the blueprint registry, so quote and owner approval needed blueprint dependencies. `gap_analysis/__init__.py` is now lazy (PEP 562), with a subprocess test that the import stays clean.
  - Nit fixed: the guard test also refuses a comparison with a single rigid kind (`kind == "compliance"`).
  - Nit fixed: the by-path loader raises a clear ImportError when the file is missing.
  - Nit left: quote and pipeline are checked for equality rather than identity; the AST guard covers literals.

## Files touched
- services/discovery/gap_analysis/kinds.py (new): `KINDS` (report order) and `RIGID_KINDS`.
- services/discovery/gap_analysis/__init__.py: lazy import of `analyse`.
- services/discovery/gap_analysis/analyse.py: `KIND_ORDER` built from `KINDS`; `kind_hint` rigid for any rigid kind (same output for the five kinds emitted today).
- services/discovery/quote/generate.py, services/discovery/owner_approval/sections.py: import the sets.
- services/blueprint/component_request/pipeline.py: loads `kinds.py` by path (no discovery import).
- services/blueprint/component_request/draft.py: `.match` to `.fullmatch` (6 calls).
- Tests: gap_analysis/tests/test_kinds_one_source.py (new), component_request test_bpl083_fullmatch.py (new); the literal-agreement test in quote/tests/test_quote_bpl071_kinds.py is replaced by the one-source test.
- services/discovery/gap_analysis/README.md: points to `kinds.py`.
- docs/PLAN.md: BPL-075 done; the draft `re.fullmatch` fix (first written as a new row BPL-083, dropped from #538) is folded into BPL-075 after the #588 review, so the PR adds no row.

## Decisions
- None. The kind sets are unchanged, so the contract does not change and no ADR is needed.

## Notes
- The hostile-text filter in `validate_draft` already refuses any newline before the regex checks run, so BPL-083 is defence in depth; the per-check tests bypass that filter to reach each check. The capability-id check is also guarded by the manifest contract.
- The blueprint CI job runs on `services/blueprint/` changes only; a change to `kinds.py` alone runs the discovery suite (which holds the one-source test), not the blueprint suite.

## Tokens or cost
Moderate; one session plus one Opus review subagent.

## Next step
Tier 3: Eldon's line-by-line review and the partner's review of the PR.
