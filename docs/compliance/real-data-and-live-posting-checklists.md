# Real-data entry and live-posting checklists, and the accountant sign-off route

Status: draft
Owner: eldon
Plan ID: LEG-019
Related: [market-pack-release-checklist.md](market-pack-release-checklist.md), [country-pack-framework.md](country-pack-framework.md), [../runbooks/release-checklist.md](../runbooks/release-checklist.md), [../GATES.md](../GATES.md), [../specs/phase-exit-criteria.json](../specs/phase-exit-criteria.json) (Phase 2), [ADR-0031](../decisions/ADR-0031-rigid-zone-code-authorship.md), [ADR-0059](../decisions/ADR-0059-draft-country-packs-in-sandbox.md), [ADR-0063](../decisions/ADR-0063-country-pack-certification-record.md), [ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md)

## What this is
Two checklists for one pilot tenant in Saudi Arabia (`SA`), the United Arab Emirates (`AE`), Egypt (`EG`) or Qatar (`QA`), and the manual route by which an accountant signs.

| Checkpoint | Must be complete before | Phase 2 evidence |
|---|---|---|
| Checklist 1, real-data entry | Any real customer figure, name, employee record or document enters the platform, including a simulation that uses real figures | E2-1, E2-2 |
| Checklist 2, live posting | The first entry that the business relies on: a ledger posting, an issued invoice, a tax figure or a payroll file | E2-2, E2-3, E2-4, E2-5 |

Both cover E2-6 (market requirements reviewed) through the market rows.

This is a draft for review. Nothing in it is signed, and it is not legal, tax or accounting advice. It passes no gate. It sits beside, and does not replace:
- the [market-pack release checklist](market-pack-release-checklist.md) (one per market and pack version),
- the [tenant release checklist](../runbooks/release-checklist.md) (each tenant environment change),
- the gate and phase exit criteria in [../GATES.md](../GATES.md).

## Rules for filling it
1. One filled copy per tenant and market. **Filled copies stay in the approved evidence store, outside this repository**, because this repository is public and a filled copy identifies a customer. Leave this template blank.
2. Result is `PASS`, `FAIL` or `N/A`. `N/A` needs a written reason and the signature of the role in the Signs column. Missing research is not a reason.
3. A checkpoint is open while any of its rows is blank or `FAIL`. A company-wide row (common) and the rows of the tenant's own market both apply.
4. An agent may collect evidence and draft a result. Only the named person signs.
5. Regulation facts below carry their source, access date and confidence as recorded in the repository research file named beside them. They were not opened again for this draft. Re-open the source before relying on a row.

| Role | Who | Signs |
|---|---|---|
| Founder | Eldon or the partner | Product, engineering and operational evidence |
| Accountant | A named, qualified accountant for the tenant's market | Accounting, tax and payroll treatment, opening balances |
| Lawyer | Counsel for the market | Legal duties, data processing and hosting |
| Owner | The customer's owner or authorised signatory | Consent, the accuracy of the data given, acceptance of balances |

## Manual accountant sign-off route
There is no accountant screen yet, so the route is a signed document and a recorded reference.

### Steps
| Step | When | Who | What happens |
|---|---|---|---|
| A1 Appoint | Before real data | Founder | Name the accountant for the market; check qualification and independence from whoever wrote the code under review; agree scope, confidentiality and data-protection terms; record the reference |
| A2 Brief | Before real data | Founder | Give the review pack (below) built from synthetic data only |
| A3 Pack sign-off | Before real data | Accountant | Sign the tax, chart and rounding treatment of the exact pack version (market-pack checklist S5 to S7, C1 to C4). The founder records it in the pack's certification record. A production load refuses a pack without it, and real figures require a production load ([framework section 6](country-pack-framework.md#6-go-live-gate-cmp-034-cmp-035), ADR-0059, ADR-0063) |
| A4 Opening balances | After import into the tenant, before live posting | Accountant and Owner | Reconcile and sign statement 2 |
| A5 First period | After live posting starts, at the first period close | Accountant | Recompute the trial balance, tax figures and any payroll totals against the source documents; record findings |
| A6 Re-sign | On any trigger below | Accountant | New statement for the changed scope |

Access: the default is that the accountant works from exports handed over by the owner. If the accountant needs access to the tenant, they get their own named account with a least-privilege role, approved by the owner and removed at the end. Credentials are never shared. They approve no posting on the platform unless the owner has given them that role under the [action-policy table](../security/action-policy-table.md).

