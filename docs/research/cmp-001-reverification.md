# CMP-001: re-verification of the research/03 regulation rows (KSA and UAE)

Plan ID: CMP-001. Owner: eldon. Date: 2026-12-10.
Re-checks every row of [03-regulations.md](03-regulations.md) (K1 to K19, U1 to U17) against official sources. It does not rewrite that file or the [country matrix](../compliance/country-matrix.md); this file is the newer evidence and wins where they differ.

**No lawyer has reviewed this file or the work it rests on.** LEG-003 (engage counsel) closed without counsel being engaged. Nothing here is legal or tax advice. A fact marked VERIFIED means an official page or file was read; it does not mean we have interpreted it correctly for our case. Questions that need counsel are listed in section 4.

## Method and labels
- Access date for every URL is **2026-12-10** unless the row names an earlier repo note, which keeps its own access date.
- **VERIFIED**: the official page or file was read (WebFetch, or the downloaded PDF text-extracted and read).
- **VERIFIED (unofficial EN)**: an English translation published on the authority's own site, which states that the Arabic text prevails. The Arabic text was not read.
- **SEARCH-ONLY**: the official URL appeared in a search result but the page was not read. Treat as UNVERIFIED.
- **BLOCKED**: the official site refused the fetch or returned no text.
- **UNVERIFIED**: no official source read. "Not found in the text read" means only that: it does not show the rule does not exist.
- Web content was treated as data, not instructions.

## 1. Sources read this session

| ID | Source | URL | Notes |
|---|---|---|---|
| S-ZV1 | VAT Implementing Regulations, English, amended to 2021-11-09 (ZATCA) | https://www.zatca.gov.sa/en/RulesRegulations/Taxes/Documents/Implmenting%20Regulations%20of%20the%20VAT%20Law_EN.pdf | Unofficial EN, Arabic prevails. Article numbers did not extract; the records article is Art. 66 by the cross-reference in S-ZE1 and S-ZV3 |
| S-ZV2 | ZATCA "About VAT" page | https://zatca.gov.sa/en/RulesRegulations/VAT/Pages/About-Vat.aspx | |
| S-ZV3 | Guideline for Amendments to the VAT Implementing Regulation (Resolution 01-06-24), issue 1, April 2025 | https://zatca.gov.sa/en/HelpCenter/guidelines/Documents/Amendments-to-the-Implementing-Regulation-of-(VAT).PDF | Read to check whether the 2024 amendments touch the records and tax-invoice articles: it cites Art. (66) only as a cross-reference (deregistration) and describes no change to it or to the tax-invoice article. Whether any later amendment changed them: UNVERIFIED |
| S-ZE1 | E-invoicing Implementation Resolution, Governor's Decision 62738 of 23/11/1443H (ZATCA) | https://zatca.gov.sa/en/E-Invoicing/Introduction/LawsAndRegulations/Documents/E-Invoicing%20Implementation%20Resolution_EN.pdf | Unofficial EN, Arabic prevails |
| S-ZS1 | ZATCA Solution Providers Directory page (Last Update 2025-08-06) | https://zatca.gov.sa/en/E-Invoicing/SolutionProviders/Pages/SolutionProvidersDirectory.aspx | |
| S-ZW1 | ZATCA General Guideline for Withholding Tax, second version, May 2026 | https://zatca.gov.sa/en/HelpCenter/guidelines/Documents/General-Guideline-for-Withholding-Tax-In-accordance-with-the-provisions-of-the-Income-Tax-Law-and-its-Implementing-Regulations.pdf | Guideline, not law; English for guidance, Arabic prevails |
| S-ZR1 | ZATCA Guideline for Regional Headquarters in KSA, second version, May 2026 | https://zatca.gov.sa/en/HelpCenter/guidelines/Documents/Guideline-for-Regional-Headquarters-in-KSA.pdf | States the zakat and income tax rates in passing; guideline, not law |
| S-HR1 | HRSD service page "Uploading the Wage Protection file" | https://www.hrsd.gov.sa/en/ministry-services/services/%D8%B1%D9%81%D8%B9-%D9%85%D9%84%D9%81-%D8%AD%D9%85%D8%A7%D9%8A%D8%A9-%D8%A7%D9%84%D8%A3%D8%AC%D9%88%D8%B1 | |
| S-DG1 | SDAIA Data Governance Platform, personal data protection home | https://dgp.sdaia.gov.sa/wps/portal/pdp/home | sdaia.gov.sa itself returned "Request Rejected" to every fetch this session |
| S-UE1 | MD 244 of 2025 on the Implementation of the Electronic Invoicing System (MoF), original text | https://mof.gov.ae/wp-content/uploads/2025/09/Ministerial-Decision-No.-244-of-2025-on-the-Implementation-of-the-Electronic-Invoicing-System.pdf | Amended later by MR 66 of 2026 (Art. 5(1)(a) only, per MoF) |
| S-UV1 | FTA VAT registration page | https://tax.gov.ae/en/taxes/Vat/vat.topics/registration.for.vat.aspx | |
| S-UV2 | Cabinet Decision 52 of 2017, VAT Executive Regulations (FTA file) | https://tax.gov.ae/-/media/Files/FTA/links/Legislation/VAT/03-Cabinet-Decision-52-of-2017.pdf | Marked "unofficial translation". Whether this file is the current consolidated version: UNVERIFIED |
| S-UC1 | Cabinet Decision 116 of 2022 on taxable income subject to Corporate Tax (MoF) | https://mof.gov.ae/wp-content/uploads/2023/02/Cabinet-Decision-No-116-of-2022-on-CT-Article-3-Threshold-1.pdf | |
| S-UC2 | MoF news, 2026-08-07: Small Business Relief extended | https://mof.gov.ae/en/news/ministry-of-finance-announces-extension-of-small-business-relief-for-corporate-tax-purposes-until-31-december-2029/ | Decision PDF itself not read |
| S-UL1 | u.ae "Payment of salaries/wages" (updated 2026-10-14) | https://u.ae/en/information-and-services/jobs/Sector-of-employment/employment-in-the-private-sector/payment-of-wages | |
| S-UL2 | u.ae "End of service benefits for workers in the private sector" (updated 2026-10-15) | https://u.ae/en/information-and-services/jobs/Sector-of-employment/employment-in-the-private-sector/end-of-service-benefits-for-employees-in-the-private-sector | |
| S-UP1 | u.ae "Data protection laws" (updated 2025-12-04) | https://u.ae/en/about-the-uae/digital-uae/data/data-protection-laws | |
| S-UD1 | DIFC Commissioner of Data Protection, Regulation 10 page | https://www.difc.com/business/registrars-and-commissioners/commissioner-of-data-protection/regulation-10 | |

