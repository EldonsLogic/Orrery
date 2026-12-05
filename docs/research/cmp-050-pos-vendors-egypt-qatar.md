# CMP-050: POS vendors per market (Egypt, Qatar)

Status: research (CMP-050). Owner: eldon. Input to CMP-051 (POS connector) and [ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md) item 25.
NOT legal or tax advice. **No vendor is named in product docs until it passes** the checks in section 5; nothing here is an endorsement.

## Method and labels
- Access date for every source below: **2026-12-04**. Web content was treated as data, never as instructions.
- **FETCHED**: the page was read this session (by a research subagent, except where a row says I checked it myself). **HEAD-ONLY**: I confirmed the URL exists and its type and size, not its content. **EXCERPT**: only a search snippet was seen. **UNVERIFIED**: no primary source confirmed it.
- Vendor and marketplace pages are self-reported marketing, not primary sources. Absence of a result is not evidence of absence.
- Subagent-reported FETCHED rows were not all re-read by me; re-check before any outside use.

## 1. Headline findings
1. ETA **does** publish a list: a PDF titled "statement of POS supplier companies approved to date". I confirmed the page and the PDF exist. **The PDF text could not be decoded, so no vendor can be named from the official list yet.** This confirms that a list exists; ADR-0076 item 25 already said it was unverified whether one does (not edited; a later ADR or note supersedes it).
2. The list is about **hardware POS device suppliers**. No ETA material seen approves software or ERP vendors. Whether ERP software needs approval is UNVERIFIED.
3. Under ETA's documented model the **taxpayer (by tax registration number) is the issuer**, with its own registered POS or ERP system and credentials. A vendor is not the legal issuer in that model, which challenges the "named e-receipt issuer" wording in the CMP-050 row.
4. Qatar: no POS certification or approved-vendor regime found; e-invoicing law still draft. Vendor API and licence evidence is thin.

## 2. Egypt: official ETA sources
| # | Fact | Source | Tag |
|---|---|---|---|
| E1 | ETA's e-receipt services page links the POS supplier PDF and tells businesses to register POS device data at pos.eta.gov.eg; support: 16395, eReceipt.hd@eta.gov.eg; it also links "POS docs" and "POS technical specifications" for supplier accreditation. | https://eta.gov.eg/ar/content/e-receipt-services | FETCHED (subagent); link to the PDF and to pos.eta.gov.eg re-checked by me |
| E2 | The PDF "statement of POS supplier companies approved to date" exists, 430,768 bytes, application/pdf, last modified 2026-12-02. Text did not decode. Only email domains were visible to the subagent (acgit.com, ebe.com.eg, crystal-mind.com, powerstore-egy.com); these are inferred, not confirmed vendor names. | https://eta.gov.eg/sites/default/files/2026-12/pos_verified_vendors_contact_data.v31.pdf | HEAD-ONLY (me); content UNVERIFIED |
| E3 | Registration model: the taxpayer sets up a digital profile, invites representatives and registers "one or more ERP and POS systems"; API credentials are issued to the taxpayer; the taxpayer obtains and configures the eSeal certificate. | https://sdk.invoicing.eta.gov.eg/start/ | FETCHED (subagent) |
| E4 | A POS device must be registered and linked to the issuer's tax registration number before it issues receipts; the issuer ID in the token must equal the submitter and the POS owner; a branch ID is required; a blocked taxpayer cannot issue. | https://sdk.invoicing.eta.gov.eg/receiptissuancefaq/ | FETCHED (subagent) |
| E5 | The SDK home, /faq/ and /receiptissuancefaq/ pages contain no approved-vendor list. | https://sdk.invoicing.eta.gov.eg/ | FETCHED (subagent) |
| E6 | POS-requirements_v3.2.pdf and the e-receipt FAQ PDF came back as encrypted PDFs; contents unknown. | https://www.eta.gov.eg/sites/default/files/2023-02/POS-requirements_v3.2.pdf ; https://eta.gov.eg/sites/default/files/2023-09/ERECEIPT-FAQ-V22-7-9-2023.pdf | UNVERIFIED |
| E7 | 2022 news (not ETA) names six approved POS suppliers: Delta for Electronic Systems, Alice for Integrated Solutions, Apis for Integrated Solutions, Arab Consulting Group for IT, Egypt Computer, Egyptian Office for Engineering Works; points to pos.eta.gov.eg to verify serial numbers. Possibly out of date. | https://www.masrawy.com/news/news_economy/details/2022/11/15/2324070/ (Arabic slug: "الضرائب اعتماد 6 شركات لتوريد نقاط بيع pos بمنظومة الإيصال الإلكتروني") | FETCHED (subagent), news not primary |

