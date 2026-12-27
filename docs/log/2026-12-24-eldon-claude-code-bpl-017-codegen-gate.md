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

## 2026-12-26: the partner's review of d8845fd0 closed
Tool and model: claude-code / claude-opus-5-6. Review: RULES 42 PASS, one Medium and three Low, by Claude Sonnet 5.5 for the partner.
- **M1, one text check for both parts.** Seen first in a failing test: an instruction, an e-mail address, a phone number, a web address, a hidden character or a control character in the manifest of a component draft, or written as an escape in one of its JSON files, was not refused for that. The check of the tests part is now `vet._no_hostile`, and `check_draft` uses it for the manifest, file names, files and decoded JSON texts (`FDR-006`, `hostile_text`, with a text in both languages). It replaces the check of Python files for invisible characters. Version numbers in `engineCompatibility` are left out before the check, because the version set in our own manifests reads like a phone number. ADR-0065 item 3, `prompts.py` and the README say what code recognises and what it does not: the name of a person or a company, and code that reaches the same end another way.
- **L1, a removal that fails.** The refused record names the folder that stayed (`leftover`), for a temp folder too. The Drafter, the Promoter and the README say that the latest record with the same `call_id` counts, and that a folder left in place blocks later calls until a person deletes it.
- **L2, the approvers are compared again.** `approved_record` refuses an approver who asked, drafted, submitted or attested, by the record or its history (`FDR-017`, `approver_took_part`), with the store's own rule.
- **L3.** `component_request/README.md` says that an ask after the second approval is not recorded.
- **Corrected record.** The line under Decisions above and ADR-0065 item 3 said that Eldon's side had taken the answer on needs that a person only attested as plain. It has not: the question is open for both founders and is now Q-1003 (a). The code stays on the recommended option, a refusal (`FDR-004`). Whether the person who asked may promote stays open in Q-420 (b).
- The new Arabic texts were not read by a native speaker.

## 2026-12-26: the second read of b3318179 closed
Tool and model: claude-code / claude-opus-5-6. Read by claude-sonnet-5-6: one Medium, five Low. Each point was seen in a failing test first.
- **Medium, hidden characters.** `vet.hidden` goes by Unicode class instead of a list: control, format, private and unassigned characters, the property `Default_Ignorable_Code_Point` with its reserved ranges, and every space but the ordinary one. The repo had a pinned copy of that property in `contracts/tests/test_business_operations_contract.py`; `vet.py` holds the same ranges and a test compares the two. Six blank glyphs have no property and are named, as in `identity/support.py`. Arabic with vowel marks, Persian letters and ordinary emoji pass; what does not is in `factory/README.md`.
- **Low (a) and (b), decided with samples** in `tests/factory/test_drafting.py`. More web addresses are refused (any scheme, `//host.end`, hosts with a common ending). Dates, `.execute(` and digits over several lines of code are accepted now. Eight digits in a row stay refused: nine digits are a Saudi mobile number without its zero. `token = name.split()` stays refused: the word list for access refused it before the text check too.
- **Low (c), time.** Three patterns took time squared on a long string (`_EMAIL` and `_URL_CRED` in `exceptions/sanitize.py`, `_CAMEL2` in `component_request/text.py`). They find the same texts now in step with the length: 400,000 random strings gave the same result for the first and the third, and nothing less for the second. A file of 180,000 characters in one line takes about 2 seconds at most.
- **Low (d), who took part.** Who drafted or submitted a draft before a reopen may not approve the later one: in the store (`pipeline.py`, `_involved`) and so in the drafter's gate. It makes the case of Q-420 (c), nobody left to approve, a little wider; the question says so.
- **Low (e).** The README says that a path held in a variable passes the static analysis.
- Seen, not changed: a hidden character of the Medium can still be in the title or description of a request (`component_request/draft.py`, `drafting.check_request`), so the model would read something the approvers did not see.

## 2026-12-27: characters nobody sees, in the request as well
Tool and model: claude-code / claude-opus-5-6. The point left open on 2026-12-26 is closed. Each hole was seen in a failing test first.
- **One function, `hidden`, now in `component_request/text.py`.** The store and the factory both use it. It reads a text, or every text and key of a record.
- **Ways in that were open:** the model's draft for a request (variation selectors, U+034F and U+2800 passed), a draft or a need that is stored already, an approved record at the drafter and at promotion, and the licence and engine range that the host sets. **Closed already, now with a test:** `intake` (the only entrance for the gap analysis and the studio), the ids of people and the reasons. There is no way to edit or import a request.
- **A stored request with such a text** is refused with a clear reason and never changed: `CRQ-018` for a need, `CRQ-005` for a draft at submission or approval, `FDR-017` `hidden_text` for an approved record, before the model is asked.
- **A defect in the rule of 2026-12-26, found by the new tests:** the emoji style mark also passed after `=`, `+` or `°`, where nobody sees it. It passes now only after a symbol from U+2100 on and seven named signs.
- Open: a stored draft that waits to be submitted and no longer validates has no way on (true before this change too). The review screen (`web/app/src/factory/text.ts`) and the note of the review queue (`reviewqueue/canon.py`, `note_text`) go by older, shorter lists.