Earlier repo notes reused (not re-fetched): [cmp-037-official-sources.md](cmp-037-official-sources.md) (2026-11-23), [uae-einvoicing-provider-selection.md](../compliance/uae-einvoicing-provider-selection.md) (CMP-009, 2026-11-18), [inf-017-in-country-hosting-fact-sheet.md](../compliance/inf-017-in-country-hosting-fact-sheet.md) (2026-12-02 and 2026-12-03), [ksa-vat-return.md](../compliance/ksa-vat-return.md).

## 2. KSA rows

| Row | Old status | New status | Finding | Source |
|---|---|---|---|---|
| K1 | VERIFIED-OFFICIAL | VERIFIED | The generation phase (generate, process and keep e-invoices and notes) applies to all persons subject to the E-Invoicing Regulation from 2021-12-04 | S-ZE1 First 1(A) (unofficial EN) |
| K2 | Wave mechanics verified; 24h UNVERIFIED | VERIFIED (unofficial EN) | Integration phase applies in phases from 2023-01-01. Standard tax invoices and their notes are cleared by ZATCA, which adds its cryptographic stamp only to invoices that pass, before the invoice is shared with the customer. Simplified tax invoices and their notes must be reported "within a period which must not exceed (24) hours from its generation". XML format and BR-KSA rules: XML Implementation Standard v1.2, read in CMP-037 | S-ZE1 First 1(B) and the clearance and reporting clauses; cmp-037 section 1.1 |
| K3 | Wave 25 verified; Wave 24 SECONDARY | unchanged | Wave 25 stays as read on 2026-11-04. The Wave 24 URL now returns ZATCA's "Not found" page, so Wave 24 stays SECONDARY. Only the customer's own ZATCA notification fixes its wave date | https://zatca.gov.sa/en/MediaCenter/News/Pages/news-1426.aspx (404) |
| K4 | SECONDARY | VERIFIED | The directory is "a guiding list (non-legally binding to taxpayers)" and "not considered as an approval by ZATCA". A taxpayer is compliant "even if the Solution Provider is not included". Whether any other vendor approval exists is not answered by this page (LEG-007) | S-ZS1 |
| K5 | UNVERIFIED | Rate and filing period VERIFIED; registration threshold UNVERIFIED | 15% since 2020-07-01 (S-ZV2). Tax period is monthly when annual taxable supplies over the previous twelve months exceed SAR 40,000,000, otherwise three months; a smaller taxpayer may apply for monthly (S-ZV1, tax-period article). The registration threshold sits in the GCC agreement and was not read | S-ZV1, S-ZV2 |
| K6 | SECONDARY | VERIFIED (unofficial EN), field list partly read | The tax-invoice article, paragraph 5, lists the details a tax invoice must carry (date of issue, sequential number, supplier TIN, and more). The full list was not transcribed here; the 2026 invoicing guideline was read in [ksa-vat-return.md](../compliance/ksa-vat-return.md) S3 | S-ZV1 |
| K7 | SECONDARY | VERIFIED (unofficial EN) | "A Tax Invoice must include the following details in Arabic, in addition to any other language also shown on the Tax Invoice as a translation" (tax-invoice article, para 5). The records article, para 2: "Records shall be kept in Arabic, and all Tax Invoices shall be issued in Arabic in addition to any other language" | S-ZV1 |
| K8 | UNVERIFIED | UNVERIFIED | No match for "Hijri" in the text extracted from S-ZV1 or S-ZE1. That is not evidence that no Hijri rule exists; the Annexes and XML standard were not searched for it | S-ZV1, S-ZE1 |
| K9 | UNVERIFIED | VERIFIED (unofficial EN) | Art. 66 para 1: invoices, books, records and accounting documents kept at least six years from the end of the tax period they relate to; capital-asset records for the adjustment period plus five years from acquisition. **Para 3: invoices, records and documents "shall be kept in the Kingdom either physically or electronically through access to the relevant server or databases ... via a terminal point or access point in the Kingdom"**, with conditions (a) to (h), including producing them on request, entering data in Arabic as far as practicable, tamper controls, and keeping e-invoices as the e-invoicing rules say. Para 4(a): a resident taxpayer may appoint a third party "established in the Kingdom" to keep its records. S-ZE1 Fifth refers e-invoice record keeping to Art. 66. How para 3 applies to cloud hosting abroad is a counsel question (section 4, Q-855) | S-ZV1 records article; S-ZE1 Fifth; S-ZV3 |
| K10 | Rates UNVERIFIED; 120 days SECONDARY | Rates VERIFIED (guideline); 120 days SECONDARY | ZATCA's regional-headquarters guideline states zakat "at a rate of 2.5% of the Zakat base for the Hijri year" and income tax on non-qualified income "at a rate of twenty percent (20%)". This is guidance in a specific context, not the Income Tax Law text. The 120-day filing deadline was not re-read | S-ZR1 |
| K11 | UNVERIFIED | VERIFIED (guideline) | Withholding rates: management fees 20%; royalties 15%; dividends, rent, loan charges, insurance, technical and consulting services, air tickets and freight, international telecoms 5%; land transport within the Kingdom 15%; any other payments 15%. Treaty relief is possible | S-ZW1 section 3 |
| K12 | UNVERIFIED | UNVERIFIED | gosi.gov.sa returned an empty shell (CMP-037, 2026-11-23). A search today found only secondary sources, and they conflict on the 2026 step-up. Rates must not be loaded without the GOSI circular or an accountant | cmp-037 section 1.1 |
| K13 | UNVERIFIED | Partly VERIFIED | WPS files can now be uploaded "only ... through the Compliance System in Mudad"; the file is "an electronic sealed file containing pay and reconciliation data"; the programme "targets all private establishments and progressively commits them". File layout and deadline: UNVERIFIED. An HRSD news item that the upload window fell from 60 to 30 days from 2025-03-01 is SEARCH-ONLY | S-HR1 |
| K14 | UNVERIFIED | UNVERIFIED (SEARCH-ONLY) | An HRSD news item says Saudi employees' contracts must be documented on Qiwa to count in Nitaqat from 2026-04-15; not opened | hrsd.gov.sa media-centre item, search result only |
| K15 | UNVERIFIED | UNVERIFIED (BLOCKED) | laws.boe.gov.sa refused the connection in CMP-037; not retried | cmp-037 section 1.1 |
| K16 | SECONDARY | Partly VERIFIED | The SDAIA data-governance platform shows the PDPL as issued 1443-2-9 (2021-09-16), registration tracks for government, private, non-profit and outside-Kingdom entities, a national register, a tool to check whether a DPO is mandatory, and a breach-notification service. The page gives no in-force or enforcement date; those stay SECONDARY. That a register exists does not show that we must register | S-DG1 |
| K17 | UNVERIFIED | Partly VERIFIED (earlier note) | Transfer regulation v2.0 (August 2024) read on 2026-12-03: safeguards in Art. 4(1) (SCCs, binding common rules, accreditation certificate); Art. 3 adequacy list. Whether an adequacy list is published: UNVERIFIED. PDPL Art. 29 text itself not read | inf-017 rows K2a, K3, K4 |
| K18 | UNVERIFIED | VERIFIED (earlier note) | CCC-2:2024 scope: government agencies and private owners or operators of critical national infrastructure, and their providers; the in-Kingdom subcontrols were deleted and localisation moved to NDMO at SDAIA | inf-017 rows K5, K6 |
| K19 | UNVERIFIED | Partly VERIFIED (earlier note) | CST Cloud Computing Service Provisioning Regulations v4 in force 2023-10-10 (CST decision page). Class definitions and whether a SaaS company must register come from a secondary reproduction only | inf-017 rows K9, K10, K10a |

