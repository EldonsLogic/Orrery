# Session log: plt-003-adr-0040-0103-text

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder for coordinator brief c243, text PR A)
Plan IDs: PLT-003

## Summary
Text-only update of two Proposed records (ADR-0040 and ADR-0103) and one passage of the provisioning detail doc, so that they state what both founders have already answered and what main now does. Both records stay Proposed; nothing new is decided.

## Files touched
- docs/decisions/ADR-0040-tenant-provisioning-service.md: item 22 records Q-832 (option A, both founders, 2026-12-19) and the D16 admission-check signal with sources, and keeps the non-parking rollout case treated as a signal until both founders confirm; item 17 names the abandoned-trial inactivity period as deferred to policy row AP-TRIAL-01 (D-1 of data-retention.md); item 16 names ADR-0042 (Proposed) as the open design the drain gate waits on; item 21 names the public-host-bind timing as an open point with a proposed reading, both founders to confirm, the stricter text standing until then.
- docs/decisions/ADR-0103-provisioning-effective-hooks-admission-check.md: stale facts fixed (PR #575 merged 2026-12-10, ADR-0099 Accepted, hooks on main at 4dc65d44 including `before_job`, `after_request` and the RQ Worker override); `before_job` guard named in Decisions 1 and 2 and the test list; D16 carry-over updated; queue close at close_access (which runs for suspend and delete) named as an open point with a proposed owner (whichever workflow runs close_access; PLT-004 triggers it and owns reopening), both founders to confirm.
- docs/architecture/tenant-provisioning.md: section 9 D-3 marked resolved (Q-832), pointing at ADR-0040 item 22.

## Decisions
- None. Fix round 1 decides nothing either: the unblocked-cancel rule and the queue-close timing are held strict and put to the founders. Proposed owners (queue close) and the proposed item 21 reading are marked "both founders to confirm".

## Fix round 1 (coordinator brief c244, Claude Opus 5.5)
After the RULES 42 review of PR #963 at d8da31fa (Claude Opus 5.6: diff PASS, ADR-0103 design FAIL on one High):
- ADR-0040 item 22: the partner's Q-832 answer is labelled as option A ("A"), with the card's option text; a block with any security cause stays a security stop; agents never resume or cancel in any state; item 21's proposed reading relies on ADR-0103's close until `ready`; who may cancel a workflow that is not blocked is named as open, with both founders and a written reason required until they decide.
- ADR-0103 (still Proposed; additions marked "added 2026-12-24"): every listed process must show a start-up record, written only by a distinct start-up step, that the ADR-0099 3.7 part A replacements and the new worker and scheduler gate were in effect before it served, else the check fails (reporting mechanism UNVERIFIED, Decision 4 bench test); workers attached to the queues are compared with the unit list; a new, replaced or restarted unit is held back until it passes (a unit check; admitted sites stay open); the "process started after" alternative is dropped; the closing rule and cancel run until `ready`; `delete_site` refuses unless the record is closed; "or cancel" restored from Q-832; the queue-close text settles who, not when; stale facts fixed (pinned v15.131.0, scheduler, weekly event, ERP-048 row, `doc_events` guard).
- docs/architecture/tenant-provisioning.md: reviewer nicknames removed from the test table (ADR-0040 item 26).
- The design needs a re-check by a different model before RULES 42 (b) can pass.

## Tokens or cost
Unknown.

## Next step
PLT-003: cross-model read of the A hunks and of ADR-0103; then one founder card for ADR-0039, ADR-0040, ADR-0041 and ADR-0103, and Eldon's line-by-line of what changed since his last reviewed heads (ADR-0040 at d39e4821 on #453; ADR-0103 at 9c63bb04 on #602).
