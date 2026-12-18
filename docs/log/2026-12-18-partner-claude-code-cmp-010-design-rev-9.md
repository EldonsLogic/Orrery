# Session log: cmp-010-design-rev-9

Date: 2026-12-18
Author: partner
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: CMP-010

## Summary
KSA VAT return design revision 9: records the answers to Q-615 to Q-626 and Q-628 (answered 2026-11-26 by Eldon, agreed by the partner 2026-11-27) in section 12.1 and updates only the body text that depends directly on an answer. Partner's instruction (2026-12-17 22:33Z, answer "3. A" to a coordinator decision card, given in a side chat outside the repo and recorded on main in docs/log/2026-11-26-partner-claude-code-partner-g1-sprint.md, entry ~22:35Z 2026-12-17): record the answers only; touch nothing the accountant reviewers marked Change or Disagree. Tier 3 (tax design, docs only).

## Files touched
- docs/compliance/ksa-vat-return.md: status line to revision 9; §3 intro (Q-615, Q-616); §5 Box 9 and diagnostic bullets (Q-616); §6 signs (Q-617, pointer only, no sign rule change) and note deadline (Q-624); §4 mixed zero-rated sentence (Q-623, R-RECON unchanged); §7 stage 3 (Q-618); §12 answered subsection 12.1; new §14 change history.
- docs/log/2026-12-18-partner-claude-code-cmp-010-design-rev-9.md: this log.

## Decisions
- None taken. Held passages (accountant review 1 section 5, review 2 F21): §1 all or nothing, §4 allowed sources and sales without a tax invoice, §6 periods, input notes, input timing, special cases and corrections, §8 refused result, §9 refusal table, §3 Box 7 row, test vectors T12, T20, T24. Recorded in §12.1 but not applied: Q-620, Q-621, Q-622, Q-626 and Q-628 (held passages); Q-623 (conflicts with T22, one subtotal with two reasons, and with review 1 H4/H5 and Q24; the T22 accept-or-refuse choice is added to Q-810); and the Q-617 purchase-side rule (recorded; sign rule unchanged until the live-portal test). The founders decide with Q-810 and Q-901.
- Q-627 is a BPL-039 question (resolved), not a CMP-010 question, so 13 answers are recorded, not 14.

## Tokens or cost
Unknown.

## Next step
- Eldon's line-by-line review of revision 9 (Tier 3, tax design, docs only).
- Founders: Q-810 and Q-901 decide the held passages; Q-811 still lists Q-615 to Q-618 as open although open-questions marks them answered; the coordinator adds the T22 accept-or-refuse choice to the Q-810 row before merge (CMP-010).

## Fix round 1
Answers Eldon's line-by-line review (Option B items 1, 2, 3, 4, 5, 9, 12, 13, 14, 15, 17, 18, 19, 20) and his REQUEST_CHANGES review, and the round-1 review by Claude Fable 5.2 (Mediums M1 to M3; Lows L1, L2, L5, L8), both at head 0fdccb19. Q-623 reworded neutrally in §4 and §12.1 (the "invoice-issuance" reading removed); §12 heading note restored and Q-267 and Q-8 relabelled ANSWERED 2026-11-26 in open-questions, not yet applied here; §2 note on sources taken from open-questions answers (UNVERIFIED, not re-fetched); §5 Box 9 example mismatch sent to LEG-026; §12.1 Q-620 caveats, Q-621, Q-622 and Q-626 neutral wording, Art. 45, 58(1) and 59(1) cites under Q-816, the stale §6 boundary sentence named, §9 column note; §13 in question-pack terms; this log. No rule, rate, refusal, box mapping or test vector changed; no held passage edited. Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent); advisor calls: 2.
