# Session log: erp-037-bench-smoke-render

Date: 2026-12-10
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent of the partner's coordinator)
Plan IDs: ERP-037

## Summary
The open Lows from the ERP-016 reviews (PR 204) are fixed with tests or recorded with a reason, and an opt-in real-bench smoke render of the branded tax invoice, quotation and purchase order passes on a local pinned bench; CI wiring is listed below for the coordinator.

## Open Lows found on PR 204 (step 1)
Read every review (6004864229, 6005388168, 6005534869, 6007168748) and every comment (9 issue comments, no inline comments).

| Low | Source | Outcome |
|---|---|---|
| UAE gate fails open on the adapter path when the invoice has no company address | review 6007168748 item 1 | Fixed |
| Dev bench sets no `CHANGE_ENGINE_ENV`, so the bench refuses every default branded document | review 6007168748 item 2 | Not fixed here (infra, outside the owned paths); see Open items |
| Neutral invoice line without `vat_rate` prints 0% | review 6007168748 item 3 (first raised in 6005388168 item 4) | Fixed |
| Hijri enabled in production prints unreviewed Arabic month text | review 6007168748 item 4 | Fixed |
| Standard invoice without a buyer VAT number is refused | review 6007168748 item 5 | Kept as is: relaxing it weakens a refusal on an UNVERIFIED ZATCA rule; see Open items |
| `tr.info-row` has no rule in the locked stylesheet | review 6005534869, still open in 6007168748 | Fixed (typography only) |
| Multi-line rounding carry untested on real engine output | review 6005534869, 6007168748 | Covered by the real-bench smoke render |
| Free-text UAE spellings (`U.A.E.`, Arabic) fall through the country check | comment 7064017091 | Adapter path closed by item 1 (ISO code from the Company record); direct callers stay with CMP-046 |
| Blank `primary_color` silently falls back while a blank accent raises | comment 7021338719 | Fixed |
| Labels outside the i18n catalogue; ERP-007 `- 0.00` discount; old product name in ERP-007 | 6005388168 item 7, 6005534869, 6004864229 | Already deferred to ERP-030; untouched |
| Neutral mode as a UAE tax invoice | 6005388168 item 3 | Deferred to CMP-046 (Q-553); untouched |
| Print legibility of borders and proposed tokens | comment 7061366507 | Brand lane, not a Low of this row; untouched |

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/bilingual_tax_invoice.py`: `sales_invoice_to_zatca_dict` also sets `seller["country_code"]` from the Company record (ERP-007 does not print it; ZATCA reads the country only from `seller.address`).
- `apps/engine/change_engine/change_engine/print_formats/branded_documents.py`: neutral tax invoice lines need `vat_rate` (`_lacks_vat_rate`, `_check_vat_rates`); a printed Hijri row whose Arabic text is not marked reviewed is refused outside dev and test (`hijri_month_names`).
- `apps/engine/change_engine/change_engine/print_formats/document_labels.py`: `require_review_exempt_env`, shared by `label_pair` and the Hijri check.
- `apps/engine/change_engine/change_engine/print_formats/brand_tokens.py`: only an absent primary colour takes the token default; a blank or non-text one is refused like the accent.
- `apps/engine/change_engine/change_engine/print_formats/document_layout.py`: one locked rule for `.totals-table tr.info-row` (font weight, size and colour only).
- `apps/engine/change_engine/change_engine/tests/test_erp_037_review_lows.py`: new, 15 tests, one class per Low.
- `apps/engine/change_engine/change_engine/tests/test_erp_037_branded_real_bench.py`: new opt-in live class on the CE-SEC-005 connection (`CE_SEC_005_REAL_BENCH=1` fails closed without a bench; offline it skips). Five tests: the renderers load the packaged token snapshot, the compliance engine and the Hijri table inside the bench; the bench as configured (no `CHANGE_ENGINE_ENV`) refuses the quotation, the purchase order and invoices with unreviewed Arabic, and renders an invoice with reviewed labels only; the quotation, purchase order and neutral invoice (ERP-016 synthetic payloads; no engine adapter exists for those yet) render with the locked layout and no engine marker; two submitted engine Sales Invoices (simplified and standard, three 33.33 lines, a 10% Net Total discount with a one-cent carry) print the engine's stored totals and line amounts through the ERP-007 adapter; a UAE Company record without an address makes the adapter send `AE`, and neutral mode refuses it. No `unittest.mock` import (the CE-SEC-005 zero-mock contract).

## Tests
- Baseline before any change (scratch venv with the CI engine pins, hijridate 2.6.0): ERP-016 179 OK; ERP-007 24 OK (1 skipped, no PDF backend); CMP-005 Hijri 29 OK (1 skipped); CMP-005 calendar 3 OK; ZATCA phase 1 3 passed.
- New tests written first: 11 failures and 6 errors before the fixes, across all five fixed Lows.
- After the fixes: ERP-037 Lows 15 OK; ERP-016 179 OK; ERP-007 24 OK (1 skipped); CMP-005 Hijri 29 OK (1 skipped); CMP-005 calendar 3 OK; ZATCA phase 1 3 passed. No new failures.
- Equivalence (scratch dump before and after, 22 files): ERP-007 HTML byte-identical in all 6 renders; the 12 branded HTML files differ only by the one added stylesheet rule; the 4 adapter payloads differ only by the added `seller.country_code`.

- Real bench, run locally on a throwaway Compose project built from `infra/dev/docker` (the runner's own helpers imported read-only from a scratch script outside the repo; one site provisioned like CI; the tests run inside the engine container with `CE_SEC_005_REAL_BENCH=1`, as the CE-SEC-005 phase does):
  - Run 1: CMP-005 then ERP-037 in one process. Tests 01 to 03 passed; test 04 was refused by the ZATCA print (one mandatory field missing: the time zone; the CI-style site has no System Settings time zone), and test 05 hit the engine rule that a USD invoice needs a USD receivable account. The class now sets the Saudi time zone in System Settings when the site has none (and restores it), as the engine's provisioning step does (`apps/engine/change_engine/change_engine/adapter/frappe_backend.py:374`), and test 05 reads the live UAE Company record with a plain invoice mapping. See Open items for the time zone.
  - Run 2, CMP-005 then ERP-037: 7 tests OK in 73.7 s (CMP-005 2, ERP-037 5); ERP-037 again on the same site: 5 OK in 3.8 s.
  - Run 3, ERP-037 alone on a fresh site (the setup-wizard branch): 5 OK in 63.5 s; again: 5 OK in 3.9 s.
  - Run 4, the full CI order in one process with the runner's environment (`ENGINE_INTERNAL_TOKEN`, `CE_SEC_005_REAL_BENCH=1`, `CE_SEC_005_SITE`, `ENGINE_PORT=8000`): CE-SEC-005 real bench, CE-SEC-005 live HTTP, CMP-005, BPL-068, then ERP-037: 57 tests OK in 116.7 s, no skip; ERP-037 again on the same site: 5 OK in 4.3 s.
  - Every run ended with `down -v --remove-orphans` and the removal of its own image tag; afterwards no container, volume, network or image of the four projects was left. Other running stacks on the machine were not touched.
- In CI the CE-SEC-005 phase took 39 s for 52 tests (run 48493895418, 2026-12-10) against its 300 s limit; this class adds about 64 s at most (fresh site), less after CMP-005 has run the setup wizard.
- The runner's offline contract tests (`infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py`) pass unchanged; the new live file also meets their three rules (no mock import, fails closed with `CE_SEC_005_REAL_BENCH=1` and no Frappe, skips offline).
- Every other test that imports the changed modules was searched for and run: `components/compliance/zatca_sa/tests/test_phase1.py` 32 passed; `contracts/tests/test_blueprint_modules.py -k brand_tokens` 1 passed (the other repo matches were unrelated strings).
- `scripts/check_repo_hygiene.py`: OK. `scripts/check_docs.py`: 0 errors, 1 warning that was already there (a broken ADR link in an earlier log of Eldon's).

## CI wiring needed (outside the owned paths; for the coordinator)
- `.github/workflows/tests.yml`, job `python-tests`, step "Tenant-branded document templates tests (ERP-016)", line 350: append `apps/engine/change_engine/change_engine/tests/test_erp_037_review_lows.py` to the `python3 -m unittest` command.
- `.github/workflows/tests.yml`, the "Live-only CE-SEC-005 suites run in real-bench.yml" comment block: after line 321 add `# apps/engine/change_engine/change_engine/tests/test_erp_037_branded_real_bench.py` (the Unmapped test guard greps for the path).
- `infra/dev/docker/run_real_bench_ci.py`, line 513: after `"change_engine.tests.test_bpl_068_real_bench",` add `"change_engine.tests.test_erp_037_branded_real_bench",`. `SEC005_TEST_TIMEOUT` (300 s) needs no change.
- Optional: add the live file to `ENGINE_TEST_FILES` in `infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py`.

