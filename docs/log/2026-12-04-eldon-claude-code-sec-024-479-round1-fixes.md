# Session log: sec-024-479-round1-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: SEC-024

## Summary
Addressed the partner's round-1 findings on #479 in ADR-0087 (commit ccb78c49): the ADR-0061 draft (#277) is replaced rather than kept as a second design, the stored subject becomes a per-tenant keyed HMAC, every write method is listed with its caller, the tenant's home region is pinned once, and two founder questions are recorded (Q-736, Q-737).

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: ADR-0061 draft superseded in Alternatives; `member_binding` holds a pairwise `subject_hmac`; closed writer list; `tenant_state.home_region`.
- docs/decisions/INDEX.md: ADR-0087 summary line.
- docs/open-questions.md: Q-736 (work placed on PLT-031 and PLT-003) and Q-737 (history retention against crypto-erase).
- This log.

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
What the next session should pick up, with plan IDs.
