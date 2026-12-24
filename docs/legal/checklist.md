# Legal checklist

Status: draft
Owner: eldon

Not legal advice. Everything here needs counsel. Status values: todo / doing / done / blocked. Plan IDs (LEG-NNN) live in [../PLAN.md](../PLAN.md).

| # | Item | Why | Notes | Status |
|---|---|---|---|---|
| 1 | Founders' agreement (equity, roles, vesting, decision rights, leaver terms) | Two founders, no agreement on record in the repo | Needed before external money | todo |
| 2 | Entity and bank account | Contract, invoice, hire, receive funds | Recommended setup pending counsel: UAE entity selling to KSA, KSA tenants hosted in-Kingdom ([../strategy/02-niche-and-launch-country.md](../strategy/02-niche-and-launch-country.md)); whether it may contract/invoice KSA clients and need Saudi VAT registration is UNVERIFIED | todo |
| 3 | IP assignment (founders and contractors to the company) | Clean ownership for investors | Include prior prototype code (change engine) and its history | todo |
| 4 | GPL boundary review | ERPNext/HRMS are GPL-3; run as SaaS only | For SaaS-only delivery, answered by our research ([../research/gpl-saas-boundary.md](../research/gpl-saas-boundary.md)) and [ADR-0074](../decisions/ADR-0074-gpl-boundary-research-and-narrow-counsel.md); counsel answers in writing ADR-0074 uncertainties 3 to 6 (written-form rules, hosting providers and contractors, intra-group copies, database dumps) and confirms the official Arabic texts of the cited articles ([counsel-scope-of-work.md](counsel-scope-of-work.md) Q8); its 13 rules must be enforced (LEG-020, QA-022 to QA-030). Never distribute the engine without counsel (LEG-017); the architecture rule is in [../strategy/04-architecture-and-seed.md](../strategy/04-architecture-and-seed.md) | doing |
| 5 | Open-source licence register | Principle 1 | Recorded in [licence-register.md](licence-register.md) (Frappe 15.131.0 MIT, ERPNext 15.129.2 GPL-3.0, change engine, MariaDB, Redis); avoid AGPL lavaloon app | done |
| 6 | Trademark and domain clearance | Final name Seshna (ADR-0066) is not yet cleared (supersedes ADR-0001) | Search in KSA, UAE, Egypt and key classes; domains; avoid "ERPNext"/"Frappe" in name and ads | todo |
| 7 | Customer contract (master agreement) | Revenue | Includes: SaaS scope, setup milestones, data ownership and export, anonymised pattern reuse clause (licence to reuse de-identified Blueprint patterns and components), no training on tenant data, SLAs TBD, liability cap for compliance output, human review gate language, termination and deletion | todo |
| 8 | Pilot agreement (paid, about 50%) | First customers | Case-study rights, reuse clause, data handling, feedback | todo |
| 9 | Terms of service | Self-serve sign-up | Acceptable use, AI limitations, account rules | todo |
| 10 | Privacy notice (website, app) | PDPL | Arabic and English; our controller role | todo |
| 11 | Data Processing Agreement (DPA) | We are processor for tenants | Sub-processors, security, breach notice, transfers, audit, deletion | todo |
| 12 | Cookie / consent policy and banner text | PDPL consent for analytics | See [../product/website.md](../product/website.md) | todo |
| 13 | Brand asset licence and user content terms | Tenant uploads logos | Tenant warrants rights; licence to display; takedown; see [../security/brand-asset-upload-security.md](../security/brand-asset-upload-security.md) | todo |
| 14 | Sub-processor list and notice process | DPA | From [../security/hosting-rules.md](../security/hosting-rules.md) | todo |
| 15 | Employment/contractor templates | Hiring | Confidentiality, IP, AI tool use | todo |
| 16 | Insurance (cyber, professional liability) | Compliance output risk | Research | todo |
| 17 | Tax position of our own sales (VAT on our invoices, withholding) | We must invoice compliantly ourselves | UNVERIFIED | todo |
| 18 | Third-party content/AI terms review | Model provider terms: no training, retention, regions | Per provider | todo |

## ADR-0074 rules that cannot be automated (LEG-020)
[ADR-0074](../decisions/ADR-0074-gpl-boundary-research-and-narrow-counsel.md) decision 3(b) and 4: each rule below needs an owner and the evidence the `Phase exit: G1` log links. Rule numbers and wording follow the "Compliance rules we must keep" list in [gpl-saas-boundary.md](../research/gpl-saas-boundary.md). The owner is the person who keeps the evidence current, not who builds the thing. Evidence is a repo path or a dated record; "exists" means the exit log links it, "absent" means it is not there today. Not legal advice; rules 3, 4, 11 and 13 also depend on counsel answers (LEG-006, LEG-008, Q8).

