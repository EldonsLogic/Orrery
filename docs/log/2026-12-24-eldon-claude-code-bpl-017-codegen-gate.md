# Session log: bpl-017-codegen-gate

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-017

## Summary
AI drafts the tests and translations of a component through the same gate as a component: one path with two approvers, one model call and a third person who promotes. Before this, `factory/codegen` had a weaker gate of its own and nothing was allowed to call it. The two platform prompts, the texts of every code in English and Arabic and 36 evaluation cases are in the repo now. Tier 3: needs a review by a different model and the line-by-line human review. Stacked on the branch `bpl-016-two-approvers`.

## Files touched
- `services/blueprint/factory/approval.py`, `vet.py`: new files, moved out of `drafting.py` without a change (its own commit).
- `services/blueprint/factory/drafting.py`: `draft` and `draft_tests` are one method `_run` with another `Part`; the audit record names the part; a reply to another call or with tool calls is refused; `Outcome.requires_human_review` and `Outcome.labels`.
- `services/blueprint/factory/codegen/`: two pure functions, `block` and `vet`. `generate.py` and `brief.py` are gone. Codes FGN-004, 005, 010, 012 and 013 are retired.
- `services/blueprint/factory/prompts.py`: the two prompts, one text per version, sent by id and hash.
- `services/blueprint/factory/labels.json`, `labels.py`: FDR, FGN and PRM texts.
- `services/blueprint/factory/promotion.py`: only a draft of a known part is promoted; the part is in its audit record.
- `evals/harness/factory_drafting.py`, `evals/sets/factory_drafting/`, `evals/tests/test_factory_drafting.py`.
- `.github/workflows/tests.yml`: the guard step runs `test_codegen_wired_behind_gate.py` (was `test_codegen_not_wired.py`).
- READMEs of `factory`, `factory/codegen`, `services/blueprint` and `evals`; ADR-0065 (Proposed).

## What `codegen` refused before and refuses now
- New: anyone but platform staff as themselves, one approval, no founder, a need the library covers, a record that changed during the call, a subclass of the store, a draft that a person only attested as plain, money and access words, the name of the engine, a key written twice, and hidden or forbidden text written as an escape in the translations.
- The model no longer sees roles and actions.
- After the review: the manifest that comes with drafted tests no longer keeps `rtlVerified`, `storesPersonalData`, `promotableToLibrary` and `blocking` as the approved draft had them. One function (`vet.unverified`) sets them for both parts.
- After the re-check: `storesPersonalData` is true on every AI draft, also when the approved draft says false. It was forced to false, so a visitor's name or a birth date passed as plain. Only the named reviewer sets it to false, in the pull request that moves the component to `reviewed` (ADR-0065 item 5, Proposed; no code enforces it yet). The test command in that README stopped at collection; it is two commands now, and both were run as written.

## Security self-review
- **Ways around the gate.** `test_codegen_gate.py` runs every approval test of `draft` again on `draft_tests`; two tests about what a component holds are left out by name. The guard test reads the source: one loader, one user, one place that asks a model.
- **`pd_none`** on the facts block is a claim to the gateway. It holds only as long as `check_identifiers` runs first; removing that check fails tests.
- **Prompt.** A weak control. The evaluation shows that a reply that ignores it is refused, not how often a real model writes one.

## Decisions
- A need that a person only attested as plain stays refused, and the person who asked for a component may promote its draft. Both are recorded in ADR-0065 with the wording of Eldon's side.
- Eldon's answers on PR #921 (item 55) and on PR #480 (`requires_human_review` is always true) are applied.

## Open
- The live run through the gateway: the partner's live transport, a key, and the prompts loaded into the release of the `factory` service.
- Running drafted tests (INF-014). The host that wires the drafter; real staff sign-ins carry no tenant.
- PR #921 items 56 and 60. They are in the BPL-017 row with the rest of what is left.
- The evaluation set in the release gate: the baseline names the other founder as reviewer.
- The Arabic texts were not read by a native speaker.

## Tokens or cost
Unknown.

## Next step
BPL-017: review, line-by-line read, then the live run when the gateway transport exists.

## 2026-12-26: #1000 taken in after its review (281441a99)
Tool and model: claude-code / claude-opus-5-6.
- The merge of `bpl-016-two-approvers` clashed in five files. `factory/codegen/gate.py`, its README and `factory/README.md` stay as they are here: the shared gate (`approval.approved_record`) checks two people, the history and today's founder list, so the small check that #1000 added to the old codegen gate is not needed. `test_codegen_generate.py` stays deleted; its case of an approver that is not text is now a case of the shared gate, for both parts.
- ADR-0065 items 1 and 7 have the sources of #1000. Item 3 names the log behind the answer on attested needs and says that no answer of Eldon to it is recorded.
- Three notes of the second read of #1000 are closed: the approver that is not text (`test_drafting_approved_record.py`), a test that needs the store's lock around comparison and store (`test_overlapping_changes.py`), and a sentence in `component_request/README.md` on who can still reject.
- New: two overlapping approvals of one person draft nothing, for both parts.
- After the second read of this branch (claude-sonnet-5-6, 9efd24c5: pass) and the partner's side check of #1000 (three Low), closed here:
  - A record that changes between the last look and the move no longer leaves a draft or a candidate: the drafter and the promotion read it again right after the move and take the result back.
  - A history entry of another shape than the store writes is refused as a malformed record (`CRQ-019`) when it is read.
  - The README and Q-420 (c) say that nobody is left to approve when both founders asked for or attested one need, and that a way out is an open founder decision. The text of `CRQ-012` says it too. It has no code of its own: the founder list is asked only after a barred person is refused, and a new code would also need texts in the review screens. The new Arabic text was not read by a native speaker.
  - The README says that the comparison of versions needs a store with a key. The lock has a test with two real threads, ordered with events (`test_nobody_gets_between_the_comparison_and_the_store`).
