# Counsel question pack: ZATCA vendor duties, entity choice, PDPL and LLM providers (LEG-023)

Status: draft for counsel. Owner: eldon. Plan row: LEG-023 ([PLAN.md](../PLAN.md)). Gate: G1 (LEG-007), G2 (LEG-010, LEG-012). Within LEG-012, the scope tags Q21, Q22 and Q23 as G1; they sit under the G2 heading here only because the row is G2, and counsel may answer them first.
Not legal advice. We are not lawyers. **Every legal conclusion below is UNVERIFIED and counsel-owned**; nothing here is a finding or a new legal position. Every "Our reading" line is a working assumption for counsel to correct, not a position we hold; where a line says none, we hold no view. Sent with the engagement terms of [counsel-scope-of-work.md](counsel-scope-of-work.md) (the "scope"). It lets counsel start on LEG-007, LEG-010 and LEG-012 while the engagement itself (LEG-003) is open.

**What goes to counsel:** this file as a PDF, plus the counsel-facing scope: [counsel-scope-of-work.md](counsel-scope-of-work.md) as a PDF without its section 6 (firm selection checklist, founders only) and section 8 (notes for the founders). Nothing goes out before a signed non-disclosure agreement or engagement letter (scope section 7). Links to our internal files (ADRs, research notes) are for our own team; counsel cannot open them, so every fact counsel needs is restated in section 1 with its public URL. On request we send an internal file as a PDF. Before sending, re-fetch every URL in sections 1 to 4, and update its access date and label.

Question numbers are the scope's numbers, copied unchanged. Where the answer can differ, ask per market; each question is placed under one heading below and appears once.

## 1. Our facts and planned design
We are an early-stage company: no entity, no customer, no customer data yet. We sell a chat-driven business operating system (software as a service, SaaS) to owner-led companies of 10 to 200 staff in KSA, UAE, Egypt and Qatar, in Arabic and English. Ledger, tax, e-invoice and payroll maths are deterministic code; AI drafts and a human approves. ([scope](counsel-scope-of-work.md) section 1; [ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md))

| # | Fact or planned design (internal) | Source |
|---|---|---|
| A1 | Our software would generate e-invoices on behalf of each customer (the taxpayer). Each customer, not us, is the taxpayer. | [ADR-0042](../decisions/ADR-0042-zatca-phase-2-vendor-core-rebuild-state.md) |
| A2 | Planned design (ADR-0053 is Proposed; the region policy below is not built or in force): all model calls would go through one internal gateway. It would route by market, tier and a per-market region policy; keys would be held by the gateway only; customers would see no provider or model name. For Egypt, the design gives tenants no model call on any tenant content until our contract can mark personal data; after that, the most sensitive class (C3) and unredacted personal data would be refused for any endpoint outside Egypt until a PDPC licence exists, while lower-class content (C2) without personal data may pass. KSA, UAE and Qatar tenants would get no model call on their own content until each market's safeguard files are on file (transfer clauses and risk assessment for KSA and UAE, plus a records-of-processing entry for UAE; a data protection impact assessment for Qatar). Content logging would be off by default. The per-market values still wait on a founder decision (Q-680). | [ADR-0010](../decisions/ADR-0010-model-strategy.md), [ADR-0053](../decisions/ADR-0053-model-gateway.md) (Proposed), [model-gateway.md](../architecture/model-gateway.md) |
| A3 | LLM providers are not yet chosen in a final set; the routing table lists provider, model and endpoint region per tier and market. Pilots may use model calls on a customer's own data only with the customer's written consent (Q-680). Counsel is asked for the clauses that consent needs (Q24). | ADR-0053; [open-questions.md](../open-questions.md) Q-10, Q-680 |
| A4 | Hosting region per tenant is open (INF-001). A fact sheet of in-country providers exists and chooses nothing. | [inf-017-in-country-hosting-fact-sheet.md](../compliance/inf-017-in-country-hosting-fact-sheet.md) |

**External facts we hold.** Source tags as in the files cited. Access dates: KSA and UAE rows 2026-11-04 ([03-regulations.md](../research/03-regulations.md)); Egypt rows 2026-11-18 ([egypt-research.md](../compliance/egypt-research.md)); Qatar rows 2026-11-18 ([qatar-research.md](../compliance/qatar-research.md)). **We did not re-fetch any source on 2026-12-04.** Most rows are secondary (law-firm or vendor pages); several official PDFs could not be parsed.

