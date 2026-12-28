# Session log: BPL-017, a warning before approval, withdrawing an approval, and who may say "no personal data"

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-017,BPL-016

## Summary
Eldon's answers to items 56 and 60 of #921 are built, in the store, the factory and the review screens. An existing CI step now refuses a pull request that takes `storesPersonalData` away from true without the named review. Stacked on #1018.

## Files touched
- `services/blueprint/component_request/`: `warnings`, `withdraw`, status `withdrawn`, reopen from it, the mark of the latest version, codes `CRQ-027` to `CRQ-029`.
- `services/blueprint/factory/foresee.py` (new): every reason the factory would refuse a request, with one way out each, from the drafter's own checks. `drafting.py`, `approval.py` and `codegen/gate.py` give all their problems instead of only the first; what they refuse is unchanged.
- `web/app/src/factory/`, `web/app/src/components/factory/`: the warnings above Approve, both approvals, withdraw and open again. Still on made-up records.
- `scripts/check_component_reviewers.py`, `.github/workflows/ci.yml`: the personal-data rule, with the base commit of the pull request.
- `evals/harness/factory_drafting.py`: passes the check to the store.
- Guides of both folders, ADR-0065 (still Proposed), the BPL-017 row.

## Decisions
- No new founder decision. Items 56 and 60 are Eldon's answers on #921 (2026-12-24).
- With a host clock, a request can now be decided or withdrawn more than an hour after the store's last event. Before, the store refused that (`CRQ-014`), so an approval could not have been withdrawn the next day. Without a host clock the limit stays.
- A withdrawal needs one verified reviewer, no founder and no working check, so nothing holds up a stop.

## Checked
See the pull request for the commands and results.

## After the first review (claude-sonnet-5-6, head 62141afe9)
- Two versions of one component that differ in `storesPersonalData` no longer fail later pull requests: a manifest is compared with its own file and version first.
- The store makes one change at a time in one process, so two approvals at the same moment follow the same rules.
- A new component with no valid `origin.source` counts as drafted by an AI. Recommended option on Eldon's general word of 2026-12-24; partner pending (ADR-0065).
- The review page says its records are samples, and the note under a request's id can be read again.

## After the second review (claude-sonnet-5-6, head a5c73d4c1)
- The store lets go of its lock while the model is asked, so a withdrawal never waits for a model. An answer for a request that went on meanwhile (another draft, a withdrawal, a reopen) is thrown away; evidence that came in is kept.

## Tokens or cost
Unknown.

## Next step
The five items left in the BPL-017 row. First the host: it wires the store, the port, the founder list and the warnings check, and keeps the latest marks apart from the records. PLT-040 (partner) serves the screens and needs `warnings`, `seen`, `withdraw`, `reopen` and `approvals`.

## 2026-12-26: #1018 taken in, with what #1000 changed after its review (281441a99)
Tool and model: claude-code / claude-opus-5-6.
- The store's own lock of this branch is gone (`_sealed`, `_dirty`, release and acquire in `draft`). `withdraw` and `reopen` work on a copy and store it whole, as every change does since #1000. An approval no longer holds the others while the founder list and the warnings check answer.
- `approve` asks the warnings check next to the founder list and reads the record again after both.
- The mark of the latest version is written together with the record, under the lock (`_out`). A reader that finds the two apart looks at both again under the lock; without that, a record that changed while it was read would be reported as an older copy (`CRQ-029`).
- Who asks for a request while it is approved is barred after a withdrawal and a reopen. The approved record stays as it is; the store keeps the name (`_asked_since`) and `reopen` writes it into the history.
- Tests: `test_overlapping_withdrawals.py`, ordered with events. It replaces `test_two_approvals_at_the_same_moment_follow_the_same_rules`, whose result now depended on timing. The tests of #1000 pass here unchanged.
- ADR-0065 and `component_request/README.md` describe one way to store a change. The ADR names the log behind the answer on a missing `origin` and says that no answer of Eldon to it is recorded.
- Seen, left as it is: the review screens gray out Approve only for the latest requester, drafter, submitter and attester, not for everyone the history names (`web/app/src/factory/model.ts`). The store refuses the others.
- After the second read of this branch (claude-sonnet-5-6, f08179c0: pass): #1018 taken in again. A withdrawal between the last look and the move now takes the draft or candidate back, for both parts and the promotion, so `factory/README.md` says when a withdrawal stops things. A withdrawal does not free a founder who asked or attested (`component_request/README.md`, "When no founder is left").

