# Session log: cmp-046-party-facts

Date: 2026-12-28
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder, sub-agent of the coordinator); advisor consulted
Plan IDs: CMP-046

## Summary
CMP-046: [ADR-0142](../decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) point 8 (Accepted) is built, on top of point 7. When a UAE invoice is posted, the parties the UAE page prints are copied into a hidden field of the invoice, and the page prints them from that copy. The records are still read with the reader's own rights, and the page refuses when one may not be read. The release switch stays `pending`.

## Files touched
- `print_formats/uae_party_facts.py` (new): makes, clears, reads and checks the copy.
  - Copied: the supplier's name, Arabic name, TRN, country and address; the customer's name, Arabic name and address; and whether tax is rounded per row (read with the system's rights; unreadable counts as on). It holds JSON with a version.
  - Read at posting with the posting user's own rights. A record that user may not read refuses posting (`uae_party_facts_not_readable`). A lost database is raised again, not taken as a refusal.
  - A missing, malformed or unknown copy is refused at print (`uae_party_facts_missing`), never filled from the records.
- `print_formats/bilingual_tax_invoice.py`:
  - the seller and buyer block of `sales_invoice_to_zatca_dict` moves unchanged into `invoice_parties`, which the posting check calls too;
  - `render_frappe_sales_invoice_html` takes the parties from the copy before it chooses the layout.
  - The Saudi and neutral prints are unchanged: their suites pass, including the byte pins.
- `print_formats/uae_invoice_facts.py`:
  - the hidden `custom_uae_party_facts` field (Long Text, read only, `no_copy`, locked after posting);
  - every draft save, and the save that posts, blanks it for any company;
  - the posting check writes it last, once nothing else refuses.
- `print_formats/uae_invoice_routing.py`: takes the parties and the rounding setting from the copy, and refuses an invoice without one (after the release check).
- `patches/cmp_046_uae_party_facts.py` (new), `patches.txt`, `hooks.py` (`never_skip_patches`).
- `i18n/document_labels.json`: three labels, Arabic unreviewed (ADR-0033).
- Tests:
  - `test_cmp_046_party_facts.py` (new), with its step in `.github/workflows/tests.yml`.
  - Posting fakes that can load records: `test_cmp_046_invoice_facts.py` and `test_cmp_046_vat_rate_print.py`.
  - A print helper that copies the parties as posting does: `test_cmp_046_uae_tax_invoice.py`, used by `test_cmp_046_vat_rate_print.py` and `test_cmp_046_draft_warning.py`.
  - The UAE byte pin in `test_erp_007_bilingual_tax_invoice.py` now prints a posted copy. The pin is unchanged.
  - Label hashes (157 labels) and the `never_skip_patches` list.
- `docs/compliance/uae-tax-invoice.md`: "Facts fixed at posting, and read at print time"; point 8.

## Decisions
- None new. Choices where ADR-0142 point 8 leaves room, each the refusing side, for the coordinator to confirm:
  - At posting the records are read with the posting user's own rights, and a refusal refuses posting. So a link to a deleted or unreadable billing address now refuses posting even with no TRN, where before it posted. A blank address still posts.
  - At print the records are still read with the reader's rights. Only the values come from the copy.
  - The copy's country chooses the UAE page. A company whose country changed after posting still prints its UAE invoices.
  - Invoices posted before the patch have no copy and are refused at print. Nothing is copied for them later.
  - The per-row tax rounding setting is fixed at posting too (ADR-0142 point 8 lists it among what was read at print), read with the system's rights: ordinary users cannot read it.
  - The field is on permission level 0: anyone who can read the invoice can read the copy's text. It adds two things to what the invoice already shows: the customer's Arabic name and, when the invoice has no customer address, the customer's primary address.
  - A missing supplier address or a wrong supplier TRN can no longer be corrected after posting: the copy keeps them, and the print refuses them. No posting refusal was added for them; the ADR keeps those refusals at print.

## Existing sites
- **After the patch runs:** a blank column is added to every Sales Invoice; posted invoices are not changed. Every UAE invoice posted before it is refused at print (`uae_party_facts_missing`). Outside dev and test nothing prints anyway.
- **Run twice:** nothing changes the second time.
- **Between the code deploy and the migration:** a UAE company's invoice cannot be posted (`uae_invoice_facts_not_installed`).
- **Way back:** revert the code. The column stays and nothing reads it, and prints read the live records again. Removing the field needs its own patch.

## Tests
- Written first: the new test file failed on import without the change.
- After the change, with `/tmp/c304-venv/bin/python -m pytest`, the UAE, Saudi, neutral and branded print suites and the label catalogue all pass. Counts are in the coordinator's result file.
- Ten deliberate breaks in a scratch copy of the final tree, each caught:
  - the clear on save removed;
  - each of the two overlays removed;
  - the missing-copy refusal removed;
  - the read refusal swallowed;
  - the version not checked;
  - the copy written before the checks;
  - the reader's rights ignored;
  - the live rounding setting read instead of the copy's.
- `services/studio/tests/test_product_samples.py` (Eldon's lane) passes unchanged.
- Not run: a real bench (the patch and the hooks on an engine, a real user's rights), CI.

## Tokens or cost
Unknown.

## Next step
- CMP-046: ADR-0142 points 5 (loader checks) and 6 (line treatment, after the accountant); the release conditions of point 2.
