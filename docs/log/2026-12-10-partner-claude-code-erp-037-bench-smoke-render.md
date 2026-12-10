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
| Neutral invoice line without `vat_rate` prints 0% | review 6007168748 item 3 (first raised in 6005388168 item 4) | Fixed for direct payloads (narrowed, see Fix round 1) |
| Hijri enabled in production prints unreviewed Arabic month text | review 6007168748 item 4 | Fixed (branded renderer only; ERP-007's own print is unchanged) |
| Standard invoice without a buyer VAT number is refused | review 6007168748 item 5 | Kept as is: relaxing it weakens a refusal on an UNVERIFIED ZATCA rule; see Open items |
| `tr.info-row` has no rule in the locked stylesheet | review 6005534869, still open in 6007168748 | Fixed (typography only) |
| Multi-line rounding carry untested on real engine output | review 6005534869, 6007168748 | Covered by the real-bench smoke render |
| Free-text UAE spellings (`U.A.E.`, Arabic) fall through the country check | comment 7064017091 | Adapter path closed by item 1 (ISO code from the Company record) for the mapped spellings only (narrowed, see Fix round 1); direct callers stay with CMP-046 |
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

## CI wiring (added by the coordinator in the same PR)
- `.github/workflows/tests.yml`, job `python-tests`, step "Tenant-branded document templates tests (ERP-016)", line 350: append `apps/engine/change_engine/change_engine/tests/test_erp_037_review_lows.py` to the `python3 -m unittest` command.
- `.github/workflows/tests.yml`, the "Live-only CE-SEC-005 suites run in real-bench.yml" comment block: after line 321 add `# apps/engine/change_engine/change_engine/tests/test_erp_037_branded_real_bench.py` (the Unmapped test guard greps for the path).
- `infra/dev/docker/run_real_bench_ci.py`, line 513: after `"change_engine.tests.test_bpl_068_real_bench",` add `"change_engine.tests.test_erp_037_branded_real_bench",`. `SEC005_TEST_TIMEOUT` (300 s) needs no change.
- Optional, not done: add the live file to `ENGINE_TEST_FILES` in `infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py` (see Fix round 1, L5).
- The first three items are in PR 678, so both new files run in CI.

## Open items
- Review 6007168748 item 2 (`CHANGE_ENGINE_ENV` on the dev bench): not changed, `infra/**` is outside this task. Setting `dev` in `docker-compose.dev.yml` would also switch on other dev-only paths (ERP-027 offline DDL simulator, ERP-026) for every real-bench test in the same stack, so this is a founder choice. Suggested: document in the bench README (ADR-0018) that branded documents with unreviewed Arabic only render with `CHANGE_ENGINE_ENV=dev` or `test`, and optionally pass `CHANGE_ENGINE_ENV=${CHANGE_ENGINE_ENV:-}` through to the engine so a developer can opt in. The smoke test proves today's behaviour (production refusal) on the live bench.
- Review 6007168748 item 5 (standard invoice without a buyer VAT number is refused): kept. Relaxing it would weaken a refusal on a ZATCA detail that is UNVERIFIED (unregistered B2B buyers); it needs a verified source and a Tier 3 decision, ideally a Q entry in `docs/open-questions.md` (not edited here).
- Time zone (found by the bench run): the print adapter reads System Settings `time_zone` (`bilingual_tax_invoice.py:1616`) and the ZATCA print refuses an invoice without it. The engine's provisioning step writes it per country (`adapter/frappe_backend.py:374`), but `scripts/provision_tenant_site.py` writes `time_zone` only to the site config (`bench set-config`), which the adapter does not read. A site that never runs the engine provisioning step (the CI bench site is one) cannot print a ZATCA tax invoice, from ERP-007 or the branded renderer; it fails closed. UNVERIFIED whether every production tenant runs that step. Not changed here (`adapter/**` and `scripts/` are outside this task).
- WEB-009 (document template settings, Eldon's lane, `doing`): a blank `primary_color` is now refused, so a caller must omit the field or send null for "not set"; sending `""` would refuse every branded document.
- Comment 7064017091 (free-text UAE spellings from direct callers): the adapter path now sends the ISO code from the Company record when its country is one of the mapped spellings (narrowed, see Fix round 1); direct callers stay with CMP-046 (UAE mode).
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
Done: the CI wiring above is in PR 678, which is open for review. Tier 3 (tax invoice rendering and the adapter payload, rigid zone). Fix round 1 is below.

## Fix round 1 (PR 678, RULES 42 review round 1: PASS, 1 Medium, 6 Low)
Fixer: Claude Opus 5.5 (same model as the builder). Reviewer of round 1: Claude Fable 5.2 (same family, a different model).

| Finding | Outcome |
|---|---|
| M1: the adapter sent `vat_rate` `0.00` when it found no rate, so the neutral refusal never fired through it | Fixed in neutral mode. When a line has no rate of its own (`vat_rate` or item tax) and the document rate is missing or 0 while the VAT total is not 0, the adapter now leaves `vat_rate` out and the branded neutral renderer refuses (`Line N: vat_rate is required`). ZATCA mode, invoices with no VAT, and lines with their own rate are unchanged. ERP-007 prints a missing rate as 0%, exactly as before. |
| L1: the UAE gate failed open when the Company record could not be loaded | Fixed. In neutral mode (asked for or resolved by `auto`), the adapter refuses when the engine module is present and the invoice's Company record raises or returns nothing. ZATCA mode, and calls with no engine module, are unchanged. This refusal also applies to the installed ERP-007 print, but only on that error path. |
| L2: country spellings outside the ten-entry map | No code change. The map stays as it is. The PR-body wording is narrowed: the adapter path holds while the Company record carries the engine's standard English country name, and other spellings stay with CMP-046 as before. |
| L3: the Hijri gate reads the review status from the rendered HTML | No code change. Not reachable today, because the only Hijri printer sets the attribute. The smaller fix (refuse a Hijri row that has no status) would still read the HTML, because the row's only other marker, `data-calendar-source`, comes from the same printer. So it keeps the coupling, and the real fix is to carry the status on the view. Recorded for the owner of the print settings (CMP-023). ERP-007's installed print still prints the unreviewed month names when settings enable Hijri. |
| L4: Eldon's re-review item 2 (`CHANGE_ENGINE_ENV` on the dev bench) | Open founder question (below). Nothing in `infra/` was changed. |
| L5: the live test file over-claimed | Fixed. The docstring and test 02 (renamed `test_02_production_refuses_unreviewed_arabic_on_a_live_bench`) now say that the test removes the variable itself, which proves the production refusal, not the bench's own configuration. The docstring also lists what is deleted (the invoices and the two addresses) and what stays (companies, customers, item, VAT account, fiscal year). The "bench as configured" wording in Files touched above is superseded by this row. The zero-mock list in `infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py` was not edited, because it is unclear whether it should cover every live file: its docstring does not say, and `test_bpl_068_real_bench`, also in the same runner call, is not listed either. The new file meets the list's three rules, as checked by hand in round 1. |
| L6: the log was stale on the CI wiring | Fixed. The CI wiring section and Next step now say the wiring is in the PR, and the Hijri row says "branded renderer only". |

Open founder question (RULES 53, review 6007168748 item 2):
- Should the dev bench set `CHANGE_ENGINE_ENV`, or should the bench README document it (ADR-0018)?
- Setting `dev` for the whole stack would also switch on other dev-only paths for every real-bench test.
- Suggested: document it in the bench README, and if a pass-through is added, have the CI runner pin it empty.
- Nothing in `infra/` was changed.

Gaps that remain after M1, stated so the claim is not wider than the fix:
- The installed ERP-007 neutral print still shows 0% on such a line while the totals carry VAT. This is unchanged on purpose and needs an owner.
- The new refusal depends on the adapter resolving to neutral mode or being asked for it. A caller that asks the adapter for `zatca_sa` and then renders branded neutral goes around it.
- A neutral invoice whose only tax row is a fixed amount, for example a stamp duty, now refuses in the branded renderer.
- A line that carries its own 0 rate (a direct payload with `"0"`, or item tax `{"VAT": 0}`) still prints 0% while the totals carry VAT. This is kept so that invoices mixing exempt and taxed lines still print. Closing it would need a check on the tax figures, which is rigid zone, and was not done.

Tests (scratch venv with the CI engine pins):
- New tests written first: 7 failures before the fix (M1 three shapes, L1 four cases).
- After the fix:
  - The CI step for ERP-016 plus the Lows file: 202 OK.
  - The Lows file alone: 23 OK.
  - ERP-007: 24 OK, 1 skipped.
  - CMP-005 calendar and Hijri: 32 OK, 1 skipped.
  - `components/compliance/zatca_sa/tests/test_phase1.py`: 32 passed.
  - `test_zatca_phase1_engine.py`: 3 passed.
  - The live file offline: skipped cleanly.
  - The runner contract tests: 10 OK.
- Equivalence: a scratch dump of 37 files (the round-0 dump plus neutral adapter cases with rates, item tax, an explicit line rate and no VAT) is byte-identical before and after.
- M1 repro cases (amount-only row with no rate, and with rate 0.0):
  - The payload differs only by the removed `vat_rate`.
  - ERP-007 HTML is byte-identical.
  - The branded neutral render went from printing 0% to refusing.
- Not run: the live real-bench tests (they need Docker; CI runs them).

Advisor calls in this round: 3.
- Call 1: before the approach.
- Call 2: settled a conflict. The first answer assumed a change to the shared rate extractor, and the fix is limited to neutral mode instead.
- Call 3: before done. It asked for the fourth M1 gap, the over-claims left in this log and the L3 wording, all done.

## Fix round 2 (PR 678, Eldon's review at b55bb791: changes requested, 1 required item)
Fixer: Claude Sonnet 5.5 (sub-agent of the partner's coordinator). Documentation only; no code or test changed.

- Required item (`CHANGE_ENGINE_ENV` on the dev bench, L4 and review 6007168748 item 2): `infra/dev/docker/README.md` now says the switch is off by default, stays unset on every shared or dev bench, what it does, and that turning it on is a founder decision. This answers the open founder question in the sections above. The partner's verbatim answer on 2026-12-10 was "No" (PR comment 7581644643).
- Standard tax invoice without a buyer VAT number: both founders keep the refusal. Eldon: PR comment 7580190246. The partner, 2026-12-10, verbatim "Yes I agree!!" (PR comment 7581707593).
- Where the refusal is, under `apps/engine/change_engine/change_engine/`: `print_formats/document_layout.py:304` requires the buyer's VAT number label on a standard invoice, checked at `:537-544` and raised at `:572-575`, called from `print_formats/branded_documents.py:206`. Pinned by `tests/test_erp_016_branded_templates.py:2826` (`test_standard_invoice_without_buyer_vat_number_is_refused`, missing key only).

Found while confirming it, not fixed (code is out of scope for this round, rigid zone):
- The check looks for the Arabic label text anywhere in the buyer block, not for a VAT number. A scratch probe with no buyer VAT number rendered a standard invoice when the label's words were in the buyer's Arabic name, and again when they were in the buyer's address. No hook or caller uses the branded renderer yet. It needs an owner before one does.
- The refusal is in the branded renderer only, which nothing calls yet. The installed print does not refuse (already noted in the round 1 security review): `hooks.py:108` registers `render_frappe_sales_invoice_html`, which calls `render_tax_invoice_html`, and that rendered the same invoice without a buyer VAT number in the same probe.

Tests: `TestStricterZatcaVerifier` in the ERP-016 file, 5 OK. `scripts/check_repo_hygiene.py`: OK. `scripts/check_docs.py`: 0 errors, the same 1 warning as before.

Advisor (Opus 5.5) calls in this round: 2 (one before writing, one before done).
