# Session log: sec-024-owner-recovery-round-11

Date: 2026-12-27
Author: partner
Tool and model: claude-code / opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/open-questions.md, docs/log/)

## Summary
Round 11 of ADR-0087 (status stays Proposed). It closes the two Mediums and six Lows of the RULES 42 security read of round 10 (head 92b875a6), all on D22 (`lift_freeze`, ending an Owner freeze started by mistake). Text only. Goal: a lift is as strict as a recovery.
- M1: a stolen identity key now counts against a lift as it does against a recovery. `freeze_lift` gets `identity_key_ids` and the close `key_stolen`; rule 2's S02 key-id list names the lift's three identity messages; `complete_lift` refuses and closes on a stolen key, in the same words as `complete_recovery`.
- M2: nobody who gains from a lift may sign it. The excluded people are a current Owner, an Owner named for removal, the person whose objection stopped the try, and every founder and stand-in. The writer enforces this by refusing a signer whose pinned customer account is bound as any member of the company. This is checked on stored rows, never on the effective set. It is the author's reading, the strict side, and is put to both founders in Q-984 (25). What the writer cannot see (ADR-0007, UNVERIFIED) is stated, with what stops it meanwhile.
- In D22 a current Owner is every stored Owner assignment, never the effective set, for the exclusions and for the notice check. That is the strict side. A mistaken try of the `key_leaked` kind can never be lifted, because its close leaves the Owner with no login link to compare; that Owner needs a recovery anyway. Like a recovery's completion, `complete_lift` needs `audit-staff-ref-key` reachable, so a founder's cancel is never blocked.
- Lows:
  - L1: the 14-day lapse, checked at completion and by the timed step.
  - L2: the objection-window statement.
  - L3: an explicit completion list replaces "none of the refusals above applies".
  - L4: section 7 staff references for the lift's second staff signer.
  - L5: the clock rule, the approval-time margin, the lift's void in the attack path and in section 3, and stand-ins.
  - L6: the missing tests.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: the label list and clock rule (section 2), rule 2, the void rule in rule 5, D22 (stored, who signs, refusals, notice, closes, completion, what it changes, audit, open, tests), the attack path on stored approvals, section 3 (Owner changes during a freeze, timed lapse step), the section 3a test, section 7 staff-reference computation, What stays open and P6 (who may not sign).
- docs/open-questions.md: row Q-984 only, item (25).
- docs/log/2026-12-27-partner-claude-code-sec-024-owner-recovery-round-11.md: this log.

## Decisions
- None new by the author. Every addition is marked author addition or author's reading and fails closed; the exclusions of M2 are listed in Q-984 (25) for both founders to change.

## Tokens or cost
Unknown.

## Next step
A fix-check of D22 by the same reviewer model as round 10, then Eldon's line-by-line read (Tier 3). The founders answer Q-984 (25) to (29) and the second question of (24).