Re-sign triggers: a new pack version; a change to chart of accounts, tax codes, valuation method, rounding or quantity precision; a change in the law that reaches a signed item ([regulation-watch.md](regulation-watch.md)); a correction to opening balances; a change of accountant for work still open.

### Review pack given to the accountant
- Pack id and version, its sources with access dates, and its `UNVERIFIED` list.
- Chart of accounts, tax codes, numbering, rounding, valuation method (Moving Average, [ADR-0033](../decisions/ADR-0033-v1-valuation-rounding-and-arabic-review.md)).
- Worked examples whose expected figures were not produced by the code under test (ADR-0031), including a credit note, a sales return, a part payment and a period close.
- Sample invoices, credit and debit notes in Arabic and the second language.
- The [golden-path trading spec](../specs/golden-path-trading-sale.md) with its hand-computed trial balance.
- The questions in the next table.

### Questions already waiting for this accountant
| ID | Question | Recorded in | Must be answered before |
|---|---|---|---|
| X1 | Confirm Moving Average valuation and half-away-from-zero rounding | ADR-0033, BPL-028 | Live posting |
| X2 | A sales return comes back at the current moving-average cost, not the delivery cost. Confirm, then record it in an ADR beside ADR-0033. The Saudi review 1 record (row A5) states that returns reverse at the original cost, so this is in conflict for `SA` (CMP-066) | Q-514 (a), [ksa-accountant-review-1.md](ksa-accountant-review-1.md) | Stock goes live |
| X3 | Quantities are limited to 2 decimals. Confirm this fits the business; the input guards are ERP-041 | Q-514 (b), Q-557 | Stock goes live |
| X4 | Review the golden-path spec and engine settings | BPL-028 | Phase 2 starts |
| X5 | Accounting and tax terms in Arabic, and whether wording differs by market (a native Arabic speaker reviews the language) | Q-28, Q-812 | Live posting |
| X6 | Tax figures of the e-invoicing code | ADR-0042, ADR-0031 condition 3 | Live e-invoicing |

The [Saudi accountant review 1](ksa-accountant-review-1.md) accepted on 2026-12-06 covers its question pack only (Q-819). It does not satisfy any row or step here, including for `SA`.

### Sign-off statements (templates)
The accountant signs on their own paper or by a signature method counsel accepts, in Arabic, English or both. Whether a market requires a particular licence, form or signature method for this statement is `UNVERIFIED` (open item O3).

**Statement 1, pack treatment**
> I, [name], [qualification and licence reference], reviewed country pack [id] version [x], commit [hash], for [market] using the review pack dated [date]. In my professional opinion the chart of accounts, tax codes, rounding, filing periods, invoice content and [payroll items in scope] are suitable for businesses of the type described in the pack's scope statement. Excluded or not reviewed: [list]. Open findings: [list, or none]. This statement covers this version only. [signature, date]

**Statement 2, opening balances**
> I, [name], reconciled the opening balances of [tenant] at cut-over date [date], import batch [reference], to [source records]. The opening trial balance balances; receivables, payables, stock, bank, cash, tax and payroll control accounts agree to their detail within the tolerances agreed in writing on [date]: [tolerances and differences]. [signature, date]
> Owner: I confirm the source records given are complete and I accept these balances. [signature, date]

### What is recorded
The signed original goes to the approved evidence store. The record holds: statement number, accountant's name and qualification reference, market, pack id and version, commit, date, scope and exclusions, open findings, and a reference to the file. The repository holds the pack certification record (accountant name, market, `signOffRef`, founder; [framework](country-pack-framework.md#certification-record-production-only)) and no tenant statement.

## Checklist 1: before real-data entry

