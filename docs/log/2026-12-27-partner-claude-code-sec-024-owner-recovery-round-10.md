# Session log: sec-024-owner-recovery-round-10

Date: 2026-12-27
Author: partner
Tool and model: claude-code / opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/open-questions.md, docs/log/)

## Summary
Round 10 of ADR-0087 (status stays Proposed). It writes in the founders' last two answers on the Owner freeze and designs the one they decided. Text only.
- D20 (the freeze after a wrong Owner is removed): Eldon, 2026-12-27, "Yes, until complete".
- Q-984 (24) (who ends a freeze started by mistake): both founders, option A. The partner said "yes abd A for all" and Eldon said "Two of our staff". This is written as the new D22.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md:
  - New block "fourth set" quoting both answers with links (all four comments are on #950).
  - D22 designed as `lift_freeze` with its own table `freeze_lift` and the calls `confirm_lift_notice`, `object_lift`, `cancel_lift` and `complete_lift`. The text covers: who calls; who signs (two pinned staff, none who signed anything on the mistaken recovery, the recovered subject included); what is signed; which row it names; what proof; the notice to every Owner and to the person the recovery was for, which identity must confirm, and the 72-hour wait; who may object; refusals (never after `remove_wrong_owner`, so D20 holds); what it changes (the freeze only, plus the void of earlier Owner approvals); audit; thief paths; open items; tests.
  - Changed where the answers touch: the Decided by line, the label definitions, rule 1, the void rule and the Owner freeze in rule 5 (the end condition and how the writer derives the freeze), residual risks, D9, D14, the third-set header, D19, D20, the attack paths, What stays open, section 3 (No other writer, the write-method list, `rekey_blind_index`, Owner changes during a freeze), section 7 (staff references), the deletion list, tests, P6 and the prerequisites.
- docs/open-questions.md: Q-984 only.
  - Header updated.
  - (20)(b) answered by Eldon.
  - (24): the first question is answered by both founders; the second stays OPEN.
  - New (25) to (29), the founders' open items of D22.
  - Q-963 unchanged: nothing in it concerns the freeze, and "except what Q-984 keeps open" stays true.
- docs/log/2026-12-27-partner-claude-code-sec-024-owner-recovery-round-10.md: this log.
- ADR-0040 and docs/security/data-retention.md unchanged: no sentence there names the freeze, Q-984 (24) or D20.

## Decisions
- None new by the author. Writes Eldon's "Yes, until complete" (posted 17:54:20Z) and "Two of our staff" (posted 17:54:47Z), and the partner's "yes abd A for all" (about 12:37Z).
- Everything the answers do not state is marked "author addition" or "author's reading" and fails closed. Each gap is listed as Q-984 (25) to (29):
  - who the staff are and who approves their pins;
  - an Owner, or the person the recovery was for, with no working contact, or no current Owner;
  - an objection to a lift, and a new lift after it;
  - whether a founder may cancel one;
  - a `remove_wrong_owner` signed by mistake, whose freeze D22 does not end.

## Tokens or cost
Unknown.

## Next step
Eldon's side reads the new head of #997. Before Accepted:
- the founders answer Q-984 (25) to (29) and the second question of (24);
- a fresh RULES 42 read of D22;
- Eldon's line-by-line read (Tier 3).
