# Session log: fix-464-line-by-line

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: DSC-020

## Summary
Applied Eldon's line-by-line items on #464 that sit in Eldon's lane: 29 (cap conditional-format ranges per sheet), 41 (a PRE-101 shortfall that depends on excluded rows is needs_owner and held; per-row flagging kept), 42 (refuse the run with `base_currency` when rows carry a currency and none is configured), 44 (report docstring), 36 (gap label names the translated kind), 32 (gap README), 22 (Q-C line, in the security doc where Q-C lives), 20 (Operate test for a missing confusables table), 51/52 (tests). Items 3 and 8 (partner files, cross-lane line) and 35 (merge after #505) are not done here; item 14 is a PR body sentence.

## Files touched
- services/discovery/connectors/tabular/xlsx.py, prevalidate/checks.py, prevalidate/report.py, gap_analysis/analyse.py and README.md
- tests under services/discovery and services/operate/tests/runtime; docs/security/prompt-injection-defence.md

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Items 3 and 8 need the partner. Do not merge #464 before #505 (item 35).
