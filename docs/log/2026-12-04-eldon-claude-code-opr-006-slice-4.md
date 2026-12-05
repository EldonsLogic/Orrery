# Session log: opr-006-slice-4

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-006

## Summary
OPR-006 slice 4: optional customer and branch filters on revenue, net revenue and order count; new tax-exclusive `sales.revenue_net` (tax-inclusive `sales.revenue` unchanged). Tests first (21 pass). Q-669 and Q-670 answered with marked proposals; section 8 updated. Needs an Opus review.

## Files touched
- services/operate/metrics/registry.py, service.py: dimensions, net revenue, catalog lists dimensions
- services/operate/tests/metrics/test_metrics.py: 9 new tests
- docs/product/semantic-layer.md: sections 1, 7, 8
- docs/open-questions.md: proposals on Q-669, Q-670

## Decisions
- None accepted. Proposals only: Q-669 option (c); Q-670 additive emitter fields (partner lane).

## Tokens or cost
Unknown.

## Next step
Opus review; Eldon and the partner answer Q-669 and Q-670; contract entry for `sales.revenue_net` (tool-api); group-by slices (OPR-006).
