# Session log: opr-006-review-fixes-516

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-006

## Summary
PR #516 Opus review Mediums fixed. (1) Filtered metric queries now refuse MET-006 when a credit note in the window lacks the filtered field (was silently dropped, overstating revenue); tests added first. (2) Documented the `sales.revenue_net` availability trap in semantic-layer.md section 7 and Q-670 (keep it out of the chat allow-list until the emitter carries `tax_total`; emitter must copy customer/branch onto credit notes, send string ids). Tests: metrics 23 pass.

## Files touched
- services/operate/metrics/registry.py, tests/metrics/test_metrics.py
- docs/product/semantic-layer.md, docs/open-questions.md (Q-670 note)

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
Review round 2 of #516; Low items 3 and 4 (tool-api enum, public dimension-name export) stay follow-ups (OPR-006).