## Open items
- Review 6007168748 item 2 (`CHANGE_ENGINE_ENV` on the dev bench): not changed, `infra/**` is outside this task. Setting `dev` in `docker-compose.dev.yml` would also switch on other dev-only paths (ERP-027 offline DDL simulator, ERP-026) for every real-bench test in the same stack, so this is a founder choice. Suggested: document in the bench README (ADR-0018) that branded documents with unreviewed Arabic only render with `CHANGE_ENGINE_ENV=dev` or `test`, and optionally pass `CHANGE_ENGINE_ENV=${CHANGE_ENGINE_ENV:-}` through to the engine so a developer can opt in. The smoke test proves today's behaviour (production refusal) on the live bench.
- Review 6007168748 item 5 (standard invoice without a buyer VAT number is refused): kept. Relaxing it would weaken a refusal on a ZATCA detail that is UNVERIFIED (unregistered B2B buyers); it needs a verified source and a Tier 3 decision, ideally a Q entry in `docs/open-questions.md` (not edited here).
- Time zone (found by the bench run): the print adapter reads System Settings `time_zone` (`bilingual_tax_invoice.py:1616`) and the ZATCA print refuses an invoice without it. The engine's provisioning step writes it per country (`adapter/frappe_backend.py:374`), but `scripts/provision_tenant_site.py` writes `time_zone` only to the site config (`bench set-config`), which the adapter does not read. A site that never runs the engine provisioning step (the CI bench site is one) cannot print a ZATCA tax invoice, from ERP-007 or the branded renderer; it fails closed. UNVERIFIED whether every production tenant runs that step. Not changed here (`adapter/**` and `scripts/` are outside this task).
- WEB-009 (document template settings, Eldon's lane, `doing`): a blank `primary_color` is now refused, so a caller must omit the field or send null for "not set"; sending `""` would refuse every branded document.
- Comment 7064017091 (free-text UAE spellings from direct callers): the adapter path now sends the ISO code from the Company record; direct callers stay with CMP-046 (UAE mode).
- Hijri gate: CMP-005's catalogue marks the Arabic month names `unreviewed`; the branded renderer refuses any printed status other than `reviewed`, so the gate stays closed if the catalogue's word for approved copy differs. ERP-007's own print (`render_tax_invoice_html`) is unchanged and still prints the Hijri row when settings enable it.
- The quotation and purchase order on the bench render from synthetic payloads: there is no adapter from engine quotations or purchase orders yet.
- Not checked: PDF or paper output, a native Arabic review, ZATCA sandbox validation.
- The brief listed this session log among the forbidden paths but also told the builder to create and fill it; it was treated as owned (created with `scripts/new_log.py`, as the brief says).

## Decisions
- None.

## Model and advisor
- Builder: Claude Opus 5.5. Advisor calls: 2 (one before the approach; one before finishing, which asked for the full CI-order bench run, the time zone check, the dependents run and the WEB-009 note, all done).

## Tokens or cost
Unknown.

## Next step
Coordinator: add the CI wiring above, commit, open the ERP-037 PR and ask for the cross-model review. Tier 3 (tax invoice rendering and the adapter payload, rigid zone).
