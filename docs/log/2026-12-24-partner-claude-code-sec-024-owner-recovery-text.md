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

## Round 1 fixes (#992, security review of 2026-12-24 at 2717b8f2)
Tool and model: claude-code / opus-5.5 (advisor, two calls). Answers every Medium (M-1 to M-8, M-6b) and Low (L-1 to L-6) of the different-model security review of #992 in ADR-0087, changed lines only, marked "round 1"; Status stays Proposed.
- M-2: one definition, "open recovery" (`pending`, or `cancelled` with `binding_removed` false); every recovery rule follows the `memberRef` whatever HMAC key id; `rebind_subject` refused for that `memberRef`; a close deletes its binding row under any key id. `assignment-read` gets a read of three `owner_recovery` columns (author addition).
- New `owner_recovery` columns: `assertion_hash` (L-3), `signers` (M-3), `closed_by` (M-6), `binding_removed` (M-2), `notice_confirmed_at` (M-1, M-4); new method `confirm_notice` (M-4); clock rule (M-5); pin changes need the other founder's recorded approval (M-7); failure reporting and a residual risk for a late objection (M-8).
- M-6b written as open for the founders (P7): store-row deletion timing against the ADR-0040 recovery window (clash with ADR-0040 item 15) and deletion during an open Owner recovery; until decided `deprovision_tenant` is refused, also without a verified no-hold result.
- Open points P6 (Owner recovery, each with its fail-closed rule) and P7 added; unmarked author additions marked.
- No number added that no founder gave. Not edited (other owners): the stale security review note and Q-737.
- Eldon's line-by-line review of #992 (APPROVE at 2717b8f2, 2026-12-24 18:08Z) answered in the same change, marked with his review: Medium 1 (with M-1, M-4, M-5), Medium 2 (every pinned founder alerted), Medium 3 (`member_binding.recovery_id` in the signed row set; read grant), Medium 4 (staff account id in the record, stored as hash), Medium 5 (one hour and single use back on `set_serving` and the deletion approver), Medium 6 (an objection that cannot be checked holds the row), Medium 7 (writer reads the hold, evidence stored at deletion start, ADR-0040 item 15 sentence named), Medium 8 (`complete_recovery` sets `owner_enrolled`; refusal for a subject bound as another member named), Lows 1 to 6. His five founder questions are not written into the text; they go to the partner through the coordinator. The open-questions row he asks for (Low 5) is not in this PR (file not owned here).

## Round 2 fixes (#997, Eldon's line-by-line review and our fix-check at 4a7e9dcd)
Tool and model: claude-code / opus-5.5 (advisor, two calls). Answers Eldon's REQUEST_CHANGES of 2026-12-24 18:37Z (High 1, Mediums 1 to 6, Lows 1 to 8) and our own fix-check N-1 to N-5 in ADR-0087, changed lines only (27 lines), marked "round 2"; Status stays Proposed; no number added that no founder gave.
- High 1: a rejection, objection or cancel is accepted only while the row is `pending`; a close deletes only the binding row carrying this `recovery_id` (under any HMAC key id) and sets `binding_removed` also when there is none; tests for a cancel of a refused and of a cancelled row. M-2 of round 1 still holds (walk-through in the PR text).
- N-5: any other binding write for a `memberRef` with an open recovery is refused (`remove_member`, invitation acceptance, approved membership actions); `complete_recovery` checks the binding still carries the `recovery_id` and the enrolled subject (`enrolled_subject_hmac`); `recovery_id` and the recovery state are in the signed row set (also Eldon Low 6).
- N-1 and Eldon Medium 2: columns `objection_hold` and `notice_recipients_hash`; nothing clears the hold; any close of a held row records `closed_by = objection`.
- Eldon Medium 1: a pin change needs both founders pinned before the change; Medium 4: `set_serving` and deletion-approval signatures carry purpose and signed time; Medium 5 and N-2: `start_deprovision`, `undo_deprovision` and `tenant_state.deletion_evidence_hash`, a deletion request accepted once per tenant (an undo does not un-spend it), a retry may finish its own one-sided tombstone; Medium 6: completion needs identity's no-objection statement issued at or after `not_before` and not ahead of database time (narrows the round 1 M-8 residual; an objection reaching identity after the statement stays a residual bounded by the open expiry).
- Lows 1 to 8 and N-3, N-4: staff reference only, P6 question 2, `owner_enrolled` by `complete_recovery`, routine key retirement waits for the writer's test, S02 key rule for every identity message, signed recovery state, new tests, epoch and Owner taken only from store-signed data (which writer read gives them to the founders is open, P6).
- Founder decisions written as open with their fail-closed rule, no recommendation: Medium 3 (an existing member as recovered Owner), the second half of Medium 1 and Eldon's question 7 (new P8), Eldon's question 6 (in P7), and #992 question 2 (in P6). The open-questions row is the coordinator's.

## Round 2 fix-check leftovers (#997, N-6 to N-9 at e2809025)
Tool and model: claude-code / opus-5.5 (advisor: rate-limited, no call succeeded). Answers the four leftovers of our fix-check of #997 in ADR-0087, in place (9 lines changed, none added or removed), marked "round 2 fix-check"; Status stays Proposed; no number added.
- N-6 (Eldon Medium 6, partly met): an objection sent in time that expires unrecorded is re-issued by identity for the same recovery id only, until recorded; the no-objection statement now says "no objection that is not yet recorded" (A:41, 46, 48, 50).
- N-7: the Owner's deletion request carries a request id and signed time; `undo_deprovision` is refused once a sink tombstone exists; who authorises an undo is written as open (P7) with the interim "undo refused" (A:82, 123, 128, 157).
- N-8: an incident row (`cancelled`, `binding_removed` false) is finished only by a two-founder reconciliation correction that deletes the binding carrying its `recovery_id` and sets `binding_removed` (A:32).
- N-9: the P8 interim now lets a rotation after a suspected leak run (Accepted ADR-0038 item 7); only the founder-approved retired listing waits (A:157).
