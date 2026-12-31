# Session log: cmp-046-ask-again

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CMP-046

## Summary
A UAE invoice answer is asked again when its facts change. This closes the one Medium that Eldon's side listed in its
review of #1219 (6574299140) and the three text Lows of that review.
- An answer a person gave to buyer registration, reverse charge or Implementing State is kept only while the facts it
  rests on stand (the TRN on the invoice, the billing and the delivery address, and for reverse charge the buyer's
  answer). When one of them changes in a later save and the answer is left as it was, the answer is cleared, code does
  not suggest in its place (also where it would suggest the same value), and posting refuses it until a person
  answers again. This holds on a UAE draft save, on the save that posts, and on a draft saved as a note or for another company.
- An answer changed in the same save as its facts is a new answer and is kept on a UAE draft.
- Code's own suggestions are renewed from the new facts as before, so a value that is still right is not asked again.
- On a UAE draft save and on the save that posts, one message names the answers cleared (new label, English and
  Arabic, the Arabic waiting for the native review).
- The other three answers rest on no fact of the invoice; only a new customer or an amendment asks them again.
- Written as ADR-0142 addendum 2 (Proposed): the partner's answer A of 2026-12-31 15:43Z (8258661285); Eldon's side's
  condition of its merge yes on #1219 (8254611395), on Eldon's general word; Eldon's own word still owed.
- Low 1: Q-1045 in `docs/open-questions.md`, recorded as decided (the entry comes with #1243). Low 2: the CMP-046 row says the exact totals are
  merged (#1199, 11bdc03a6; the answers with #1219). Low 3: the addendum corrects the first addendum's "Silent" bullet.

Market tag change: CMP-046 (ADR-0165)

Checks: the new tests were written first and failed before the rule was built; each new guard was turned off once and
turned a test red. `test_cmp_046_invoice_facts`, every other test file that imports the module, and the label
catalogue tests are green. An offline run of random multi-save sequences found no posted answer to these three
questions that a person last gave under other facts, other than a value equal to code's own suggestion for the facts
at posting. The real-engine case `test_06` was not run here; CI runs it.

## Step 2: an address record edited after the last save
- What: an address now counts as changed also when its record was edited after the invoice was last saved, so a
  person's answer to registration, reverse charge or Implementing State that rests on it is asked again once after any
  edit of it (ADR-0142 addendum 2, bullets "Which facts" and "An address record edited"; the partner's side added it to
  the same rule). It holds on a UAE draft save, on the save that posts and on a draft saved as a note or for another
  company. The record's time is read with the saving user's own rights, at most once per address and save, and only
  when such an answer is left as stored. Nothing stored changes its format; no other document is written; a draft that
  was never a UAE company's is not changed.
- Tests: written first and red before the build. New class `TestAddressRecordEdited` (eight tests: each answer and
  each path, the way out after a refused posting, times that cannot be compared, one read per address, a read that
  fails: it stops a UAE draft save and the save that posts, never a save that skips the defaults), and a new case in
  the real-engine `test_06` (an address record edited, posted straight away, a save of the
  customer, one draft save, answered again, posted). Twenty-one guards each switched off once: every one turned a
  test red. `test_cmp_046_invoice_facts`, the label catalogue and every other test file that imports the module or its
  neighbours are green. A random run of 30,000 save sequences with in-place edits of addresses: answers are asked
  again only after an edit of an address they rest on, and without such an edit the results are unchanged; 30,000
  sequences for companies in Saudi Arabia, Egypt and Qatar give unchanged results. The real-engine case runs in CI.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: the rule and the message
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: the message's label
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_invoice_facts.py`: tests (class `TestAskedAgain`)
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_company_trn_real_bench.py`: `test_06` on a real bench
- `apps/engine/change_engine/change_engine/tests/test_erp_030_label_catalogue.py`: the catalogue's fingerprints for
  the one new label
- `docs/decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md`: addendum 2 (the accepted text and the first
  addendum are not edited)
- `docs/compliance/uae-tax-invoice.md`: the facts table's note names addendum 2
- `docs/open-questions.md`: Q-1045 (the entry itself is in our pull request #1243, so that this one does not change that file)
- `docs/PLAN.md`: row CMP-046, the exact totals are merged

## Decisions
- ADR-0142 point 1: a person's answer is cleared and asked again when its facts change (partner A, 8258661285;
  Eldon's side's condition, 8254611395). Proposed as addendum 2 until both founders accept it.

## Tokens or cost
Unknown.

## Next step
CMP-046: Eldon's side's Tier 3 review of this pull request (ADR-0031 line by line, RULES 42), and Eldon's own word on
ADR-0142 addendum 2. The row stays `doing`.