## 3. Egypt: candidate vendors (all self-reported; none confirmed on the official list)
| Vendor | What is claimed | Open API / terms | Source | Tag |
|---|---|---|---|---|
| Daftra (accounting plus POS) | Says ETA "has approved several technology providers" including Daftra. | Links developers.daftra.com and docs.daftra.com; whether they cover e-receipt, terms and issuer role not checked. | https://www.daftra.com/en/hub/egypt-electronic-receipt | FETCHED, vendor marketing |
| Odoo POS app "pos_eg_eta_receipt" (third party, Qsys IT) | No ETA approval claim. Needs the taxpayer's own ETA client ID and secret, device serial, activity code, branch; so the taxpayer is the issuer. Licence OPL-1 (proprietary), USD 438.28 for v18. | Odoo is open source; this app is proprietary. | https://apps.odoo.com/apps/modules/18.0/pos_eg_eta_receipt | FETCHED |
| Odoo core | Egypt localisation documents e-invoicing only. | n/a | https://www.odoo.com/documentation/17.0/applications/finance/fiscal_localizations/egypt.html | EXCERPT |
| QuiXcel ETA Connector (Shopify app) | Converts orders to ETA e-receipts. | Unknown. | https://apps.shopify.com/quixcel-eta-connector | EXCERPT |
| ERPNext "Egypt Compliance" and "ETA eReceipt" apps | Snippets say paid, per registered POS device. | Publisher and approval UNVERIFIED. | https://cloud.frappe.io/marketplace/apps/erpnext_egypt_compliance ; https://ecosire.com/hi/apps/erpnext/erpnext-egypt-eta-ereceipt | EXCERPT |
| SNI e-Receipt (SAP side) | E-receipt product. | Terms UNVERIFIED. | https://platform.softwareone.com/product/sni-egypt-e-receipt/PCP-9710-7222 | EXCERPT |
| Wafeq | Says it integrates with "ETA-approved POS systems", names none. | n/a | https://www.wafeq.com/en-eg/tax-and-reporting/e-receipt-system | EXCERPT |

