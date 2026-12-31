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
- Low 1: Q-1045 in `docs/open-questions.md`, recorded as decided. Low 2: the CMP-046 row says the exact totals are
  merged (#1199, 11bdc03a6; the answers with #1219). Low 3: the addendum corrects the first addendum's "Silent" bullet.

Market tag change: CMP-046 (ADR-0165)

Checks: the new tests were written first and failed before the rule was built; each new guard was turned off once and
turned a test red. `test_cmp_046_invoice_facts`, every other test file that imports the module, and the label
catalogue tests are green. An offline run of random multi-save sequences found no posted answer to these three
questions that a person last gave under other facts, other than a value equal to code's own suggestion for the facts
at posting. The real-engine case `test_06` was not run here; CI runs it.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: the rule and the message
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: the message's label
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_invoice_facts.py`: tests (class `TestAskedAgain`)
- `apps/engine/change_engine/change_engine/tests/test_cmp_046_company_trn_real_bench.py`: `test_06` on a real bench
- `apps/engine/change_engine/change_engine/tests/test_erp_030_label_catalogue.py`: the catalogue's fingerprints for
  the one new label
- `docs/decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md`: addendum 2 (the accepted text and the first
  addendum are not edited)
- `docs/open-questions.md`: Q-1045
- `docs/PLAN.md`: row CMP-046, the exact totals are merged

## Decisions
- ADR-0142 point 1: a person's answer is cleared and asked again when its facts change (partner A, 8258661285;
  Eldon's side's condition, 8254611395). Proposed as addendum 2 until both founders accept it.

## Tokens or cost
Unknown.

## Next step
CMP-046: Eldon's side's Tier 3 review of this pull request (ADR-0031 line by line, RULES 42), and Eldon's own word on
ADR-0142 addendum 2. The row stays `doing`.