### 1A Common to all markets
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| RD1 | Customer agreement and data processing agreement are signed, with sub-processors, AI use and exit terms | Signed versions | Founder, Owner, Lawyer | | |
| RD2 | A named owner for this tenant's data, and the list of data types to be entered, with the sensitive ones marked (national ID, bank details, salaries, health and similar) | Data inventory | Founder, Owner | | |
| RD3 | The hosting location for the system of record, files and backups is approved for this market | Hosting decision, region record, counsel's answer | Founder, Lawyer | | |
| RD4 | Every cross-border transfer route, AI model calls and staff support access included, has a recorded legal basis. Outside a consented pilot tenant content stays in-country (Q-10, Q-880), with the Egypt exception in ADR-0122. Any pilot consent is recorded by the tenant owner (Q-882) | Transfer list; consent record; gateway region policy result | Founder, Lawyer, Owner | | |
| RD5 | Access controls: per-user accounts, roles by function and scope, support access just-in-time and audited, no shared credentials | Role test results; scoped-access leak tests (QA-019 where scoped chat is on) | Founder | | |
| RD6 | Retention and deletion periods are set from sources, with legal hold, and export and deletion work | Configured values; export test | Founder, Lawyer | | |
| RD7 | Incident path: who acts, breach deadline and recipients for this market | [Incident response](../security/incident-response.md) entry naming the person | Founder, Lawyer | | |
| RD8 | The tenant runs on a production environment with the pack loaded as `production`; no real figure has been used in a sandbox or test load | Load result on the reviewed commit | Founder | | |
| RD9 | The accountant is named and engaged (step A1), and pack statement 1 is recorded | Certification record; evidence reference | Founder, Accountant | | |
| RD10 | Real data is covered by a recorded release of this market's pack (market-pack checklist) | Filled copy for this pack version | Founder | | |
| RD11 | Agents and model features that will see the data are listed; draft-only unless the action-policy table says otherwise; kill switch works | Agent list; SEC-020 grant; test | Founder, Owner | | |

### 1B Market rows

#### Saudi Arabia
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| SA-RD1 | Books, invoices and records, backups and admin access included, are planned in the Kingdom until Q-863 is answered | VAT Implementing Regulations Art. 66(3), VERIFIED (unofficial English), 2026-12-10: https://www.zatca.gov.sa/en/RulesRegulations/Taxes/Documents/Implmenting%20Regulations%20of%20the%20VAT%20Law_EN.pdf ([cmp-001](../research/cmp-001-reverification.md) K9) | Lawyer, Founder | | |
| SA-RD2 | Personal data law duties met: transfer basis, registration with the regulator and data protection officer answered | Partly verified, 2026-12-10: https://dgp.sdaia.gov.sa/wps/portal/pdp/home (cmp-001 K16); transfer rules in [cmp-019 Saudi](cmp-019-saudi-ai-and-hosting-rules.md) row A3 (read 2026-12-03, URLs in [inf-017](inf-017-in-country-hosting-fact-sheet.md)) | Lawyer | | |
| SA-RD3 | Customer is not a government body, critical infrastructure operator or SAMA-regulated firm, or a separate review covers it | [cmp-019 Saudi](cmp-019-saudi-ai-and-hosting-rules.md) rows A5 to A10, mixed confidence | Founder, Lawyer | | |

#### United Arab Emirates
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| AE-RD1 | Which data protection regime applies (federal law, DIFC or ADGM), and the transfer basis, are answered | Federal Decree-Law 45/2021 in force since 2022-01-02, partly verified, 2026-12-10: https://u.ae/en/about-the-uae/digital-uae/data/data-protection-laws ; executive regulations and ADGM rules `UNVERIFIED` (cmp-001 U13, U14) | Lawyer | | |
| AE-RD2 | Sector localisation rules checked for the customer's sector | No general rule found, `UNVERIFIED` (cmp-001 U15, [inf-017](inf-017-in-country-hosting-fact-sheet.md)) | Lawyer | | |

#### Egypt
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| EG-RD1 | Storing or sending personal data abroad has a PDPC licence or permit and consent, or the data stays in Egypt. This covers hosting and support access, not only model calls | Law 151/2020 Arts. 14-16 and Decision 816/2025; law text official, regulations from a secondary host, 2026-12-10; applying it to SaaS hosting is our reading ([cmp-019 Egypt and Qatar](cmp-019-egypt-qatar-ai-and-hosting-rules.md) EG1, sources in inf-017 E1, E1a) | Lawyer, Founder | | |
| EG-RD2 | Model calls leaving Egypt use the placeholder step of [ADR-0122](../decisions/ADR-0122-egypt-placeholders-amend-q880-q881.md), wired and tested. Until it is wired, no such call is made with the tenant's personal data. ADR-0122 is the founders' decision; counsel has not confirmed it | ADR-0122 (the step is OPR-045, built and not wired) | Founder, Lawyer | | |
| EG-RD3 | Data protection officer and processor licence answered | Secondary, `UNVERIFIED`, 2026-11-18: https://cms.law/en/are/legal-updates/egypt-s-pdpl-executive-regulations-issued-one-year-compliance-countdown-begins ([egypt-research](egypt-research.md) 3.2, 3.4; Q-199, Q-742) | Lawyer | | |

