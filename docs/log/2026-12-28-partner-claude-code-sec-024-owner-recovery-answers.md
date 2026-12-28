# Session log: sec-024-owner-recovery-answers

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5.5 (advisor, two calls)
Plan IDs: SEC-024

Cross-lane: none (every file is on a shared path: docs/decisions/, docs/open-questions.md, docs/log/)

## Summary
Round 13 of ADR-0087 (status stays Proposed). Text only. The founders' answers to the last three D22 questions now agree, and this round writes them in. It also fixes the two Lows and two wording notes from our fix-check of round 12.
- Question 6, the second question of Q-984 (24), now agreed. An honest co-Owner whom both founders removed under D14 by mistake comes back only through a D21 recovery that both founders sign. The recovery needs:
  - the D6 proof;
  - the notice and wait of rule 5;
  - objections (D1, D8, D13);
  - the Owner freeze;
  - both founders' written finding that the D14 removal was made in error.

  One founder alone can never do it. If one founder cannot be reached, the person waits for an Owner's new invitation; the Owner freeze blocks that invitation while it holds. Being unreachable never switches on a stand-in (D11).

  The partner kept A ([comment](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8130412228) on #950). Eldon answered "Both of us sign" ([comment](https://github.com/EldonsLogic/Orrery/pull/997#issuecomment-8151382456)).
- Rule 6 exception (the author's reading, the line to read closely). Rule 6 refuses an `owner_gone` recovery while another Owner is bound. This one D21 way back is exempt from that refusal, but only when it names no Owner for removal, because the question as both founders were shown it is a company with two owners. The remaining Owners keep their roles, are told, and may object. Every other `owner_gone` recovery stays refused while another Owner is bound.
- The cost of the exception is named in A:97 and A:134. Like every recovery that becomes effective, its completion ends the Owner freeze of earlier tries. That includes the case where an Owner whom an earlier stopped try was against is still bound. To remove such an Owner, the founders name them under D14, and the exception then no longer applies.
- Questions 2 and 3 (Q-984 (26), (27)) are decided as Eldon's B, which the partner followed on 2026-12-27:
  - a lift stays refused while an Owner or the recovered subject cannot be reached, or while there is no current Owner;
  - the first objection stops a lift, and a new lift needs new proof.

  The behaviour is unchanged; only the status moved from open to decided.
- L-a: reconciliation now writes back a closed lift whose row a restore lost, as closed, with its lift id, recovery id, proof and finding hashes and `closed_by`, and never as pending or effective. The text now says plainly that the refusal of a spent proof hash works only on the lift rows the store holds.
- L-b: Q-984 (25) gets back the condition "and no other Owner is bound". With two or more other working Owners there is no such way out, and the freeze holds (fails closed).
- Wording notes:
  - A:99 no longer says that the partner's "9. A" answered a card that listed A for each question.
  - A:99 and Q-984 say that Eldon's last change to question 6 was typed, not given by button.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md, lines:
  - 6 and 33: decision and round markers.
  - 37 and 40: what the finding states.
  - 50, 51 and 57: the rule 6 exception.
  - 97: D21, question 6.
  - 99: the answers and the two wording notes.
  - 101: D22 head.
  - 103: L-b.
  - 106 and 108: questions 2 and 3, and L-a.
  - 107: question 2.
  - 113: answered.
  - 134: attack path.
  - 136: what stays open.
  - 216: tests.
  - 246: P6.
- docs/decisions/INDEX.md: the ADR-0087 row now says answers of 2026-12-26 to 2026-12-28.
- docs/open-questions.md: row Q-984 only (header, second question of (24), (25), (26), (27)).
- docs/log/2026-12-28-partner-claude-code-sec-024-owner-recovery-answers.md: this log.

## Decisions
- No new decision by the author. The founders' answers are quoted with links. The rule 6 exception and the `owner_gone` case of the way back are marked as the author's reading.

## Tokens or cost
Unknown.

## Next step
SEC-024: the side of Eldon reads only what changed in round 13. Still owed before Accept: Eldon's line-by-line read (Tier 3) and a different-model read of the new text.