## 2026-12-26: the partner's review of a2372ea1 closed, new #1018 taken in
Tool and model: claude-code / claude-opus-5-6. Review: RULES 42 PASS, five Low, by Claude Sonnet 5.5 for the partner.
- **L2, which approval it was.** `record_version` carries the number of the history event that decided it (`decided_by_event`), and the promotion compares it. Seen first in a failing test: a request that was withdrawn, opened and approved again by the same people in the same second, with the same draft, let the draft of the earlier approval be promoted.
- **L5, a manifest that cannot be read.** `existing_names` refuses with `library_unreadable` (`FDR-020`) instead of raising a raw error, so the approver is told, with the way out `operator`, and not `CRQ-028`. It no longer turns the way out of the other reasons into `engineer`.
- **L1, words.** `component_request/README.md` says that the second approver can see a warning the first never saw, and where the codes of the first are (`detail.warnings` of `approval_recorded`). The screens do not show them yet.
- **L3, words and a question.** Whether a reviewer may take back their own yes while the request is in review is Q-1003 (c), open for both founders.
- **L4, words.** Both READMEs say that nothing marks a candidate whose approval was withdrawn, and that this is for the host and PLT-040 (`contracts/events.md` has no event for it).
- **Corrected record.** The line above and ADR-0065 said that Eldon's side had taken the answer on a new component with no `origin`. It has not: the point came up after the general word of 2026-12-24, so it is open for both founders, now Q-1003 (b). The check stays on the recommended option.

## 2026-12-27: the second read of e32e6d2d closed, new #1018 taken in
Tool and model: claude-code / claude-opus-5-6. Read by claude-sonnet-5-6: pass, one Low.
- **Low, the folder of the earlier approval.** A request that was withdrawn, opened and approved again with the same draft was refused with `draft_exists` until a person deleted the old folder. The folder name and the model call are bound to the approval now (`decided_by_event`), so the new draft gets a folder of its own. The old folder stays, and its draft cannot be promoted. Seen first in a failing test, for both parts.
- **The clock rule** has a row of its own: Q-1008, open for both founders. The code is unchanged.
- #1018 taken in: characters nobody sees by Unicode class, web addresses and ordinary code settled by samples, and who drafted or submitted before a reopen may not approve. The last one counts after a withdrawal as well.

## 2026-12-27: #1018 taken in again (characters nobody sees, in the request as well)
Tool and model: claude-code / claude-opus-5-6.
- No text of a request may hold a character that its approvers do not see. The rule and the ways in are in `component_request/README.md` of #1018. Here `withdraw` is one more action that brings no text (tested).
- An approved request with such a text has a way on here: withdraw the approval, open the request again, have a new draft approved. The text a person reads (`FDR-017`, `hidden_text`) says so.
- It is no warning before an approval, because the store refuses that approval and nobody can confirm it away.

## 2026-12-27: `main` with #1018 joined in, and the founders' answers written down
Tool and model: claude-code / claude-opus-5-6.
- **Answers:** Q-1003 (a), (b) and (c) and Q-1008 are answered by both founders, each with the words and the link in `docs/open-questions.md`; ADR-0065 items 3 and 5 say the same and stay Proposed. Q-1003 (c), taking back one yes, is not built. Rejecting and opening again without a time limit was not in the words shown to either founder, so that part of Q-1008 stays open.
- **Joined by hand, documents:** ADR-0065 item 7, Q-1003, Q-1008, `component_request/README.md`.
- **Joined by hand, web:** `ReviewActions.tsx`, `FactoryScreen.tsx`, `port.ts` and both message files. The warnings, `seen`, withdraw and open again stay as they were here; the words of the online demo and the names of the requests come from `main`. The words "tenants" became "customers" as on `main`; the quotes around `<U+XXXX>` stay. The two sample requests that this PR adds got names in both languages (`room_booking`, `tool_loans`), which a test from `main` asks for.