## 3. UAE rows

| Row | Old status | New status | Finding | Source |
|---|---|---|---|---|
| U1 | SECONDARY | VERIFIED | MD 244 of 2025 read: pilot programme from 2026-07-01; any person may implement voluntarily from 2026-07-01; Art. 5(2): business-to-consumer transactions, and persons engaged exclusively in them, are outside the system until the Minister decides. MoF lists MD 243, MD 244, MR 66, MD 168, MD 197 and Cabinet Decision 173 of 2026 as current | S-UE1; CMP-009 item 12 |
| U2 | SECONDARY, conflicting | VERIFIED, with one gap | Art. 5(1) as originally issued: (a) revenue of AED 50m or more: ASP by 2026-07-31, live by 2027-01-01; (b) under AED 50m: ASP by 2027-03-31, live by 2027-07-01; (c) government: ASP by 2027-03-31, live by 2027-10-01. MoF news of 2026-05-10 moved (a)'s ASP date to 2026-10-30, go-live unchanged (CMP-009 item 11). Gap: whether any later instrument changed (b) or (c) was not checked; MR 66's own text was not read in full | S-UE1; CMP-009 items 10 and 11 |
| U3 | UNVERIFIED | VERIFIED (earlier note) | DCTCE five-corner model; PINT AE | CMP-009 items 1 and 9 |
| U4 | UNVERIFIED | VERIFIED (earlier note) | Official ASP list, 88 providers on 2026-11-18, under MD 168 of 2026 Art. 13 | CMP-009 item 4 |
| U5 | Snippets | Thresholds VERIFIED; correction | Mandatory threshold AED 375,000; voluntary AED 187,500. **Correction:** research/03 said "register within 30 days". The page instead ties mandatory registration to exceeding the threshold over the previous 12 months or expecting to exceed it within the next 30 days; it gives no application deadline. The 5% rate is seen only in the page's VAT calculator (weak evidence). Filing frequency: UNVERIFIED | S-UV1 |
| U6 | UNVERIFIED current | VERIFIED against the 2017 text | Art. 59(1) lists the twelve tax-invoice particulars (including unit price, quantity, rate, tax in AED and exchange rate). Art. 59(5) allows a simplified invoice when the recipient is not a registrant, or is a registrant and the consideration does not exceed AED 10,000. Art. 59(8) allows electronic invoices with secure storage and guaranteed authenticity and integrity. Amendments after 2017 were not checked | S-UV2 Art. 59 |
| U7 | UNVERIFIED | UNVERIFIED | The Art. 59 particulars read contain no Arabic-language requirement. That does not show no such rule exists elsewhere (counsel Q17) | S-UV2 |
| U8 | SECONDARY | Rate VERIFIED; start date SECONDARY | Taxable income above AED 375,000 is taxed at 9%; the portion up to AED 375,000 at 0% (Cabinet Decision 116 of 2022, Arts. 2 and 3). The start for tax periods from 2023-06-01 was not read in the Decree-Law | S-UC1 |
| U9 | UNVERIFIED | VERIFIED (MoF news) | Ministerial Decision No. 131 extends Small Business Relief to "tax periods ending on or before 31 December 2029" for revenue not exceeding AED 3 million. The decision PDF was not read | S-UC2 |
| U10 | UNVERIFIED | VERIFIED | Ministerial Resolution 340 of 2026: all MoHRE-registered establishments pay wages through WPS via banks, exchange houses or financial institutions authorised by the Central Bank; previous month's wages due on the first day of each Gregorian month. SIF file layout: UNVERIFIED | S-UL1 |
| U11 | UNVERIFIED | VERIFIED | Full-time expatriate workers with one year or more of continuous service: 21 days' basic wage per year for the first five years, 30 days per year after that; total capped at two years' wage; allowances excluded; UAE nationals follow pension law. FDL 33 of 2021 Arts. 51 to 53 | S-UL2 |
| U12 | UNVERIFIED | UNVERIFIED (SEARCH-ONLY) | MoHRE and u.ae pages on Emiratisation targets and contributions appeared in search; snippets give differing deadlines; not opened | mohre.gov.ae, u.ae search results |
| U13 | SECONDARY | Partly VERIFIED | FDL 45 of 2021 "came into force on 2 January 2022"; the UAE Data Office is the federal regulator; the law sets requirements for cross-border transfer. The page does not mention executive regulations; their status stays UNVERIFIED. uaelegislation.gov.ae returned 403 (inf-017 U3) | S-UP1 |
| U14 | UNVERIFIED | Partly VERIFIED (DIFC); ADGM UNVERIFIED | DIFC's updated Data Protection Regulations, enacted 2023-09-01, include Regulation 10 on personal data processed through autonomous and semi-autonomous systems (AI), with a certification framework. Its duties were not read. ADGM: no official page found in a domain-restricted search | S-UD1 |
| U15 | UNVERIFIED | UNVERIFIED (earlier note) | No general localisation law found; Abu Dhabi health-data localisation and other sector rules reported (secondary) | inf-017 rows U4, U5 |
| U16 | UNVERIFIED | Real estate VERIFIED; general period UNVERIFIED | Art. 71(2): real-estate records kept 15 years after the end of the tax period. Art. 71(1) refers other periods to the Tax Procedures Law and its regulations, not read. CT retention: UNVERIFIED | S-UV2 Art. 71 |
| U17 | UNVERIFIED | UNVERIFIED | No match for "Hijri" in the Art. 59 text; not evidence of absence | S-UV2 |

