# Run sheet: ERP-022 Phase 1A manual golden system

Status: draft (ERP-022)
Owner: partner (runs the bench); eldon (independent trial-balance check, section 9)

## Purpose
Run the golden path in [../specs/golden-path-trading-sale.md](../specs/golden-path-trading-sale.md) (BPL-028) by hand on the pinned bench, time every step, and collect the evidence for Phase 1A in [../specs/phase-exit-criteria.json](../specs/phase-exit-criteria.json):
- **E1A-1** One synthetic company configured by hand on the real bench; all human time and gaps recorded.
- **E1A-2** Expected ledger and stock results independently checked.
- **E1A-3** Arabic document output and role views reviewed.
- **E1A-4** Versioned Blueprint-to-engine mapping proved with the real adapter for customer, item price, sales order and invoice. Not covered by this sheet; record it separately (BPL-029, [ADR-0030](../decisions/ADR-0030-blueprint-to-engine-mapping-contract.md)).

Every accounting figure below comes from the spec and stays UNVERIFIED until this run and Eldon's check confirm it. Synthetic data only. No customer, pilot or personal data.

## 1. Before you start
Check each box before step 1. Time spent here counts toward E1A-1, so record it in row P.
- [ ] Repo at or after current `origin/main`. Plan rows ERP-021 and BPL-028 are `done`. ERP-022 is set to `doing` with owner partner.
- [ ] The spec is open, and so are the open review points from the cross-model check in [PR #45, comment 6856744836](https://github.com/EldonsLogic/Orrery/pull/45#issuecomment-6856744836) (items 7 to 11). Wherever the spec and those points differ, record what the bench does. Do not silently pick one.
- [ ] Bench up per [../../infra/dev/docker/README.md](../../infra/dev/docker/README.md) section 3: own `COMPOSE_PROJECT_NAME`, generated passwords, `docker compose --env-file /dev/null -f infra/dev/docker/docker-compose.dev.yml up -d --build`, then `python3 infra/dev/docker/verify_dev_bench.py` passes.
- [ ] One fresh synthetic tenant site: `COMPOSE_PROJECT_NAME=<project> infra/dev/docker/provision_tenant.sh <tenant-id> <country>` (wraps `scripts/provision_tenant_site.py`; add `--dry-run` first to see the plan). Use an id that follows the one tenant id rule (ERP-039, ADR-0099 item 1): `t_`, then lowercase letters, digits and `_`, 5-63 characters, no trailing `_` and no engine name (for example `t_golden_trading`, default site `t-golden-trading.localhost`). The provisioner (`scripts/provision_tenant_site.py`) refuses anything else as given; it does not lower-case.
- [ ] Desk is not a working surface. Every site with the change engine app runs the route guard `enforce_internal_only` (`change_engine/api/route_guard.py`, registered as `before_request` in `hooks.py`; see [HEADLESS.md](../../infra/dev/docker/HEADLESS.md)). It has no dev exception and answers `/app` and `/desk` with 404. This comes from reading the code; it has not been tried live on this bench. Do the steps in `docker compose ... exec engine bench --site <site> console` (Frappe ORM), the way the ERP-021 proof did (`apps/engine/change_engine/change_engine/proofs/phase0_bench_proof.py`, E0-2). With no screens, the "screen" checks below become console checks. Record that as a gap.
- [ ] Engine settings, read back before step 1, with the value recorded:
  - perpetual inventory on (a Company field: read it in step 4, when the company exists);
  - `Stock Settings.valuation_method` = Moving Average;
  - `System Settings.rounding_method` = Commercial Rounding;
  - `Accounts Settings.enable_immutable_ledger` = 1 (Q-23);
  - no tax template on this path.

  `scripts/provision_tenant_site.py` sets valuation, rounding and the immutable ledger itself, as its last step (it does not go through the adapter). It reads them back on a new connection and stops if one differs; its output lists them in three `Ledger rule` lines. If any value is wrong here, record which one (ADR-0033). The command in step 4 sets these three again, and only these three: not perpetual inventory, and it does not remove a tax template. Step 1 can change the three values, so step 4 sets and reads them a second time.
- [ ] Arabic strings: with `COMPOSE_PROJECT_NAME` and `SITE_NAME` set, run `python3 infra/dev/docker/audit_arabic_translations.py --apply`, then run it again without `--apply`. Note how many strings are missing.

## 2. Timing table (E1A-1)
Fill in one row per step. Use wall-clock time. "Gap" means anything you had to do by hand that the product should do, any missing screen, or any workaround.

| # | Step | Start | End | Minutes | Gap / note |
|---|---|---|---|---|---|
| P | Prerequisites (section 1) | | | | |
| 1 | Company, chart of accounts, warehouse | | | | |
| 2 | Item, customer, price list | | | | |
| 3 | Users and roles | | | | |
| 4 | Opening stock | | | | |
| 5 | Sales order | | | | |
| 6 | Delivery | | | | |
| 7 | Invoice | | | | |
| 8 | Reports and tie-outs | | | | |
| 9 | Arabic document output | | | | |
| 10 | Role views | | | | |
| 11 | Failure and duplicate cases | | | | |
| | **Total** | | | | |

## 3. Setup steps (spec section 2)
1. **Company "Golden Trading Co"** (synthetic): single company, one fixed base currency, no tax. Minimal accounts must exist and be named: Bank, Accounts receivable, Inventory, Cost of goods sold, Sales, Opening equity. Warehouse **W1**. Expected: no ledger rows yet.
   If you make the company with the engine's company setup (`setup_complete`, as the ERP-021 proof does), the key `timezone` has no effect: the call the repo uses writes no zone from it, so step 4 sets and checks the zone (SA `Asia/Riyadh`, AE `Asia/Dubai`, EG `Africa/Cairo`, QA `Asia/Qatar`). The key `country` takes the country's name as the engine lists it ("Saudi Arabia", "United Arab Emirates", "Egypt", "Qatar"); a code such as `SA` fails the engine's check.
2. **Item ITEM-001**: stocked, unit "piece", valuation Moving Average. **Customer CUST-001**. Price list rate **15.00**. Expected: no ledger rows.
3. **Users**: one synthetic user per spec role (Owner, Sales, Warehouse, Finance), with `@example.invalid` addresses.
   - The mapping fixture names the engine roles `platform_owner`, `platform_sales`, `platform_warehouse` and `platform_finance` ([contracts/examples/engine-mapping-golden-path.json](../../contracts/examples/engine-mapping-golden-path.json), status draft). UNVERIFIED: whether these roles exist on the bench.
   - ERP-021 (E0-3) used the engine's stock roles `Sales User`, `Stock User` and `Accounts User`.
   - Record which roles you actually used, and any grant in the fixture that differs from spec section 3.
4. **Opening stock**: 100 pieces of ITEM-001 in W1 at 10.00, posted once.
   - [ ] **First, before anything is posted:** apply the ledger settings again. Company setup can undo them: the engine's `setup_complete`, which the ERP-021 proof calls, sets `Stock Settings.valuation_method` back to FIFO. The golden figures would not show this. Commit company setup first, then run (it creates nothing and can be repeated):

     `python3 scripts/provision_tenant_site.py --compose-project <project> --ledger-settings-only <site>`

     It must exit with 0 and print three `Ledger rule` lines. On any other exit, do not post and do not set a value by hand: record the message as a gap in row 1 and stop. A site that already has postings is refused and left unchanged if a value differs.
   - [ ] Then check the time zone, still before anything is posted, with the site's scheduler paused and no one signed in (a record made during the check is not seen): `python3 scripts/provision_tenant_site.py --compose-project <project> --regional-settings-only <site>`. It must exit with 0 and print `Regional      : time_zone = '<the country's zone>'` and `country = ...` lines with `=`. The `Users` line is about users' own zone only: its `->` or `=` is the Administrator's zone, and its count is the other users given the country's zone (`=` with a count above 0 still means users were repaired). On any other exit, do not post and do not set a value by hand: record the message as a gap in row 1 and stop. Company setup leaves records, so a needed System Settings change is refused and listed, never made.
     - Every user whose own zone is empty or `Asia/Kolkata` (the install default) gets the country's zone. A user who chose `Asia/Kolkata` on purpose cannot be told apart and is changed too; only a count is printed, so record it if your synthetic users include one.
     - `--dry-run` is refused in this mode: there is no preview. The command creates nothing and can be repeated.
   - [ ] Then open a new console, read back every setting from section 1, perpetual inventory included (the command does not cover that one), and record the values. Do not post until all of them are right.
   - If perpetual inventory is off, set it by hand, still before anything is posted: set `enable_perpetual_inventory` to 1 on the Company, as the ERP-021 proof does after its company setup (`phase0_bench_proof.py`, E0-2). Commit, read it again in a new console, and record it as a gap in row 1. Never set the three settings of the command by hand.
   - Expected posting: Dr Inventory 1,000.00 / Cr Opening equity 1,000.00.
   - Expected stock: W1 = 100 pieces, value 1,000.00.
   - Watch (PR #45, item 7): ERP-021 posted opening stock as a Material Receipt stock entry, with the expense account set to the engine's Equity account "Temporary Opening" (`phase0_bench_proof.py`, E0-2). That account stood in for the spec's Opening equity. Record which account you used. If the spec name and the bench name differ, record that as a spec gap.

## 4. Sale steps (spec section 4, expected results section 5)
| Step | Who | Action | Expected ledger | Expected stock | Result (actual) |
|---|---|---|---|---|---|
| 5 | Sales | Sales order: 10 x ITEM-001 at 15.00 for CUST-001, submit | none | none (W1 stays 100) | |
| 6 | Warehouse | Delivery of 10 from W1 against the order, submit | Dr Cost of goods sold 100.00 / Cr Inventory 100.00 | W1 100 to 90 | |
| 7 | Finance | Invoice from the delivery (10, 150.00), review, post (a human action, ADR-0027). Leave the invoice's stock update off (`update_stock = 0`, as ERP-021 did) | Dr Accounts receivable 150.00 / Cr Sales 150.00 | **no second stock movement** | |

Owner approval: the spec's role table says the Owner "approves postings", but section 4 has no Owner step (PR #45, item 11). Run section 4 as written and record this as open.

## 5. Reports and tie-outs (step 8)
Run these and export each one to a text or CSV file outside the repo: Trial Balance, General Ledger (all entries), Stock Balance (quantity and value), Accounts Receivable.
- ERP-021 did not use the reports. It summed the GL Entry rows and read `Bin.stock_value` and `Sales Invoice.outstanding_amount` directly.
- Do both if you can. The reports are what a user sees; the raw rows are the cross-check.
- UNVERIFIED: running a report from the console (for example `frappe.desk.query_report.run(...)`), including the exact report names and filters. Record what you used.
- [ ] Trial balance matches spec section 5: Inventory Dr 900.00; Accounts receivable Dr 150.00; Cost of goods sold Dr 100.00; Sales Cr 150.00; Opening equity Cr 1,000.00; totals 1,150.00 = 1,150.00.
- [ ] Stock value of ITEM-001 = 90 x 10.00 = 900.00 = Inventory account.
- [ ] Accounts receivable ageing = receivable account = 150.00.
- [ ] 150.00 on the order total, the invoice preview, the printed invoice, the ledger and the receivable report.
- [ ] Hand the export pack to Eldon (section 9) **before** you write your own PASS/FAIL for E1A-2.

## 6. Arabic document output (step 9, E1A-3)
Render the posted invoice with the country-neutral profile. Inside the console: `from change_engine.print_formats.bilingual_tax_invoice import render_frappe_sales_invoice_html`, then render the invoice doc with `mode="neutral"` and write the HTML to a file outside the repo. UNVERIFIED: whether provisioning installs the print format (`install_bilingual_tax_invoice_print_format`), and the PDF backend on the bench. Never commit the rendered file.
- [ ] Arabic and English on the same document, with the same figures (150.00; quantity 10; unit price 15.00).
- [ ] RTL layout: Arabic reads right to left, numbers and codes stay left to right, and nothing is mirrored or clipped.
- [ ] Country-neutral: no ZATCA or other country e-invoicing fields, and no QR code required on this path (spec section 8).
- [ ] The product name appears only as **Seshna** in Latin letters, never in Arabic script (ADR-0066).
- [ ] No engine name anywhere a customer could see it (ADR-0016): body text, title, footer, metadata, the PDF producer field and the file name. Search the HTML and the PDF text for the engine names and record the hit count (must be 0).
- [ ] A native Arabic speaker reviews the output (spec section 8). Record who reviewed it (a role, not a personal detail) and what they found.

## 7. Role views (step 10, E1A-3; spec sections 3 and 6)
For each role, switch to its synthetic user with `frappe.set_user(<user>)` in the console and record **allowed / denied** per row. A check passes only if it was denied with no partial figure.

Use only calls that enforce permissions: `frappe.has_permission(doctype, ptype, user=...)` and `frappe.get_list(...)`, as ERP-021 E0-3 did. Do not use `frappe.get_all` or `frappe.db.*`: they skip permission checks and would show a false "allowed". Field masks, such as item cost through `Item.valuation_rate` at permlevel 1, need a field-level read as that user. Switch back to `Administrator` afterwards.

| Role | Must be denied | Must work |
|---|---|---|
| Sales | ledger, item cost, stock value report: in the screen, report, export and chat | create sales order; see prices and customers |
| Warehouse | selling prices, receivables, ledger: same four channels | create and submit delivery; see quantities |
| Finance | changing permissions | review and post the invoice; see the ledger and reports |
| Owner | nothing | see everything |

- [ ] Sales asks the chat for cost of goods or margin, and for an aggregate (total cost): both refused. If no chat exists on this bench, write "not checked: no chat surface" rather than PASS.
- [ ] Fail closed: with a role or policy that cannot be evaluated (for example, a user with no role), the operation is denied.

## 8. Failure and duplicate cases (step 11; spec section 7)
Run each case on the same site, or on a fresh copy if one would disturb the others. Record exactly what happened.

| # | Case | Expected | Actual |
|---|---|---|---|
| 7.1 | Submit the delivery twice (double click or retry) | exactly one stock movement and one posting | |
| 7.2 | Interrupt between delivery and invoice, then recover | no duplicate, no orphan posting, state visible. PR #45 item 10 asks for an interruption inside one submit; record it as open unless you also run it | |
| 7.3 | Deliver more than stock on hand | clear error, nothing posted | |
| 7.4 | Invoice more than delivered | blocked | |
| 7.5 | Cancel the posted invoice (with `enable_immutable_ledger = 1`) | correcting entries, history not edited. Q-16 needs this shown live, with source-row links. PR #45 item 9 prefers a credit note: record it as open | |
| 7.6 | Same sale with a 10 percent document discount | 135.00 on the order, preview, printed invoice, ledger and receivable report. Record whether discount accounting was on or off (PR #45 item 8) and the discount-path result ([ADR-0056](../decisions/ADR-0056-golden-path-mapping-gaps.md)) | |

## 9. Eldon's independent trial-balance check (E1A-2)
Done by Eldon, independently of the partner, with a different model from the one the partner used for this run.
- **He receives:** the export pack from section 5 (trial balance, general ledger, stock balance and receivable report as files) and both settings read-backs (section 1 and step 4). He does not receive the partner's PASS/FAIL notes or expected-value annotations.
- **He recomputes first:** the trial balance by hand from spec section 2 (opening state) and section 4 (the steps), before he opens the export pack. This is the spec's E1A-2 method (section 9).
- **He compares:** each trial-balance line (account, debit, credit, totals); stock quantity 90 and value 900.00 against the Inventory account; receivable 150.00 against the ageing report; and the discount variant at 135.00 if 7.6 was run.
- **He records:** in his own session log (`--author eldon`), one line per comparison, plus `- E1A-2: PASS <note>` or `- E1A-2: FAIL <the line that differs>`, with the model he used. The partner never edits that entry.
- **On a discrepancy:** follow spec section 9. Record it, find whether the spec or the engine setting is wrong, fix that cause, and run again. Never edit the expected figures to match the bench.

## 10. What to record in the session log
Partner log: `python3 scripts/new_log.py --author partner --tool <tool> --slug erp-022-golden-path-run --ids ERP-022 --model <model>`.
- The timing table (section 2), with total minutes and the list of gaps.
- The bench identity: pinned versions from `verify_dev_bench.py`, the Compose project, the synthetic site name, and both settings read-backs (section 1 and step 4).
- Actual postings and stock per step (sections 3 and 4), the report tie-outs (section 5), the Arabic output checks and reviewer role (section 6), the role-view table (section 7), and the case table (section 8).
- Evidence lines in the exact format `scripts/phase_exit_check.py` reads: `- E1A-1: PASS <note or link>` and `- E1A-3: PASS <note or link>` (or `FAIL <reason>`). E1A-2 links to Eldon's log entry. E1A-4 is out of scope here.
- Open items: PR #45 items 7 to 11, Q-16 (cancellation and source-row links live), ERP-003 settings gap. Each one either becomes a plan row or an open question, or you record why it does not need one.
- **Phase exit wording:** add the header `Phase exit: 1A` only to the log of the run that closes Phase 1A. That run needs every one of E1A-1 to E1A-4 recorded as `PASS` with a note, plan rows BPL-028, BPL-029 and ERP-022 `done`, a line `Reviewed by: <name> (<model>)` from the other founder or a different model, and `python3 scripts/phase_exit_check.py --phase 1A` passing. A log with any `FAIL` line must not carry that header.

## 11. Rollback
The site is disposable only when it is a site you made yourself on the dev bench for this run, with synthetic data. Drop only such a site, never one that holds a company, or stop only your Compose project (`docker compose ... stop`); removing volumes destroys the synthetic data. Keep exports and rendered invoices outside the repo.
