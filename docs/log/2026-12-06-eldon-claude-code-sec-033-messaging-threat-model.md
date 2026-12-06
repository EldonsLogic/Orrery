# Session log: sec-033-messaging-threat-model

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Sonnet 5.5 drafted; Opus was advisor only, twice)
Plan IDs: SEC-033

## Summary
Wrote docs/security/threat-model-messaging.md: 64 threats (MT-01 to MT-64) across the eight required classes plus data protection, 64 named test ideas (MT-T01 to MT-T64), owner rows, a coverage matrix and 34 open questions (20 at first draft, 11 added after the line-by-line review, 3 after the cross-vendor review). Checked against the DSC-022 contract v0.1.0 and ADR-0078 on PR #394 (not yet on main, cited by path, not linked).

## Files touched
- docs/security/threat-model-messaging.md: new
- docs/PLAN.md: SEC-033 set to doing (owner eldon)
- docs/log/: this log

## Decisions
- None. No ADR. No entry added to docs/open-questions.md (outside this row's allowed paths): the open questions are local ids Q-MT-1 to Q-MT-31 inside the threat model, to be moved into open-questions.md by the founder or the next session. Eldon's decision needed on which to move.
- Advisor 1 (before approach) added: routing by recipient account id only, one number per purpose, onboarding takeover, bot loops, outbound idempotency, STOP vs erasure. Advisor 2 (before done) found false "designed" claims, wrong owner rows (SEC-013 vs SEC-002, WEB-018, SEC-004) and one contradiction; all fixed in the file.

## Tokens or cost
Unknown.

## Next step
Eldon line-by-line review (Tier 3), different-model security review, then set SEC-033 done at merge. Recheck when PR #394 merges. DSC-024 acceptance tests should use the MT-T ids.