| Rule | What must hold | Owner | Evidence the G1 exit log links | Present today | Status |
|---|---|---|---|---|---|
| 3 | No copy of the engine or our in-process apps leaves our control: no on-prem, customer cloud, reseller, white-label, partner sandbox image or code escrow without a new ADR and counsel sign-off (ADR-0029, LEG-017) | eldon | (1) The customer contract template (LEG-013) with a line-by-line statement that it has no delivery-of-software clause; (2) the release pipeline config showing images push only to our private registry, with the registry name | (1) drafted in leg-013-ip-clause.md, not counsel-reviewed; (2) no release pipeline is recorded | todo |
| 4 | Hosting providers and contractors work only under GPL-3.0 section 2 conditions: direction and control, no copying outside the relationship, accounts we own; engine image carries licence texts and a source offer | eldon | (1) Each hosting or contractor agreement with the direction-and-control clause quoted (hosting choice: INF-001; contractor templates: LEG-014); (2) the engine image listing showing licence texts and the source offer; (3) counsel's Q8 answer on uncertainty 4 | None yet; what compliance requires per set-up is INFERENCE | todo |
| 6 | Customer-facing documents use our own print formats, email templates and letter heads, not stock ERPNext or HRMS ones copied verbatim | eldon | The template inventory (our template names, their namespace, source of each) and a statement of which stock templates were not copied. No CI check is promised by ADR-0074 for this rule; the evidence is the inventory | Absent; no customer-facing templates are recorded | todo |
| 10 | Licences are re-read at every engine version bump (ERPNext, HRMS, any added app), with a licence API diff in the bump PR | eldon | The version-policy step ([engine-version-policy.md](../architecture/engine-version-policy.md)) naming the licence re-check, plus the diff attached to the last bump PR before G1 and the register date in [licence-register.md](licence-register.md). Also covers uncertainty 8 (GPL-3.0-only or later) and 9 (AGPL move) | Register pins Frappe 15.126.0, ERPNext 15.124.5; whether the policy file already requires the diff must be checked when the row is worked | todo |
| 11 | No "Frappe", "ERPNext" or "Frappe Cloud" in our product, company or domain names, logos, ads or keyword buying; descriptive mention only in contracts and diligence (ADR-0029 wording) | eldon | The trademark opinion (LEG-008 plus Q-602) and the policy check (LEG-009), plus a dated list of ad accounts and keyword sets showing none uses the terms. Public-site wording is covered by the brand lint over `web/marketing` where it exists | LEG-008 and LEG-009 are todo | todo |
| 12 | We bring no patent claim alleging that ERPNext or HRMS infringes (breaking GPL-3.0 section 10 puts our licence at risk) | eldon | A dated founders' note in the log that no patent filing or assertion touching the engine is planned, and the rule recorded in the patent-filing step of the IP process before any filing | No patent activity is recorded in the repo | todo |
| 13 | One legal entity runs the engine until counsel answers the intra-group question; copies moved between group companies are treated as conveying | eldon | The infra register line naming the legal entity that owns each engine host (INF-001), the entity decision (LEG-010), and counsel's Q8 answer on uncertainty 5 | LEG-010 and INF-001 are todo; no entity exists | todo |

Rows move to `done` only when the evidence column exists and the exit log links it. Rules 1, 2, 5, 7, 8 and 9 are covered by QA rows, not here (ADR-0074 decision 4).

## Counsel question list (from the research)
Carried from [../research/03-regulations.md](../research/03-regulations.md) section 5 (12 questions):
1. ZATCA vendor registration/approval beyond SDK and sandbox conformity.
2. UAE ASP accreditation, integration without being an ASP, liability split.
3. Final UAE e-invoicing schedule (MD 66 of 2026 vs guidelines v1.1), B2C exclusion.
4. Arabic and Hijri requirements for invoices in both countries.
5. Retention periods (KSA, UAE, Egypt) and who bears archiving duty.
6. PDPL transfer mechanism for hosting outside KSA; KSA-region host mandatory?; SDAIA processor registration; DPO.
7. NCA ECC/CCC and CST cloud rules for us as a SaaS vendor.
8. UAE PDPL executive regulations; DIFC/ADGM scope.
9. Small Business Relief extension claim; GOSI step-ups; Emiratisation amounts.
10. AI features: client data to third-party LLMs across borders under PDPL; model training.
11. Whether payroll file generation or tax data preparation makes us a regulated service.
12. Local entity or commercial registration to contract and invoice in SAR/AED.
Added by this repo:
13. GPL-3 boundary for our architecture (item 4 above).
14. Anonymised reuse clause wording and enforceability.
15. Liability and disclaimers for AI-drafted configuration approved by humans.
16. Trademark policy limits when we mention ERPNext/Frappe compatibility.

## Egypt (added; all research needed, no facts recorded)
| # | Item | Status |
|---|---|---|
| E-1 | Entity, commercial registration and bank needed to contract and invoice Egyptian customers; relation to the chosen entity | research needed |
| E-2 | Tax position of our own sales into Egypt (VAT, withholding) | research needed |
| E-3 | Data protection law, processor registration, cross-border transfer and residency | research needed |
| E-4 | E-invoicing vendor obligations and any registration for software vendors | research needed |
| E-5 | Arabic and language rules for contracts and invoices; governing law and dispute venue in customer contract | research needed |
| E-6 | Currency and payment-collection rules for subscriptions | research needed |
| E-7 | Trademark and domain clearance in Egypt | research needed |
Counsel questions 17-20: (17) entity for Egypt; (18) e-invoicing vendor duties; (19) PDPL-equivalent transfer rules for hosting and AI processing; (20) contract language and currency rules.
