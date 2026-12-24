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

## Fix round 1 (same day, Claude Opus 5.5 fixer, advisor consulted twice)
Findings: our round-1 reviews of #914 (A-*) and #916 (B-*), Eldon's line-by-line reviews of #914 (7 changes, items 8 and 16) and of #916 (9 changes). Decisions written as the coordinator's choices under the partner's overnight delegation (2026-12-24), for the partner to confirm: nothing filled at posting (a blank is refused); every default in doubt stays blank; the adapter refuses `custom_uae_` field ids; the standard rate stays open (Eldon's option C added to the ADR).
- Code: no field default (`"default": None`); the patch syncs the table every run, refuses a missing Sales Invoice table and a field without a column; a hidden seventh field records which answers code suggested; only those are renewed, an answer a person gave (any spelling) or cleared is kept, all five are asked again for a new customer or an amendment; suggestions on a draft save only; the save that posts fills nothing; registered `Yes` only with a TRN and a UAE billing address; reverse charge and Implementing State read the delivery address; `No` with a number refused only for a customer in the UAE; a blank special case is named; dates read with `canonical_date`; supply-date and registration help texts; 14-day warning; router: only the invoice's TRN, no foreign number printed as a TRN, allocated advance and several delivery notes refused; adapter: `names_reserved_field` at plan and execute; ERP-014 probe sets all six facts; 14 new labels in all, Arabic unreviewed; catalogue hashes follow.
- Not done here (paths outside this lane's brief, exact texts given to the coordinator): `never_skip_patches` (needs a line in the ERP-030 test), the note in `document_label_catalogue.py`, the line in `contracts/engine-rigid-fields.json`, the open-questions row and the ADR index line.
- Tests: offline 734 passed and 68 passed (the four suites the reviews name, the adapter suites, ERP-027 drift); 28 deliberate breaks in a scratch copy, all caught. Real bench: run 1 (`cmp046f1-bench`, code of the first half of the round) passed every layer, including `test_erp_030_net_total_discount` and the BPL-027 class that failed in round 1; run 2 (`cmp046f2-bench`) on the final code passed every layer too (exit 0: 87 tests OK with 10 skipped, then 6, 7, 10 and 10 OK; the ERP-030 real-bench class 11 OK, BPL-027 10 OK). Both stacks and images were removed.

## Fix round 2 (PR #914, documents; Claude Opus 5.5 fixer, advisor 2 calls)
- Eldon's delta review of 2026-12-24 (01:20Z, head c5be5871), 14 rows: all made in `ADR-0142`, `docs/compliance/uae-tax-invoice.md` and the ADR-0142 line of `docs/decisions/INDEX.md`. ADR-0142 stays Proposed; no default, founder answer or law changed.
- D12: Decree-Law Art. 1 and Executive Regulation Art. 70(15) re-read in the hashed English files (same SHA-256, accessed 2026-12-24); which GCC states count as Implementing States today is UNVERIFIED and a lawyer item.
- Where Eldon's sentence describes code PR #916 does not yet have at 06f83260 (D9 server-side answer source, D13 missing billing address, D16 `never_skip_patches`, D20 the saving user's own rights), the ADR says so; these are items for the #916 round, with Eldon's wish (a warning on the draft for advances and several deliveries).
- Fix-check of round 2 (Sonnet 5.5, PASS): its two text notes applied (adapter refusal scoped to entity, field, relation and option steps, `role.upsert` not covered; skipped-patch effect UNVERIFIED).
- Checks: check_docs 0 errors (1 old warning), scan_secrets 0, hygiene OK, plan independence OK.

## Fix round 2 (PR #916, code; Claude Opus 5.5 fixer, advisor 2 calls)
Findings: the open items of our round-2 check of #916 (Sonnet 5.5) and the #916 items of Eldon's delta review of #914 (D9, D13, D16, D20, his wish). Nothing is filled at posting, no amount or rate is computed, a standard-rated line is still refused.
- D9: the pinned engine (15.131.0, local image, version matches `engine-pins.json`, tree not compared) keeps a value a client sends for a read-only field; only fields on a permission level the user lacks are reset (`Document.validate_higher_perm_levels`). So the hook reads the record of who answered only from the stored invoice, overwrites the sent value on every save (also on saves that skip the defaults), and on a new invoice counts an answer as code's only when it equals code's own suggestion.
- D13: a missing billing address, one without a country, or one the user may not read is not abroad: `No` with a number on file is refused at posting with a new message that asks for the address (`uae_buyer_country_needed`); the print keeps the number of a buyer without a country, so the page refuses it too.
- D20: the billing and delivery Address are read only when the saving user may read them (existence checked first, so a missing one is blank, not an error); this code reads no Customer record (the TRN is the invoice's `tax_id`, the engine's own fetch from the customer); the Company's country stays read with the system's rights, since an unreadable company would skip the checks.
- D16: the patch is in `never_skip_patches` (the ERP-030 exact-list test follows); the patch docstring and the catalogue note now say what a failure and a bad label file do (checked: a broken file stops importing the patch and the facts module; `change_engine` and `hooks` still load).
- Adapter: a `role.upsert` whose `hiddenFields` or `readOnlyFields` name an id that becomes `custom_uae_*` is refused before any write (the backend's plan check refuses it too, but the engine adapter calls that check for `field.add` only). Workflow, report, settings and location steps write no field property.
- Eldon's wish: a warning on the draft, never a refusal, for an allocated advance or several delivery notes, by the same test the print uses (`print_blockers`). Two new labels in all, Arabic unreviewed; the catalogue hashes follow for that reason only.
- ADR-0142 and the compliance page: the sentences that said PR #916 "will" now say what it does; ADR:35 says a code copy's answers are judged as on a new invoice. Status stays Proposed.
- Tests: the CMP-046 files, the label catalogue and the ERP-030 discount test, 173 run, all pass (1 skipped). 12 deliberate breaks in a scratch copy, all caught. Not run: a real bench (CI `real-bench-tests` runs it).
