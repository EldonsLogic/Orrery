# Session log: qa-030-export-allowlist

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-030

## Summary
QA-030: added `scripts/check_export_allowlist.py` (ADR-0074 rule 5, decision 3c surface-absent check) with a planted-violation test, wired into the `repo-hygiene` CI job. No export service exists, so the row stays `doing` until one does and its own enforcement replaces this check.

## Files touched
- scripts/check_export_allowlist.py: fails on any gateway or web route naming a backup, dump, bench or app-code export, or a Route content type or filename outside CSV, JSON, XLSX, PDF
- scripts/tests/test_check_export_allowlist.py: clean repo plus six planted violations
- .github/workflows/ci.yml: one step in repo-hygiene
- docs/PLAN.md: QA-030 set doing

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
When the export service exists, replace this check with the rule 5 allowlist in the service and flip QA-030 done (QA-030).