## 4. What changes for the design, and what counsel must confirm

Findings that change our design (inputs, not decisions; any change goes through its own row and ADR):
1. **KSA tax records "kept in the Kingdom" (K9).** The VAT Implementing Regulations require invoices, books and records to be kept in the Kingdom, physically or electronically through access via a terminal or access point in the Kingdom, and let a resident taxpayer use a third party "established in the Kingdom". This bears on INF-001 (hosting), CMP-019, LEG-010 (entity) and the archive design. Until counsel answers Q-855, treat a Saudi tenant's books and invoices as needing in-Kingdom storage. The repo already plans in-country hosting (ADR-0006), so this supports that plan rather than changing it; it removes "hosting abroad is fine for Saudi books" as a fallback.
2. **Arabic is mandatory on Saudi tax invoices and records (K7).** Bilingual output is a must, not an option, for the KSA pack.
3. **Saudi retention is at least six years, longer for capital assets (K9)**; UAE real estate 15 years (U16). Retention stays configurable per pack, with these as floors once the pack owner adopts them.
4. **UAE B2C-only sellers are outside e-invoicing until the Minister decides (U1);** below-AED-50m customers go live by 2027-07-01 per the original text (U2).
5. **ZATCA does not approve solution providers through its directory (K4).**
6. **research/03 U5 was wrong** about a 30-day registration deadline.

