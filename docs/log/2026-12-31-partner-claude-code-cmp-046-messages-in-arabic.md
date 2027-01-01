# Session log: cmp-046-messages-in-arabic

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CMP-046

## Summary
The UAE invoice facts now speak the person's language (ADR-0142 addendum 3, Proposed).
- Every message of the UAE invoice facts (the warnings on the draft, the answers asked again, and the refusals at
  posting with the names they add) comes from the label catalogue in the person's language: Arabic when the engine's
  language for the request starts with "ar", English otherwise. That is the way the app's other messages already
  choose (the Hijri date message, the policy store message). The engine's own translation layer is not asked; it
  leaves an Arabic text as it is. In Arabic a name or number inside the words (an account number, a row as typed, an
  account, a line number) is isolated so it keeps its own direction, and a list takes the Arabic comma. The English
  words are unchanged, except the message below.
- The message `uae_answers_asked_again` now names the way out: answer again, save the draft, then post; if the form
  still shows an old answer, clear it and save the draft first (review 6577509369 on #1238, Low).
- An address record's time is still read with the saving user's own rights, as its country is. A save or a posting
  with the own rights of a user who may not read the customer's billing or delivery address on the invoice is refused
  by the engine itself, before these checks run, and changes nothing; the next save by a user who may read it compares
  the time (a real-engine case, run in CI).
- A read of an address's time that fails on a save of a note or of another company's draft counts as an edit there, so
  the answer is asked again; it never stops that save, and a draft that was never a UAE company's is not changed.
- ADR-0142 addendum 3 records these, corrects addendum 2's bullet on Q-1045 (the entry comes with #1243, still open),
  and records Eldon's own button answer to merging #1238 (comment 8263182342, relayed by the coordinator of Eldon's
  side), only as far as it goes.
- The other Low of the same review: a test comment now says what is true after this change.

Market tag change: CMP-046 (ADR-0165)

### For the native Arabic reader (ADR-0033)
The Arabic words are drafts until the native review; nothing here was read by a native speaker. Changed sentence
(catalogue key `uae_answers_asked_again`, still `"reviewed": false`):
- مُسحت هذه الإجابات لأن أمراً تستند إليه تغيّر. أجب عنها مرة أخرى، واحفظ المسودة، ثم رحّل الفاتورة. إذا كان النموذج لا يزال يعرض إجابة قديمة، فامسحها واحفظ المسودة أولاً. الإجابات المطلوبة:

No other Arabic sentence is new or changed. What is new for the reader is that every UAE invoice message of the
catalogue (the 129 keys starting with `uae_`) can now be shown on screen to an Arabic user, joined as the code joins them:
the field names after a refusal in brackets and after the message above, separated by the Arabic comma.
Limit: the form's own field labels are installed in English, so an Arabic message names a field in Arabic that the
form shows in English.

Checks: the new tests were written with the change; each guard of this change was switched off once in a scratch
copy, and all 28 turned a test red. `test_cmp_046_invoice_facts` (97 tests) and every test file that names the module
or the label catalogue (25 files): 1502 passed, 21 skipped (the real-engine classes, offline). The real-engine
`test_06` has two new cases (an Arabic user; a user who may not read the delivery address, whose own save and posting
the engine refuses, after which a user who may read it is asked again and the invoice posts after one round); not
run here; CI `real-bench-tests` runs it.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: messages in the person's language;
  a failed read of an address's time on a note's or another company's draft
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: the wording of `uae_answers_asked_again`
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_invoice_facts.py`: class
  `TestMessagesInThePersonsLanguage`, new and changed tests in `TestAddressRecordEdited`
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_company_trn_real_bench.py`: two new cases in `test_06`
  (an Arabic user; a user who may not read the delivery address)
- `apps/engine/change_engine/change_engine/tests/test_erp_030_label_catalogue.py`: the catalogue's fingerprints
- `docs/decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md`: addendum 3 (the accepted text and addenda 1
  and 2 are not edited)

## Decisions
- ADR-0142 addendum 3 (Proposed). The unreviewed Arabic is shown on screen before the native review, as the app's
  other messages are; printed documents keep their own lock. The list for the native reader stands above.

## Tokens or cost
Unknown.

## Next step
CMP-046: the native Arabic review of the `uae_` messages (ADR-0033); Eldon's side's Tier 3 review of this change.
