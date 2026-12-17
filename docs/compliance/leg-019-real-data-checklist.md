# Real-data and live-posting checklist: research record

Status: AI draft, not legal advice; not counsel-reviewed
Owner: eldon
Plan ID: LEG-019
Related: [real-data-and-live-posting-checklists.md](real-data-and-live-posting-checklists.md) (the checklist itself), [../legal/leg-013-anonymised-reuse-clause.md](../legal/leg-013-anonymised-reuse-clause.md)

## What this is
The checklist for first real data and first live posting is [real-data-and-live-posting-checklists.md](real-data-and-live-posting-checklists.md) (rows RD, LP, the market rows and the sign-off route). This record maps each topic to those rows and adds the primary sources read on 2026-12-17 where a row had none. It changes no row. Where a row rests on no law, it says "our own rule".

Access date for every source: 2026-12-17. `UNVERIFIED` means the official text was not opened or the point is unsettled.

Short names for sources used more than once:
- **SA-PDPL**: Saudi Personal Data Protection Law (M/19, amended M/148), official text on a government mirror: https://misa.gov.sa/app/uploads/2025/08/PersonalDataProtectionLaw.pdf
- **EG-151**: Egypt Law 151/2020, unofficial English translation (the Arabic Gazette text governs): https://acc.com/sites/default/files/program-materials/upload/Data%20Protection%20Law%20-%20Egypt%20-%20EN%20-%20MBH.PDF
- **QA-13**: Qatar Law 13/2016, NCSA unofficial English translation (the Arabic Gazette text governs): https://ncsa.gov.qa/shared/document_library/94787172324409/33000/8821/1.0~735ebb9c-e29e-4acb-a7ed-96449884a20b?mimetype=application%2Fpdf&filename=Law+No.+%2813%29+of+2016+on+Protecting+Personal+Data+Privacy.pdf
- **AE-45**: UAE Federal Decree-Law 45/2021; official text https://uaelegislation.gov.ae/en/legislations/1972 refused the fetch, so every UAE article is `UNVERIFIED`. The overview https://u.ae/about-the-uae/digital-uae/data/data-protection-laws was opened (consent is the rule with exceptions; transfers controlled; breach reporting exists; no article numbers).

## Topic map

| Topic | Checklist rows | Sources added here |
|---|---|---|
| Consent and legal basis | RD1, RD2, RD4 | SA-PDPL Art. 5 (consent unless the law provides otherwise), Art. 6(2) (no consent needed to perform an agreement the person is party to or under another law), Art. 7 (consent not a condition of service unless directly related). EG-151 Art. 2 and 6 (consent, contract, legal obligation or legitimate interest); Art. 12 (sensitive data, which includes financial data, needs a licence and explicit written consent). QA-13 Art. 4 (consent or lawful purpose). AE-45 `UNVERIFIED` |
| Data location per market | RD3, RD4, SA-RD1, AE-RD1, EG-RD1, QA-RD1 | SA-PDPL Art. 29 (transfer abroad only for listed purposes, with protection and minimum-data conditions; no blanket localisation for personal data), Art. 13(4) (tell people when data goes abroad). EG-151 Art. 14 to 16 (abroad only with equal protection and a licence or permit; consent exceptions). Books in Saudi Arabia and Qatar: rows SA-RD1 and QA-RD1 keep their existing sources. Saudi Transfer Regulation: `UNVERIFIED` |
| Controller and processor terms | RD1 | SA-PDPL Art. 8 (controller picks processors that give guarantees, monitors them, stays liable) and Art. 1(19). Contract content in the Implementing Regulations Art. 17: `UNVERIFIED`. EG-151 Art. 5(1) (written instructions), 5(4) (delete or return at the end), 5(9) and 5(10) (records, inspection), 5(11) (processor licence), 5(12) (representative in Egypt if abroad). QA-13 Art. 11 and 12 (processor follows instructions). AE-45 Art. 8: `UNVERIFIED` |
| Retention and deletion | RD6, SA-LP4, AE-LP3, EG-LP3, QA-LP1 | SA-PDPL Art. 11(4) and 18 (destroy when no longer needed or keep without identifiers; keep where a law sets a period). EG-151 Art. 3(4), 4(7), 5(4). QA-13 Art. 10. Tax-record periods stay as in the market LP rows |
| Access control and security | RD5, RD11 | SA-PDPL Art. 19 (organisational, administrative and technical measures). EG-151 Art. 4(6), 5(7). Role design, just-in-time support access and no shared credentials: our own rule |
| Breach path | RD7 | SA-PDPL Art. 20 (notify the authority on knowing; notify people if harm is likely); the 72-hour period in Implementing Regulations Art. 24: `UNVERIFIED`. EG-151 Art. 7 (controller and processor notify the Centre within 72 hours; people within 3 days after). QA-13 and AE-45 deadlines: `UNVERIFIED` |
| Backups and restore | LP2 | Our own rule. Backups follow the location rule of the data they hold (SA-RD1 note, our reading) |
| E-invoice sandbox and production | SA-LP0, SA-LP1, AE-LP1, EG-LP1, QA-LP3 | **SA**: ZATCA Fatoora Portal User Manual pp.3 to 5 (Fatoora portal for onboarding and CSID, a separate simulation portal, different credentials from the Developer Portal): https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/Fatoora_Portal_User_Manual_English.pdf ; the order compliance CSID, compliance checks, production CSID is `UNVERIFIED` (manual dated 2022 to 2023, recheck the live portal). **EG**: separate pre-production and production hosts for registration, invoicing, API and identity; pre-production certificates are trusted only on test machines: https://sdk.invoicing.eta.gov.eg/faq/ . **AE**: Ministerial Decision 244/2025 Art. 5 (AED 50m or more: provider by the deadline, live 2027-01-01; below: live 2027-07-01; business-to-consumer excluded for now): https://mof.gov.ae/wp-content/uploads/2025/09/Ministerial-Decision-No.-244-of-2025-on-the-Implementation-of-the-Electronic-Invoicing-System.pdf ; first-phase provider deadline moved to 2026-10-30, go-live unchanged: https://mof.gov.ae/en/news/ministry-of-finance-announces-targeted-amendments-to-einvoicing-system-decisions/ ; the amending texts (Resolution 66/2026 and others listed at https://mof.gov.ae/einvoicing) not opened, `UNVERIFIED`. **QA**: draft law approved by Cabinet 2026-05-06, secondary only, not in force as far as seen, `UNVERIFIED`. A real tenant never submits from a sandbox or pre-production identity: our own rule (RD8) |
| Rollback | LP11, LP13 | Our own rule (cut-over plan with the way back; a named person who can stop posting) |
| Who signs | Roles table, A1 to A6, Checkpoint decisions | Our own rule. Whether a market requires a licence or form for the accountant's statement stays open (O3) |

## What this adds to the open items
Nothing new for the founders to decide. The checklist's O1 to O11 stand. Sources still to read in a browser: AE-45 articles, the Saudi Implementing Regulations (Arts. 17 and 24) and Transfer Regulation, the Egypt Executive Regulations, the Arabic text of QA-13, and the current ZATCA onboarding steps. Counsel review of every Lawyer row (O2) before real customer data stays tracked by the founder outside the plan.