| # | Fact | Source (URL) | Label |
|---|---|---|---|
| E1 | ZATCA Phase 2 (the integration phase) applies to taxpayers in waves. | https://zatca.gov.sa/en/E-Invoicing/Introduction/Pages/Roll-out-phases.aspx (2026-11-04) | VERIFIED-OFFICIAL (wave mechanics) |
| E1a | Our own summary of the Phase 2 technical mechanics: clearance for standard (B2B) invoices, reporting within 24 hours for simplified (B2C) invoices, CSID onboarding, UBL 2.1 XML, cryptographic stamp, invoice hash chain. Not stated on the roll-out page; the 24-hour and clearance semantics were not verified. | Technical references we hold but did not read: https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/E-invoicing-Detailed-Technical-Guideline.pdf (search result) ; https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/DEVELOPER-PORTAL-MANUAL.pdf (2026-11-04; listed in docs/research/03-regulations.md) | UNVERIFIED (our summary) |
| E2 | ZATCA publishes a developer SDK, sandbox and validator and a Solution Providers Directory. A search snippet says listing is not required and any solution meeting the requirements is compliant. No vendor certification confirmed. | https://zatca.gov.sa/en/E-Invoicing/SolutionProviders/Pages/SolutionProvidersDirectory.aspx (2026-11-04) | SECONDARY (snippet) / UNVERIFIED |
| E3 | UAE: Ministerial Decisions 243 and 244 of 2025 set the e-invoicing system (Peppol-based, five-corner, PINT-AE format) via accredited service providers (ASPs); MD 66 of 2026 amends MD 244 Art. 5(1)(a). B2C-only suppliers outside the system for now. Official ASP list not found. | https://mof.gov.ae/wp-content/uploads/2025/09/Ministerial-Decision-no.-243-of-2025-on-the-Electronic-Invoicing-System.pdf ; https://mof.gov.ae/wp-content/uploads/2025/09/Ministerial-Decision-No.-244-of-2025-on-the-Implementation-of-the-Electronic-Invoicing-System.pdf (2026-11-04; PDFs not parsed) | SECONDARY / UNVERIFIED |
| E4 | KSA PDPL (Royal Decree M/19 of 2021, amended M/148 of 2023): transfers outside the Kingdom rest on adequacy or safeguards (clauses, rules, certifications) with minimum data and a risk assessment; sources conflict on regulation versions (2023 original, 2024 revised); no adequacy list per one source. | https://www.dentons.com/en/insights/alerts/2025/may/15/saudi-arabias-framework-for-cross-border-data-transfers (2026-11-04). Official: no page found; we hold only the portal home https://dgp.sdaia.gov.sa (not fetched) | SECONDARY / UNVERIFIED |
| E5 | UAE PDPL is Federal Decree-Law 45 of 2021; one source reports executive regulations not yet issued. DIFC and ADGM have their own regimes. No general UAE localisation law confirmed. | No page found for any of the three. We hold only site homes (https://uaelegislation.gov.ae ; https://www.difc.ae ; https://www.adgm.com), none fetched; the executive-regulations status is from one secondary source (2026-11-04) | UNVERIFIED |
| E6 | Egypt PDPL is Law 151 of 2020. Executive regulations reported issued 2025-11-01 (Ministerial Decision 816/2025) with a one-year compliance period. Regulator is the Personal Data Protection Centre (PDPC). Transfers abroad, including to cloud, reportedly need a prior PDPC permit; controllers and processors reportedly need a licence and a DPO; breach notice 72 hours. | https://cms.law/en/are/legal-updates/egypt-s-pdpl-executive-regulations-issued-one-year-compliance-countdown-begins ; https://www.legal500.com/guides/hot-topic/strategic-challenges-and-opportunities-in-cross-border-data-transfers-under-egypts-personal-data-protection-regime (2026-11-18) | UNVERIFIED |
| E7 | Qatar: Law 13 of 2016 (personal data privacy). Cross-border: one summary says transfers rely on consent or lawful purpose and no general localisation rule. Regulator NCSA. Breach notice: we have seen a 72-hour period mentioned in one summary but hold no source for it that we read, so we treat it as unknown; left as a question for counsel (Q22). QFC has its own regulations. | https://www.dlapiperdataprotection.com/index.html?c=QA&t=law ; https://www.thepeninsulaqatar.com/article/18/04/2026/explainer-ncsa-issues-guidelines-on-individuals-personal-data-privacy-protection-law-in-qatar ; QFC: https://www.qfc.qa/media/xp3pqif3/qfc_data_protection_regulations_and_rules_2021_guidance_-_v31.pdf (all 2026-11-18) | UNVERIFIED |
| E8 | Egypt ETA e-invoicing needs each taxpayer's ERP registered with API credentials and an eSeal certificate (ETA SDK "start" page). Ministerial Decision 188 of 2020 is named as the binding decision in a search snippet of an ETA guide page; we have not read it. Qatar: a draft e-invoicing law was reportedly approved by Cabinet 2026-05-06; enactment unknown. | Egypt: https://sdk.invoicing.eta.gov.eg/start/ ; Decision 188: https://eta.gov.eg/en/content/guides-dealing-electronic-invoices-system (snippet only). Qatar: https://www.ey.com/en_gl/technical/tax-alerts/qatar-approves-draft-e-invoicing-law-and-implementing-regulations (all 2026-11-18) | Egypt registration and eSeal: VERIFIED (SDK start page); Decision 188: PRIMARY-SNIPPET / UNVERIFIED; Qatar draft: UNVERIFIED |

Statute texts are unofficial English or secondary summaries; **counsel should work from the official Arabic texts** and tell us where we mis-describe them.

## 2. LEG-007: vendor duties to sell e-invoicing software (gate G1)
Why now: we are about to build a ZATCA Phase 2 invoice that passes the sandbox (CMP-004). We need to know if anything beyond the SDK is legally required before we sell.

### Q13 (KSA)
Beyond the developer SDK, sandbox and simulation, is any vendor certification, registration, listing or contract needed to sell software that generates Phase 2 e-invoices?
- Rests on: E1, E1a, E2; ZATCA's e-invoicing resolution (not read by us: https://zatca.gov.sa/en/E-Invoicing/Introduction/LawsAndRegulations/Documents/E-Invoicing%20Implementation%20Resolution_EN.pdf).
- Our reading (UNVERIFIED): none beyond SDK conformity; listing optional.
- Changes: if yes, a certification step and cost enter the plan before the first KSA sale (a new row); if no, the CMP-004 sandbox pass is the bar and sales material may say "built to ZATCA specifications" only if counsel clears that wording.

### Q14 (UAE)
Does software that generates PINT-AE invoices for taxpayers need any status of its own (software vendor, ASP or other), or only each tenant's appointed ASP? Split liability between us, the ASP and the tenant. Final schedule and the B2C exclusion.
- Rests on: E3 (MD 243, MD 244, MD 66 of 2026).
- Our reading (UNVERIFIED): partner with an ASP; no status for us unless we become one.
- Changes: whether we integrate through a partner ASP (current design) or must become accredited; the ASP contract and customer terms on liability (feeds LEG-013); go-live date for UAE.

Not in this section: Egypt (Q15), Qatar (Q16) and retention (Q17) are tagged CMP-001, not LEG-007.

## 3. LEG-010: entity, registration and our own sales (gate G2)
Why now: no entity exists. We need counsel's view before choosing where to incorporate and who invoices whom. Founders' agreement terms (Q7) are out of scope here.

### Q1 (all markets; answer per market)
Which entity or entities should contract with, invoice and collect from customers in each market, and what registration (commercial registration, licence, local agent or reseller) is needed to do so in SAR, AED, EGP and QAR?
- Rests on: counsel's own market law; we cite none and claim none.
- Our reading: none. We have no position.
- Changes: number and location of entities, bank accounts and currency handling; LEG-010's output; contract parties for LEG-013.

### Q2 (UAE)
Compare a mainland trade licence in Dubai with a free-zone or other licence for a software and SaaS business. State activity wording, local-service-agent or ownership limits, bank-account practice and ongoing cost, without recommending on price alone.
- Rests on: UAE company and licensing law, DIFC and ADGM rules (E5).
- Our reading: none.
- Changes: where the UAE hub sits and whether DIFC or ADGM rules also apply to us (links to Q20).

### Q3 (KSA, UAE)
May a UAE entity contract and invoice Saudi customers cross-border without a Saudi entity or commercial registration? Does it need Saudi VAT registration or create a permanent establishment? What follows if KSA tenants are hosted in-Kingdom?
- Rests on: Saudi VAT and income-tax law, treaty position (counsel to cite). This question is tagged LEG-011 in the scope and is included because it decides LEG-010.
- Our reading: none.
- Changes: whether a Saudi entity is needed before the first Saudi sale; hosting and entity decisions become linked.

### Q4 (Egypt, Qatar)
Same question for Egypt and Qatar customers served from a UAE (or other) entity.
- Rests on: Egyptian and Qatari tax and company law; Qatar withholding on payments to non-residents (5% on services, UNVERIFIED; https://taxsummaries.pwc.com/qatar/corporate/withholding-taxes, 2026-11-18).
- Our reading: none.
- Changes: local entity or reseller in Egypt and Qatar, and gross-up or withholding in price lists.

### Q5 (all markets)
Tax position of our own subscription and setup invoices: VAT, withholding, reverse charge, invoice format and currency in each market.
- Rests on: Egypt VAT 14% and reverse charge on non-resident services (UNVERIFIED; https://taxsummaries.pwc.com/egypt/corporate/other-taxes, 2026-11-18); KSA and UAE VAT; Qatar has no VAT per one source (UNVERIFIED; https://taxsummaries.pwc.com/qatar/corporate/other-taxes, 2026-11-18; the tax authority's list of taxes at https://www.gta.gov.qa/en names no VAT).
- Our reading: none.
- Changes: price display, invoice templates for our own billing (LEG-013) and our own e-invoicing duty as a seller.

## 4. LEG-012: PDPL, cross-border transfers and LLM providers (gate G2)
Facts: A2, A3. Our planned design (ADR-0053, Proposed, not built or in force) would send tenant content (which can include personal data of staff, customers and suppliers) to a model provider only through the gateway, per market region policy. Please say what must exist before the first real call carries personal data.

### Q18 (KSA)
Which transfer mechanism is acceptable for hosting outside the Kingdom and for sending prompts or documents to an LLM provider abroad? Is in-Kingdom hosting mandatory for ERP data? Must we register as a processor with the regulator, and appoint a DPO?
- Rests on: E4 (PDPL and its transfer regulations; counsel to confirm which version is in force).
- Our reading: none. E4 reports safeguard-based transfers with minimum data; the sources we hold name no localisation rule for private-sector ERP data (absence in our sources is not absence in law).
- Changes: KSA region policy in the gateway (allowed endpoints, data class), hosting region (INF-001), DPO and registration work (CMP-019).

### Q20 (UAE)
PDPL status and executive regulations, free-zone regimes (DIFC, ADGM) if we or customers sit there, and transfers to foreign LLM providers.
- Rests on: E5.
- Our reading (UNVERIFIED): no general UAE localisation rule; transfer rules depend on regulations not yet confirmed.
- Changes: UAE region policy; separate notice and clause set for DIFC or ADGM customers.

### Q21 (Egypt)
Does hosting abroad or calling a foreign AI model need a data-protection centre permit? Do we need a processor licence and a DPO? When is Law 151 of 2020 enforced in practice?
- Rests on: E6 (Law 151 of 2020 and its executive regulations; the reported Decision number is itself unconfirmed: one source gave 81).
- Our reading: none. E6 reports a prior PDPC permit for transfers abroad (UNVERIFIED). Our design (ADR-0053, Proposed, not built or in force) would allow no model call on tenant content until the contract can mark personal data; after that, content of class C2 without personal data could pass, while C3 and personal data would wait for a PDPC licence. May C2 content without personal data leave Egypt, and what PDPC permit or licence would that need?
- Changes: whether Egypt tenants may use foreign-region models at all, the licence and permit lead time before an Egyptian pilot, and whether we host in Egypt.

### Q22 (Qatar)
Data localisation, the 72-hour breach clock, and processor duties for a SaaS holding HR data.
- Rests on: E7 (Law 13 of 2016); sensitive-data authorisation for HR data such as medical leave is an open risk in our research.
- Our reading: none. E7 reports no general localisation rule; 72 hours unconfirmed.
- Changes: Qatar region policy, breach timer parameter, and a sensitive-data flag on HR fields.

### Q23 (all markets)
May one central store hold names, contacts, login logs and MFA factors across four countries, and may our staff abroad access in-country tenant data? Tagged INF-001 and PLT-005 in the scope; included because it is a cross-border question on the same transfer rules as Q18 to Q22.
- Rests on: E4 to E7.
- Our reading: none.
- Changes: whether identity data stays per country, and support-access rules for staff outside the tenant's country.

### Q24 (all markets)
Model-provider terms (no training, retention, region): which clauses must we require, and what customer consent language is needed for foreign-region endpoints?
- Rests on: each provider's published terms (we have not reviewed any for this pack, UNVERIFIED); E4 to E7.
- Our reading (UNVERIFIED): require no training on customer content, short or zero retention, named region, sub-processor notice.
- Changes: provider admission rules in the routing table (ADR-0053), the consent text for pilots (Q-680) and the sub-processor list in the data processing agreement (LEG-015).

## 5. Coverage check
| Row | Questions (all appear once above) |
|---|---|
| LEG-007 | Q13, Q14 |
| LEG-010 | Q1, Q2, Q3, Q4, Q5 |
| LEG-012 | Q18, Q20, Q21, Q22, Q23, Q24 |

Each question is placed under one heading; markets are named in the heading or as "all markets; answer per market". Not asked here: Q19 (KSA hosting and cloud controls, CMP-018 and CMP-019, G0) and Q25 (breach and records duties, G3). Both are pending in the scope.

## 6. What we are not asking
- Q6 and Q15 to Q17 (regulated-service status, Egypt and Qatar e-invoicing, retention): tagged CMP-001.
- Q8 to Q12 (open source, trademarks): LEG-006, LEG-018, LEG-009, LEG-017, LEG-004.
- Name clearance (LEG-008) and contracts (LEG-013).
