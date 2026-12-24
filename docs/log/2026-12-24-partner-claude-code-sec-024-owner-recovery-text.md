# Session log: sec-024-owner-recovery-text

Date: 2026-12-24
Author: partner
Tool and model: claude-code / opus-5.5 (advisor Opus 5.5, two calls)
Plan IDs: SEC-024

Cross-lane: approved by eldon (2026-12-24 17:32Z, comment on PR #479: "your side may write the change")

## Summary
Closes the gaps in the Owner recovery text of ADR-0087 (Proposed, status unchanged) that the different-model read of 2026-12-24 11:33Z found: H1, H2, H3, H4 and M3, as both founders agreed on #479 (partner 17:09Z "W: A"; Eldon 17:32Z). The wording fixes H5, H6 and M1 of the same read are added and marked "wording fix, for Eldon's review", as Eldon allowed. Text beyond the read's own wording is marked "author addition".

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: section 2 Owner continuity rewritten as key retirement, founder identity and rules 1 to 6 (each with who, what is checked, what is stored, failure and a test), new `owner_recovery` table and the review, objection, cancel, enrolment and completion steps, residual risks and a gap table; sentences elsewhere that would contradict the new rules: Context (M1), section 2 `bootstrap_marker`, section 3 write-method list and `set_serving` founder evidence, section 5 reconciliation (H5), section 6 effective set, section 9 deprovisioning (H6), section 10 recovery tests, Consequences "Decided" bullet, Supersedes (M1).
- docs/log/2026-12-24-partner-claude-code-sec-024-owner-recovery-text.md: this log.

## Decisions
- None new. Applies the partner's "W: A" and Eldon's yes of 2026-12-24 on #479. Values not given by a founder or the read stay open in the text: any delay above 24 hours, the assertion expiries, when an overdue pending recovery lapses, how identity finds the previous Owner's contacts from an opaque `memberRef`, a previous Owner with no verified contact, a new recovery after an objection, and which service calls `confirm_enrolment` for a recovered Owner.

## Tokens or cost
Unknown.

## Next step
Eldon reviews the changed lines of ADR-0087 line by line (Tier 3) and the RULES 42 fix-check of the changed lines by a different model. Not edited here (other owners or out of scope): the security review note still says the #479 amendment awaits the partner's fix-check; Q-737 in open-questions still says the amendment is not decided; INDEX.md may need to list the partial supersession of ADR-0060 when ADR-0087 is Accepted.
