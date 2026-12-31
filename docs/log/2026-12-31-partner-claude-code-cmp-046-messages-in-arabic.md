# Session log: cmp-046-messages-in-arabic

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CMP-046

## Summary
The UAE invoice facts now speak the person's language, and an address record's edit is noticed for every saving
user (ADR-0142 addendum 3, Proposed).
- Every message of the UAE invoice facts (the warnings on the draft, the answers asked again, and the refusals at
  posting with the names they add) comes from the label catalogue in the person's language: Arabic when the engine's
  language for the request starts with "ar", English otherwise. That is the way the app's other messages already
  choose (the Hijri date message, the policy store message). The engine's own translation layer is not asked; it
  leaves an Arabic text as it is. In Arabic a name or number inside the words (an account number, a row as typed, an
  account, a line number) is isolated so it keeps its own direction, and a list takes the Arabic comma. The English
  words are unchanged, except the message below.
- The message `uae_answers_asked_again` now names the way out: answer again, save the draft, then post; if the form
  still shows an old answer, clear it and save the draft first (review 6577509369 on #1238, Low).
- An address record's time is read on the server for every saving user, only to be compared with the invoice's last
  save. Nothing of the record is shown, and the message is the one any change of a fact gives. The country is still
  read with the saving user's own rights. After one round (asked again, answered, saved, posted) the invoice posts,
  also for a user who may not read that address.
- A read of an address's time that fails on a save of a note or of another company's draft counts as an edit there, so
  the answer is asked again; it never stops that save, and a draft that was never a UAE company's is not changed.
- ADR-0142 addendum 3 records these, corrects addendum 2's bullet on Q-1045 (the entry comes with #1243, still open),
  and records Eldon's own button answer to merging #1238 (comment 8263182342), only as far as it goes.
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

Checks: the new tests were written with the change; each new guard was switched off once in a scratch copy and every
one (24) turned a test red. `test_cmp_046_invoice_facts` (98 tests), the label catalogue tests and every other test
file that imports the module or its neighbours or reads the catalogue (28 files): 1174 passed, 21 skipped (the
real-engine classes, offline). A random run, the code before against this change: 6,000 sequences for companies in
Saudi Arabia, Egypt and Qatar give the same result in every step, with no read of an address's time; 6,000 UAE
sequences: every invoice posts after at most two rounds of asking again; Arabic and English runs give the same
answers and refusals step by step, with no English sentence in an Arabic message. The real-engine `test_06` has two
new cases (an Arabic user; a user who may not read the delivery address); not run here (a local run stopped at the
time limit of an earlier bench class), CI `real-bench-tests` runs it.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: messages in the person's language;
  the address time read for every saving user; a failed read on a note's or another company's draft
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: the wording of `uae_answers_asked_again`
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_invoice_facts.py`: class
  `TestMessagesInThePersonsLanguage`, new and changed tests in `TestAddressRecordEdited`
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_company_trn_real_bench.py`: two new cases in `test_06`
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
