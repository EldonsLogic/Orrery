# ADR-0186: A rollback that would leave part of the change may not answer "applied"

Status: Proposed
Owner: eldon
Approved by: pending. The rule comes from both founders' answers to one question; neither has read this text. Eldon
2026-12-30 ([comment 8202827930](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202827930)): "No" to
"may a rollback answer `applied` while something the change added, such as an admin role, stays", approved on
recommendation, on Eldon's general word of 2026-12-30. The partner 2026-12-29
([comment 8202925967](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202925967), cards 38 and 45): "It may
not answer "done": it says what is left and that a person is needed. A small change inside `BPL-033` with one sentence in
the contract." Tier 3 (`/contracts`): Eldon's line-by-line read and a security review by a different model (RULES 42)
are pending.

## Context
A rollback runs the inverse stored in the forward artifact. The inverse may be made or changed by hand (the artifact id
proves it is whole, not who made it). Review 6553914842 on #1171 found, as a High: a change adds a location and a
company-wide role that reads, creates, updates and deletes customers; its stored undo only switches the location off, or
has no steps. The rollback answered `applied`, with no error, the revision went back, and the role stayed. The plan
check of held point 2 (`_ends_wider`) lets what the forward only added stay, so nothing stopped it. Contract 5.7 had no
sentence for it.

## Decision
1. Engine adapter contract 0.4.3, section 5.7: a rollback never answers `applied` while something the rolled-back change
   added is still active, or a part it changed is not back to what the site held before that change. Before any write
   the adapter runs the inverse on a copy of its own record and compares the end with its record from before the apply.
   Elements the undo puts in `retained` (quarantined or switched off) are not left behind.
2. When something would be left, the rollback is refused: outcome `rejected`, nothing changed, the site stays on the
   change and is not blocked. The error is `rollback_not_possible` with `reasonCode` `undo_incomplete`, the pointers in
   `details.fields` (at most 32) and their number in `details.actual`. A person then makes a new change that takes the
   rest away. The refusal carries the reason code and the list. The words for it in the Studio screen (English and
   Arabic) are ready as a patch and wait for Eldon's yes, because that folder is his lane; until then Studio shows its
   existing refusal ("The rollback was refused. Nothing was changed.").
3. The engine adapter keeps its record from before each apply that has an inverse, with the apply's prepare intent. An
   apply from before this rule kept none (no row of that apply carries one); for it a forward step counts as left when
   no inverse step names its pointer. A row of the apply that does not read as written, a kept record of another shape,
   two kept records that differ, or a record kept only by an apply that did not finish, refuses the rollback the same
   way, with the pointers the change touched (fix round 1 of #1188, Medium 1). The record of an apply already marked
   undone still decides when no other is left: the mark is written just before the rollback's last write of the site.

## Alternatives rejected
- Run the rollback, then end `recovery_required` when something is left: the role would stay live and the site would be
  blocked for every apply and rollback until a person clears it. The refusal changes nothing and blocks nothing.
- Answer `applied` with a new field that lists what is left: the founders said it may not answer "done", and every
  caller reading `applied` would take the site for rolled back.
- Refuse such a forward already at plan: it catches only changes planned after this rule, not one already applied, and
  the rollback is where the person asks for the undo. The rollback check is needed either way.
- Compare export hashes only: a hash cannot say what is left, and a key no step carries (`provenance`) would refuse an
  honest rollback.

## Consequences
- The reviewer's case, both forms, is refused before any write, naming the role (and the location when the undo has
  no steps). An honest compiled rollback, a field restored at its former index, and what an undo puts aside still roll
  back (`test_bpl_033_undo_says_so.py`, the BPL-033 test files and the conformance suite on all three harnesses).
- The comparison is with the adapter's record, not a read of the engine. Order counts only for a field or option list
  the change moved with its own reorder (not a derived one) and the undo left as the change left it; an undo that puts
  such a list in a third order (neither as before nor as the change left it) is not reported (contract 0.4.3 note). Lists whose order gives no step (role permissions, relations,
  transitions and guards, conditions, filters, components) are compared sorted by key.
- Not held yet: the fake adapter in `services/blueprint` still answers `applied` here (read in its code), and no
  conformance item covers the rule. Until one is added, only the engine adapter's own tests hold it.
- An apply from before this rule: a wrong undo step at the right pointer passes (no record to compare with). A row
  that is gone, or that has lost its record, cannot be told from such an apply and gets the same weaker check.
- The record is a full copy of the settings and elements per apply with an inverse, kept after the apply is undone;
  it is read only by the adapter and never returned. Its size grows with the site and the number of such applies
  (not measured; Low 5 of review 6562231633).

## Open for a founder
1. A field that the undo brings back at another position than it had (the change did not move it; the compiler gave no
   reorder) is not reported. Recommended: keep it so, since a position gives no access, and ask the compiler side for the
   derived reorder in that case.
2. The two founders' words of comments 8202827930 and 8202925967 cover the rule, not this sentence: both are asked to
   read it.
3. The words for this refusal in the Studio screen (English and Arabic) and the words that say to replace a
   workflow in two plans are ready as a patch and wait for Eldon's yes, because that folder is his lane.

## Supersedes
none
