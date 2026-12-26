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

## Round 6 (both founders' answers to Q-984 items 13 to 18, and the words owed before Accepted)
Tool and model: claude-code / opus-5.5 (advisor, two calls). Status stays Proposed; changed text marked "round 6".
- Both founders chose A on Q-984 items 13 to 18 on 2026-12-26, in the safer wording of 12:46Z: Eldon typed his answers from 12:46Z to 12:57Z ([comment](https://github.com/EldonsLogic/Orrery/pull/997#issuecomment-8093562960)); the partner typed "A for all as recommended" at 14:11:33Z ([comment](https://github.com/EldonsLogic/Orrery/pull/997#issuecomment-8095033131)). Neither said that they read the ADR; no approval.
- ADR-0087: new block D13 to D18 (held objection decided by both founders only on a repeat; Owners a thief added named by both founders, told, given the full wait and removed only at completion, also used for the Owners a wrong Owner appointed in D9; a signup check channel only when it belongs to someone other than the Owner; reopening the shut login after the D6 proof and a sign-in reset; no company deletion before the export check, built before the first real customer; the lawyer's withdrawal brings a switched-off founder back with no veto). Rules written where they apply; P6 to P8 and the attack paths updated.
- Owed words: Eldon's Medium (a repeat row that lapses or closes with an undecided entry records `closed_by = objection`, the same words in rule 5 and D8), his two Lows (a signup channel changed later never counts; one-hour age for the `objection_decision`, `undo` and `activate` signatures), our N1 (a settled objector's later objection alerts every founder), N2 (`notice_member_refs`), N3 (stale words at the attack paths and P8; ADR-0040 item 17, which is Proposed, so edited in place).
- ADR-0040 and data-retention: no deletion before the export check (D17); the 90-day trial period counts only once a named founder sets it.
- Q-984: items 13 to 18 closed with both founders' words, time and comment; new (19) where the founders read the signup channel, and (20) and (21) founder questions on new Owner appointments during such a recovery and on an Owner named for the first time in a repeat, each kept on the strict side until set; Q-984 (14) as shown named no removal of later Owners at once in D9 (question 4 of 2026-12-25 neither), so D9 now uses the D14 route for them.

## Round 7 (the one fix round after the security check of round 6, RULES 42 FAIL for one High)
Tool and model: claude-code / opus-5.5 (advisor, two calls). Status stays Proposed; changed text marked "round 7". No founder read this text; nothing here is an approval.
- High: the round 6 exception that let an Owner named for removal for the first time in a repeat close that repeat is removed in every place (rule 5, D8, D14, tests, P6); every objection to a repeat goes to both founders, as both founders decided in D8. Q-984 (21) closed as no founders' question.
- M1: a strict Owner freeze in rule 5 (no Owner added, no Owner role changed or removed, no binding written for an Owner) while a recovery that names Owners to remove is open and from the removal of a wrong Owner until the new recovery ends, the strict side of Q-984 (20) until the founders answer; completion refused while the Owner place holds no Owner role; new founders' question Q-984 (22) for an Owner role taken away before or between tries (until set, no recovery completes).
- M2: one written finding of both founders per named Owner (why that Owner qualifies: a thief added them or, after a wrong recovery, the wrong Owner appointed them), inside the signed record; an attack-path line for an impostor or an ownership dispute; the `key_leaked` exclusion marked as the author's stricter reading.
- M3: the first sign-in after the reset of a reopened login goes through the founders' check channel or happens in person; reopening stays refused until identity's reset flow is named (Q-984 (23), technical).
- M4: every "Shown" line of D13 to D18 now says what both founders were shown, what only Eldon's card showed and what comes from the A wording of 12:46Z; Q-984 (14) to (16) the same.
- Lows: reset statement and undo request added to the signing-key rule; withdrawal of a stand-in letter has no upper age (reason given), its leftovers listed under P8 and Q-984 (7); Q-984 (14) carries the D9 change; trials marked as a reading; a held-row sentence reordered. Q-984 (19) marked technical, with where it is named. The export check of item 17 is proposed for plan row DAT-006, moved to G2; the plan is not changed (a plan pause holds).