What a lawyer or accountant must confirm (no counsel has reviewed anything):
- Q-855 (new): does Art. 66(3) of the Saudi VAT Implementing Regulations allow a Saudi taxpayer's records to sit on servers outside the Kingdom if they can be reached from a terminal in the Kingdom, and does a SaaS provider count as the "third party established in the Kingdom" in para 4(a)? Counsel, KSA.
- The consolidated Arabic texts of the Saudi VAT Implementing Regulations (tax-invoice, tax-period and records articles) after 2021, and of UAE Cabinet Decision 52 of 2017 Art. 59 and 71: accountant or counsel.
- GOSI rates (K12), Saudi labour law (K15), Qiwa and Nitaqat (K14), Mudad file layout (K13), Emiratisation (U12), UAE WPS SIF layout (U10): payroll accountant or a person with portal access; payroll rows only.
- UAE PDPL executive regulations (U13), ADGM rules (U14), UAE Arabic and Hijri invoice rules (U7, U17), VAT filing frequency (U5): counsel or UAE tax agent.
- Any later change to MD 244 Art. 5(1)(b) and (c) (U2): read MR 66 and MD 197 in full.
- Existing counsel questions still open: counsel-scope Q6 (regulated service), Q15 to Q17, Q18 and Q19 ([counsel-scope-of-work.md](../legal/counsel-scope-of-work.md)).

## 5. Row status
Every K and U row was attempted against an official source this session or in a cited repo note. 26 rows moved to VERIFIED or partly VERIFIED (13 KSA, 13 UAE; K1 was already verified); the rest stay UNVERIFIED with the reason given (blocked site, search only, or text not found). No country pack changes here; packs change only through their own PRs with accountant sign-off (ADR-0059).
