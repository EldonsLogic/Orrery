# Session log: gov-091-review-fix

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-091

## Summary
Applied the one non-blocking fix from the round-1 review of PR #533: ADR-0080's "Cost: transactions" line no longer says the engine adapter handles business-record postings; business records go through the business-operations contract (ADR-0089, Proposed, PR #513). Merged main first.

## Files touched
- docs/decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md: Consequences, "Cost: transactions" (ADR still Proposed, amended in place).

## Decisions
- None new; follows GOV-091's decision (contract read and write path). A reversal of a posted business record is a contract operation that 0.1.0 does not have (needs a minor version and an ADR).

## Tokens or cost
Unknown.

## Next step
Tier 3 line-by-line and the partner's review of #533; CMP-015 wording (partner); HRMS read operation row after #513 merges.