#### Qatar
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| QA-RD1 | Books and records location answered (Q-889). The founder answer Q-206 (a Gulf-region copy) is pending official confirmation and may not satisfy the rule; until counsel answers, plan books and backups in Qatar | Income Tax Executive Regulations Art. 36(1), VERIFIED (unofficial English), 2026-12-10: https://gta.gov.qa/assets/pdf/Income%20Tax%20Law%20EN%202024.pdf ([cmp-019 Egypt and Qatar](cmp-019-egypt-qatar-ai-and-hosting-rules.md) QA1) | Lawyer, Founder | | |
| QA-RD2 | Personal data duties met, including regulator permission for special-nature data (health and similar) before it is entered | Law 13/2016 Arts. 15, 16, VERIFIED (unofficial English); inf-017 row Q1 and [data-protection-egypt-qatar.md](data-protection-egypt-qatar.md) section 2 | Lawyer | | |
| QA-RD3 | Customer is not a Qatar Central Bank licensee or government body, or a separate review covers it | cmp-019 Egypt and Qatar QA5 to QA7, secondary | Founder, Lawyer | | |

## Checklist 2: before live posting

Checklist 1 is complete and still true.

### 2A Common to all markets
| ID | Check | Evidence that proves it | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| LP1 | Production environment in the approved region, on a pinned release that passed CI | Release record; [tenant release checklist](../runbooks/release-checklist.md) | Founder | | |
| LP2 | Backup taken and a timed restore tested for this tenant, with the reconciliation of external actions after restore | Restore record | Founder | | |
| LP3 | Full export and exit procedure tried; the owner can get their data | Export output; written procedure | Founder, Owner | | |
| LP4 | Company settings confirmed: legal entity, tax registration, currency, fiscal year, calendar, work week, valuation method, rounding, numbering | Settings export | Founder, Owner, Accountant | | |
| LP5 | Opening balances and master data imported from the owner's records by the deterministic importer (ERP-013), with input guards (ERP-041) | Import report with batch reference and control totals | Founder | | |
| LP6 | Opening balances reconciled. Proposed tolerance: zero difference on the trial balance and on every control account against its detail; any other tolerance is agreed in writing before import | Reconciliation; statement 2 signed by accountant and owner | Accountant, Owner | | |
| LP7 | Accountant questions X1 to X5 (X6 where e-invoicing is live) are answered and applied | Written answers; ADR for X2 | Accountant, Founder | | |
| LP8 | Approvals follow the action-policy table: a person approves each posting, payment and permission change; policy fails closed | ERP-023 tests; approval test on this tenant | Founder, Owner | | |
| LP9 | Engine action outcomes reconcile (applied, failed, unknown) before any live handler is enabled (ERP-029) | Test result | Founder | | |
| LP10 | Every tax, payroll and document output in the sold scope was checked on this tenant's configuration with synthetic cases; anything not in scope is switched off and excluded in writing | Outputs; scope statement | Founder, Accountant | | |
| LP11 | Cut-over plan: date, the last entry in the old system, parallel check period, and the way back before the first live entry | Plan signed by the owner | Founder, Owner | | |
| LP12 | Support and incident process ready; paid terms agreed | Support contact, runbook, signed terms | Founder, Owner | | |
| LP13 | The pilot's money and capacity limits and a named person who can stop posting are recorded | Record | Founder | | |

### 2B Market rows

