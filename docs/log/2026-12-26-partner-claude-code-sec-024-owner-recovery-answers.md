# Session log: sec-024-owner-recovery-answers

Date: 2026-12-26
Author: partner
Tool and model: claude-code / opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/security/, docs/open-questions.md, docs/log/)

## Summary
Brings both founders' answers of 2026-12-26 to the seven questions of #997 into ADR-0087 (status stays Proposed) as D6 to D12, with the review points still owed at d303e45f, marked "round 5".

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: new block "Founder answers of 2026-12-26" (D6 proof and check channel; D7 one way for died, left or lost access, with the binding swapped at completion; D8 a second objection goes to both founders; D9 the way back after a wrong recovery; D10 undo of a deletion; D11 switching on a stand-in; D12 the settings table), attack paths and what stays open. Also: stolen key marks inside the versioned pin set, the first pin set only when no company exists, the last accepted set and a crash between prepare and confirm, a late objection after a cancel, trial deletion evidence, and a sentence that no refusal is built yet. P6 to P8 rewritten.
- docs/decisions/ADR-0040-tenant-provisioning-service.md (Proposed): item 15 sentence on who deletes the store rows; item 17 abandoned-trial period and trial evidence; item 18 who may cancel a deletion, the 30-day window and 35-day backups.
- docs/security/data-retention.md: undo window and backup period only (D-5, the backup part of D-1, the cancel sentence).
- docs/open-questions.md: Q-737 stale words; new Q-984 for what is left of P6 to P8.
- docs/decisions/INDEX.md: the ADR-0087 row.
- docs/log/2026-12-26-partner-claude-code-sec-024-owner-recovery-answers.md: this log.

## Decisions
- None new. Writes both founders' answers of 2026-12-26 on #997: the partner, "go on, proceed with the recommendations"; Eldon, "Yes, A" on questions 1 to 6, "Yes to all" and "Yes to all five" on question 7. Text beyond what both founders were shown is marked "author addition".

## Tokens or cost
Unknown.

## Next step
A different-model fix-check of the round 5 text and Eldon's line-by-line read (Tier 3, RULES 42). Q-984 items stay refused until set; the lawyer points stay UNVERIFIED. Q-963 on main is about the same questions and needs a matching note when this branch takes main.

## Round 5 fix (security review of the round 5 text, RULES 42 FAIL for High 1)
Tool and model: claude-code / opus-5.5 (no advisor call in this round). Changed lines only, marked "round 5 fix"; Status stays Proposed.
- High 1: a second objection is kept per objector (`second_objections`, with the objector's `memberRef`); both founders' `go_on` settles that objector for the recovery; another notified person's objection needs its own decision and never clears one already made.
- Mediums closed in the text where failing closed is enough: `remove_wrong_owner` preconditions, a spent signature (`owner_removed`), one-hour age and notice to the removed Owner (M4); `requester_shut` also cleared by the member's removal (M5); `deprovision_tenant` refused earlier than 30 days after `deletion_started_at` (M6); residuals named for a held objection (M1), a thief's second Owner (M2) and a signup channel that is the Owner's own phone (M3).
- Founder choices left open and refused in Q-984 items 13 to 18 (held objection, thief's second Owner, signup channel, clearing the shut login, deletion refused until the export check, a way back for a founder switched off by a stand-in).
- Lows b to e, g, h in words; Q-963 marked answered with what stays open in Q-984. Low f (data-retention D-1 abandoned-trial period) not changed: outside this session's paths there.
