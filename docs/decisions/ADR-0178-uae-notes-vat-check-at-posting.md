# ADR-0178: A UAE credit or debit note gets the invoice's VAT checks at posting, on its original invoice's date of supply

Status: Proposed
Owner: partner
Approved by: pending. Tax logic (ADR-0031): Eldon's line-by-line read, the RULES 42 security review, the accountant and the lawyer on the UNVERIFIED reading below.

Plan ID: CMP-046 (notes slice).

## Context
ADR-0148 (lines 83 and 86) and [uae-tax-invoice.md](../compliance/uae-tax-invoice.md) list an open item to settle before a signature: `check_before_posting` returned at once for any note (`_is_note`). With both tax files signed, a UAE credit note (`is_return`) or debit note (`is_debit_note`) at any VAT rate posted. The print refuses every note (`uae_tax_note_unsupported`), but a posted note is in the books and in the VAT return. The engine checks the original of a return only: party, company and posted state (`validate_return`, `erpnext/controllers/sales_and_purchase_return.py` lines 40-48 and 160-190, 15.129.2, read 2026-12-27). For a debit note, only the framework's general link check runs: it refuses a link to a cancelled document (`frappe/model/document.py` lines 1125-1138, 15.131.0), but not a link to a draft or to another customer's invoice.

A note has no date of supply of its own on our fields. The rate check and the VAT account both need one. No ADR says which date a note is judged by. ADR-0142 points 1, 3 and 8 and ADR-0125 only say that notes are refused at print and that their facts are slice 6. This record changes what ADR-0148 point 2 states (line 57, "Credit and debit notes skip the posting check") and closes its items at lines 83 and 86. It reads the originals with the system's rights, as ADR-0142 point 8 reads the company.

## Decision
1. **Unsigned: nothing changes.** While the rate pin says unsigned (today), a note posts as before and no record is read. Other countries are unchanged.
2. **Signed: the same checks as an invoice.** Once the rate pin says signed, a UAE return, a debit note, and a record that ticks both boxes get the invoice's VAT account, VAT row and rate checks (`rate_refusals`, ADR-0148), with the same codes and words.
3. **The date: the original invoice's date of supply.** It is read from the invoice in `return_against` and from the invoice of each line's `sales_invoice_item`. Without `return_against`, every line must name its original line; otherwise no original is named. Each original must exist, be posted, belong to the note's company and customer, not be a note itself, and hold a valid date of supply. All dates must be equal. The date picks both the rate and the VAT account in force. A date typed on the note itself is never read. On a debit note, the person posting still chooses which posted invoice of that customer it names. Nothing is written to the note.
4. **Refused, fail closed.** Four new codes: `uae_note_original_missing` (no original named), `uae_note_original_unusable` (missing, a draft, cancelled, another company or customer, a note, or a failed read), `uae_note_original_supply_date_missing`, and `uae_note_originals_disagree`. Arabic is drafted and waits for the native reader (ADR-0033).
5. **Not in this decision.** The facts of a note (Art. 60 contents, slice 6) are not asked at posting, and the print still refuses every note.

**UNVERIFIED reading, for the accountant and the lawyer:** that a note's VAT rate and VAT account are those in force on the original supply's date of supply. The law's articles on tax credit notes were not read for this slice, and no official source is cited here.

## Options
- **A (recommended, built): the original's date of supply, refuse when none.** Matches how a note corrects one supply, and fails closed.
- B: refuse only a note that carries VAT when it names no original. Lets a credit note with no VAT and no original post (a discount given after the sale, for example). It is softer, but a note with no original cannot be tied to a supply on our data.
- E: also follow a credit note made from a goods return (below) through its returned delivery to the original invoice. Not built: more reads and more ways to disagree; a later slice if the accountant wants these notes to post.
- C: the note's own posting date. Simpler, but a rate change between the supply and the note would make a correct note refuse and a wrong one post.
- D: leave notes unchecked until slice 6. Rejected: a note at 15 % posts once the files are signed (the open item).

## Consequences
- An original posted before our fields existed, or with its date blank, has no date of supply, and the field locks after posting. Every note against it is refused once the files are signed. The accountant says how such a correction is entered.
- An invoice posted at a wrong rate while the files were unsigned cannot be mirrored by a credit note after signing: the note is refused too. Ask the accountant how to correct it.
- **A credit note made from a goods return names no original** (`return_against` empty; `adapter/frappe_backend.py` line 743). This is a normal stock flow, and once signed it is refused (`uae_note_original_missing`) until it is created from the original invoice, or option E is built.
- **A credit note against a debit note** is refused as "itself a note": once signed, a wrong debit note cannot be credited. The accountant says how it is corrected.
- **Point-of-sale credit notes.** The merge names as `return_against` the merged Sales Invoice of the returned point-of-sale invoices, or nothing when there is none (`pos_invoice_merge_log.py` lines 199-230, 15.129.2). With none they are refused once signed. With one, the merged invoice needs its own date of supply, which the merge does not set.
- A debit note against a draft invoice, or another customer's invoice, is now refused once signed. The engine refuses only a cancelled one.
- Whether the engine limits who may tick the debit-note box was not checked (ADR-0148 line 83, still open).

## Supersedes
None. Adds to ADR-0142 point 3 and ADR-0148. Closes the two note items of ADR-0148 "Open, to settle before a signature" once accepted.