#### Saudi Arabia
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| SA-LP1 | If the tenant's ZATCA wave applies: tenant onboarded with its own identifiers, a passing sandbox run for the same code version, and the SA-release evidence recorded | E-invoicing Implementation Resolution, VERIFIED (unofficial English), 2026-12-10: https://zatca.gov.sa/en/E-Invoicing/Introduction/LawsAndRegulations/Documents/E-Invoicing%20Implementation%20Resolution_EN.pdf (cmp-001 K2). The wave date comes from the tenant's own ZATCA notification (K3) | Founder, Accountant, Owner | | |
| SA-LP2 | Tax invoices and records carry Arabic | VAT Implementing Regulations, VERIFIED (unofficial English), 2026-12-10, URL as SA-RD1 (cmp-001 K7) | Accountant | | |
| SA-LP3 | VAT rate and filing frequency set for the tenant (15%; monthly above SAR 40,000,000 of annual taxable supplies, otherwise quarterly unless monthly is requested) | VERIFIED, 2026-12-10: https://zatca.gov.sa/en/RulesRegulations/VAT/Pages/About-Vat.aspx and URL as SA-RD1 (cmp-001 K5) | Accountant | | |
| SA-LP4 | Retention set to at least six years from the end of the tax period, longer for capital assets | Art. 66(1), VERIFIED (unofficial English), 2026-12-10, URL as SA-RD1 (cmp-001 K9) | Accountant, Lawyer | | |
| SA-LP5 | Payroll, if in scope: social insurance rates and wage file format confirmed by a payroll accountant; otherwise excluded | Social insurance rates `UNVERIFIED`; wage file upload through Mudad partly verified, layout `UNVERIFIED` (cmp-001 K12, K13) | Accountant | | |

#### United Arab Emirates
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| AE-LP1 | E-invoicing position for this tenant recorded: in scope by the date for its revenue band with a provider appointed and tested, or outside (business-to-consumer only) | Ministerial Decision 244/2025 Art. 5: AED 50m or more live by 2027-01-01, below by 2027-07-01; VERIFIED 2026-12-10: https://mof.gov.ae/wp-content/uploads/2025/09/Ministerial-Decision-No.-244-of-2025-on-the-Implementation-of-the-Electronic-Invoicing-System.pdf ; later amendments to the lower band not checked (cmp-001 U1, U2; provider-appointment dates in [uae-einvoicing-provider-selection.md](uae-einvoicing-provider-selection.md)) | Founder, Accountant, Owner | | |
| AE-LP2 | VAT registration status and tax invoice particulars confirmed | Mandatory threshold AED 375,000 (unofficial English): https://tax.gov.ae/en/taxes/Vat/vat.topics/registration.for.vat.aspx ; particulars in Art. 59 of Cabinet Decision 52/2017, 2017 text: https://tax.gov.ae/-/media/Files/FTA/links/Legislation/VAT/03-Cabinet-Decision-52-of-2017.pdf ; 2026-12-10; rate and filing frequency confirmed by the accountant (cmp-001 U5, U6) | Accountant | | |
| AE-LP3 | Retention set per record type; 15 years for real estate records, other periods from the Tax Procedures Law | Real estate VERIFIED, general period `UNVERIFIED` (cmp-001 U16, source as AE-LP2) | Accountant, Lawyer | | |
| AE-LP4 | Payroll, if in scope: wage protection file and end-of-service calculation confirmed; otherwise excluded | VERIFIED 2026-12-10: https://u.ae/en/information-and-services/jobs/Sector-of-employment/employment-in-the-private-sector/payment-of-wages and https://u.ae/en/information-and-services/jobs/Sector-of-employment/employment-in-the-private-sector/end-of-service-benefits-for-employees-in-the-private-sector ; file layout `UNVERIFIED` (cmp-001 U10, U11) | Accountant | | |

#### Egypt
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| EG-LP1 | E-invoicing: tenant registered with the tax authority, holds its own signing certificate, and submissions passed in the pre-production environment; e-receipts too if it sells to consumers | VERIFIED 2026-11-18: https://sdk.invoicing.eta.gov.eg/start/ , https://sdk.invoicing.eta.gov.eg/signature-creation/ , https://sdk.invoicing.eta.gov.eg/faq/ ([egypt-research](egypt-research.md) 1.2 to 1.4). Phase duty and dates `UNVERIFIED` (1.5 to 1.7) | Founder, Owner | | |
| EG-LP2 | Whether we need an implementer licence to issue e-invoices for the tenant is answered | Tax Procedures Law 206/2020 Art. 35, VERIFIED (our reading of the Gazette scan), 2026-12-10: https://eta.gov.eg/sites/default/files/2024-03/law_no.206-2020.pdf ; licensing conditions unread ([cmp-019 Egypt and Qatar](cmp-019-egypt-qatar-ai-and-hosting-rules.md) EG11; Q-741) | Lawyer | | |
| EG-LP3 | Books kept electronically as required and retention at least five years | Art. 38, same source as EG-LP2; place of keeping not stated there, regulations unread (EG2, EG3) | Accountant, Lawyer | | |
| EG-LP4 | VAT and schedule tax codes and registration status confirmed for this tenant's goods and services | 14% standard rate and EGP 500,000 threshold are secondary, `UNVERIFIED`, 2026-11-18: https://taxsummaries.pwc.com/egypt/corporate/other-taxes (egypt-research 2.1 to 2.6) | Accountant | | |
| EG-LP5 | Payroll, if in scope: social insurance, income tax bands and labour rules confirmed; otherwise excluded | All `UNVERIFIED` (egypt-research section 4) | Accountant | | |

