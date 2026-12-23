# Session log: cmp-046-invoice-facts

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder, sub-agent of the coordinator); advisor consulted
Plan IDs: CMP-046

## Summary
CMP-046 slice 2: [ADR-0142](../decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) (Proposed) settles the nine open points of the UAE tax invoice. The six facts of the invoice are installed as Sales Invoice fields with default answers that the user may change until posting. The router reads them under their new `custom_uae_` names. Where the standard VAT rate lives is left as a founder question: Eldon's answer to Q-657 says packs carry no dated values. The release switch stays `pending`.

## Files touched
- Part A (documents):
  - `docs/decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md` and its row in `docs/decisions/INDEX.md`.
  - `docs/compliance/uae-tax-invoice.md`:
    - the fields and defaults;
    - the Decree-Law source (Art. 3 and Art. 25, accessed 2026-12-24, SHA-256 recorded);
    - the owed Low of #886: the pack read also skips open go-live blockers, pending references and locked-fact evidence;
    - the standard rate stays open.
- Part B (code):
  - `print_formats/uae_invoice_facts.py` (new): the fields, the install, the defaults on save, the checks at posting.
  - `patches/cmp_046_uae_invoice_facts.py` (new).
  - `hooks.py`: an `after_install` entry, and `validate` and `before_submit` added to the existing Sales Invoice record-event hooks.
  - `patches.txt`.
  - `print_formats/uae_invoice_routing.py`: the field names now come from the new module.
  - `i18n/document_labels.json`: 8 labels, Arabic unreviewed.
  - `tests/test_cmp_046_invoice_facts.py` (new), and the field names in `tests/test_cmp_046_uae_tax_invoice.py`.
- This log.

## Decisions
- Point 1 uses the partner's own answer (2026-12-20): "8. A with default answers written and optionally change it by user".
- The defaults, field names, install scope and points 2 and 4 to 9 are the coordinator's choices under the partner's overnight delegation (2026-12-24), to confirm.
- Point 3 (the rate) is an open founder question. A rate in the pack was built first, then reverted: it conflicts with the Q-657 answer (ADR-0071 3.4) and with the CMP-029 pack checks, which refused it in testing.

## Tests
- Applied by the coordinator (Claude Opus 5.6) after the build: the three label hashes in `test_erp_030_label_catalogue.py`, the three UAE facts on the invoices of `erp_014_bench_probe.py`, and the new test file's step in `tests.yml`. The three suites pass: 136 tests.
- Offline, with the pydantic 2 venv: test_cmp_046_invoice_facts, test_cmp_046_uae_tax_invoice, test_erp_030_label_catalogue, test_erp_030_net_total_discount, test_erp_009_record_events, test_ce_sec_003_security, test_cmp_005_hijri_dates and test_erp_016_branded_templates.
  - Result: 418 run, 2 fail. Both are the ERP-030 label catalogue hashes, which move with the 8 new labels. That test is not in this lane's brief: the coordinator applies the three new hashes.
  - In a scratch copy with the new hashes, the label catalogue suite passes.
- Seven deliberate breaks in a scratch copy, each caught by test_cmp_046_invoice_facts: a second Sales Invoice hook key; edits allowed after posting; "Yes" with no TRN; a supply date after the invoice date accepted; the install entry dropped; the address rule ignored; credit notes not skipped.
- Country pack tests: run with the rate in the pack, which failed the declarative-only checks, then reverted. They were not run again after the revert, because `components/` is unchanged from main. The ed25519 and signer tests need `cryptography`, which is not in the venv.
- check_docs, scan_secrets, check_repo_hygiene and check_plan_independence were run in the worktree: all OK.
- Not run: bench tests (the patch against a real engine), and CI. The ERP-014 bench probe submits UAE invoices without the facts and will be refused until it sets them (fix in the coordinator's result).

## Tokens or cost
Unknown.

## Next step
- CMP-046:
  - the founders accept ADR-0142 and answer point 3;
  - part B merges after that;
  - then slice 3 (simplified tax invoice).
- Waiting on others:
  - the lawyer check (RULES 33);
  - the accountant (ADR-0031 condition 3);
  - the native Arabic reader (ADR-0033).