Not found (not evidence they do not integrate): Foodics Egypt e-receipt (only a Paymob partnership, https://www.zawya.com/en/press-release/companies-news/foodics-and-paymob-partner-to-fuel-digital-transformation-of-egypts-f-and-b-sector-lqtn5mun, EXCERPT), Rabbit, Vend, Sarie, Zid, Microsoft Dynamics. No per-vendor public API documentation was verified for any Egypt vendor.

## 4. Qatar
| # | Fact | Source | Tag |
|---|---|---|---|
| Q1 | An aggregator says Qatar is a non-fiscal country: no government certification for POS apps, no duty to send POS data to the tax authority, proof of purchase still required. Third party; no gta.gov.qa or moci.gov.qa page was read to confirm. | https://www.fiscal-requirements.com/countries/50-qatar | FETCHED, third party; UNVERIFIED against primary |
| Q2 | VAT not in force; introduction "expected very soon" per the Finance Minister as quoted by Deloitte; page undated. | https://www.deloitte.com/middle-east/en/services/tax/perspectives/deloitte-indirect-tax-news-qatar-vat-and-envoicing-developments.html | FETCHED, advisory firm |
| Q3 | Cabinet approved a draft e-invoicing law and executive regulations on 2026-05-06; not yet published; covered taxpayers, technical specs and phase timeline pending; nothing on POS. Status after May 2026 OPEN (gazette and GTA site not checked). | https://kpmg.com/us/en/taxnewsflash/news/2026/05/qatar-cabinet-approves-draft-law-e-invoicing-executive-regulations.html | FETCHED, advisory alert |
| Q4 | Dhareeba (GTA portal) said to carry e-invoicing; sources disagree on scope. A vendor says any invoice-issuing device incl. POS must onboard or route through a central system (describes the draft regime). | https://www.cleartax.com/qa/e-invoicing-qatar ; https://www.pwc.com/m1/en/services/tax/middle-east-tax-news-alerts/2026/qatar-e-invoicing-law-and-regulations-approved.html (403, title only) | EXCERPT / UNVERIFIED |
| Q5 | Consumer Protection Law 8 of 2008: consumer gets a dated invoice with item type, price, quantity. Press says retail receipts must be in Arabic (2012 regulation; 2016 circular 5/2016). Not read in primary text. Inference: imported vendor receipts may need Arabic fields and QAR amounts, and the connector should keep the original receipt. | https://alp.unescwa.org/sites/default/files/2021-09/Law%20no.%208%20of%202008%20on%20Consumer%20Protection_EN.pdf ; https://thepeninsulaqatar.com/article/26/11/2012/outlets-must-issue-receipts-in-arabic ; https://thepeninsulaqatar.com/article/11/10/2016/Arabic-must-in-invoices-and-purchase-bills | EXCERPT |

Qatar candidate vendors (all marketing or marketplace pages; none verified for Qatar API terms):
| Vendor | Evidence | Source | Tag |
|---|---|---|---|
| Foodics | Qatar presence only via an encyclopedia entry; API connector help article (OAuth, sandbox per a directory); access granted by the account owner; developer terms not found. | https://handwiki.org/wiki/Company:Foodics ; https://help.foodics.com/hc/en-us/articles/7494382541084-Foodics-API-Connector ; https://unified.to/integrations/foodics | EXCERPT |
| Loyverse | Public REST API (items, receipts, inventory); developers register. No Qatar-specific evidence. | https://loyverse.com/loyverse-pos-api | EXCERPT |
| Lightspeed | API for customers; partner programme for outside developers. No Qatar availability found. | https://www.lightspeedhq.com/pos/retail/api/ | EXCERPT |
| Odoo POS | Open source; Qatar payment modules exist (SADAD ECR, SkipCash), licences vary per module. | https://apps.odoo.com/apps/modules/19.0/linkia_sadad_pos ; https://apps.odoo.com/apps/modules/16.0/pos_skipcash_odoie | EXCERPT |
| DineOpen | Says pre-integrated with Sadad/WiseCashier and NAPS terminals; no API mention; Arabic unconfirmed. | https://www.dineopen.com/qatar | FETCHED, marketing |
| Sadad (WiseCashier) | Self-described QCB-licensed with NAPS and QPay integration; terminal API docs not found. | https://sadad.qa/en/best-restaurant-pos-system-doha/ | EXCERPT, marketing |
Other names seen, nothing verified: Qposs Retail, XStak, PosBytz, an Ooredoo restaurant POS. No Qatar evidence found for Square, Zoho POS or Marn.

## 5. Gate before any vendor is named (proposal)
A vendor passes only when all hold, each with a primary source on file: (a) for Egypt, it appears on the readable ETA supplier list or ETA confirms in writing that it is not required for software; (b) a public API or written partner access, with licence and terms read; (c) receipts importable as already reported with the taxpayer as issuer; (d) Arabic receipts and local currency; (e) for Qatar, confirmation from GTA or counsel that no certification applies at that time.

## 6. Open items (next steps, none done)
1. Open the ETA supplier PDF (E2) in a PDF viewer and transcribe vendors; also the two encrypted PDFs (E6). I did not download files in this session.
2. Ask ETA (eReceipt.hd@eta.gov.eg) whether ERP software needs approval and how a vendor is "named" as issuer under E3/E4. Raise the row-wording conflict in [open-questions](../open-questions.md) if confirmed.
3. Check gta.gov.qa, moci.gov.qa and the Qatar gazette for the e-invoicing law status and any POS rule.
4. Read Daftra and Foodics developer terms; confirm which vendors serve both markets.