#### Qatar
| ID | Check | Source and confidence | Signs | Result | Reference, name, date |
|---|---|---|---|---|---|
| QA-LP1 | Electronic books conditions met: entries cannot be altered, originals and system documentation kept, auditor confirms system security, extracts every three months, authority access within Qatar, ten-year retention | Art. 36(3), VERIFIED (unofficial English), 2026-12-10, URL as QA-RD1 (QA2) | Accountant, Lawyer, Founder | | |
| QA-LP2 | Tax table matches the law on the day: no VAT entry unless enacted; corporate income tax and withholding treatment confirmed for the ownership of this tenant | Tax types listed by the authority (no VAT listed), VERIFIED 2026-11-18: https://www.gta.gov.qa/en ; rates secondary, `UNVERIFIED`: https://taxsummaries.pwc.com/qatar/corporate/taxes-on-corporate-income , https://taxsummaries.pwc.com/qatar/corporate/withholding-taxes ([qatar-research](qatar-research.md) Q1) | Accountant | | |
| QA-LP3 | E-invoicing law status checked again on the day | Draft approved by Cabinet 2026-05-06, not enacted as of the access date, `UNVERIFIED`, 2026-11-18: https://www.ey.com/en_gl/technical/tax-alerts/qatar-approves-draft-e-invoicing-law-and-implementing-regulations (qatar-research Q2) | Founder, Lawyer | | |
| QA-LP4 | Accounting framework (IFRS or IFRS for SMEs), Arabic statements and audit duty confirmed for this entity | `UNVERIFIED` (qatar-research Q5) | Accountant | | |
| QA-LP5 | Payroll, if in scope: wage protection file for the tenant's bank and gratuity rules confirmed; otherwise excluded | `UNVERIFIED` (qatar-research Q4) | Accountant | | |

## What an accountant must sign
| Item | Where |
|---|---|
| Pack treatment: chart, tax codes, rounding, filing periods, invoice content, payroll items in scope | Statement 1; A3; RD9 |
| Answers to X1 to X6 | LP7 |
| Company accounting settings for the tenant | LP4 |
| Opening balances and their tolerances | Statement 2; LP6 |
| Output checks on the tenant's configuration | LP10 |
| Market rows with Accountant in the Signs column | 2B |
| First period close and every re-sign trigger | A5, A6 |

## Open items
| ID | Open | Needed from |
|---|---|---|
| O1 | No accountant is named for `AE`, `EG` or `QA`, and none is engaged for this route in `SA` | Founder |
| O2 | No counsel is engaged, so every Lawyer row is open | Founder |
| O3 | Whether each market requires a particular licence, form or signature for the accountant's statements | Counsel or the accountant |
| O4 | The approved evidence store is named in other checklists but not yet defined here | Founders |
| O5 | The opening balance tolerance in LP6 is a proposal | Founders, then the accountant |
| O6 | Q-514 (a) against the Saudi review's statement on returns at original cost (X2) | Accountant, founders |
| O7 | Q-863 (`SA`), Q-889 (`QA`), Q-199, Q-741 and Q-742 (`EG`) | Counsel, ETA |
| O8 | Payroll rows depend on rates and file layouts that are not verified in any market but the `AE` items marked so | Payroll accountant |

## Phase 2 coverage
| Evidence | Text in short | Rows |
|---|---|---|
| E2-1 | Data handling, location and transfer route, access, owner, retention, incident path before real data | RD1 to RD8, RD11, market RD rows |
| E2-2 | Named accountant; manual sign-off route defined and used | Sign-off route, RD9, LP6, LP7 |
| E2-3 | Before live posting: production, tested backup and restore, export and exit | LP1 to LP3 |
| E2-4 | Opening balances reconciled within agreed tolerances; owner and accountant sign-off stored | LP5, LP6 |
| E2-5 | Support and incident process ready; paid terms agreed | LP12 |
| E2-6 | Applicable market requirements reviewed | RD10, market rows |
