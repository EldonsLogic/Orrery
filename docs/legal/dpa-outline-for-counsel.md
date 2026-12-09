# Outline of the customer data processing addendum, for counsel (LEG-025)

Status: draft input for counsel. Owner: eldon. Plan row: LEG-025 ([PLAN.md](../PLAN.md)); feeds LEG-015 (terms, privacy policy, data processing agreement). Gate: G3.
Not legal advice. We are not lawyers. **Every legal statement here is UNVERIFIED and counsel-owned.** This is structure and clause intent only: no final legal wording. Counsel decides what the clauses say, which law governs and what each market needs. Internal document; it names the engine, which ADR-0016 allows in internal docs, and customer wording on the engine follows [ADR-0029](../decisions/ADR-0029-engine-disclosure-wording-and-saas-only.md).

Roles we assume (UNVERIFIED, counsel to confirm per market): the customer (tenant) is controller and Seshna is processor for tenant data; for our own website and sign-up data we are controller and the privacy notice applies instead ([data-protection-and-residency.md](../compliance/data-protection-and-residency.md) "Our roles"; checklist row 11 in [checklist.md](checklist.md)).

## How to read this
- **Source** names the repo row or document that supports the clause intent. **Q** marks a question for counsel; the numbered questions in section 4 are the ones we need answered before drafting. Every clause has a source or a Q.
- Nothing here is built. Security measures and retention rules are design requirements until their plan rows are done; the DPA must not promise more than is built or committed at signing (counsel to decide how to word that).
- Facts about laws are carried from [../research/03-regulations.md](../research/03-regulations.md) and [data-retention.md](../security/data-retention.md), accessed 2026-11-04 and 2026-11-16 by the authors of those files. **We did not re-fetch any legal source for this outline (2026-12-06).** Most are SECONDARY (law-firm summaries) or UNVERIFIED.

## 1. Structure (one addendum, market schedules)
Intent: one master addendum that attaches to the customer contract (LEG-013), plus a short schedule per market (KSA, UAE, Egypt, Qatar) for the points that differ (transfers, notice periods, registration, language). Arabic and English versions; which prevails is a question for counsel.
- Source: [counsel-scope-of-work.md](counsel-scope-of-work.md) item 30 (Arabic and English documents); [country-matrix.md](../compliance/country-matrix.md) (four phase-1 markets, ADR-0024).
- **Q-A:** one addendum with market schedules, or one addendum per market? Is the addendum a separate document or a part of the contract template (LEG-013)? Which governing law and forum (LEG-010 entity decision)?

## 2. Clause outline
Each clause: intent in plain words, source, and open points.

### 2.1 Parties, roles and definitions
Intent: name controller and processor; define personal data, tenant data, sub-processor, personal data breach, data subject request; state that Seshna acts only for the customer on tenant data.
- Source: data-protection-and-residency.md "Our roles"; [data-classification.md](../security/data-classification.md) (classes C0 to C4 and the PD tag, usable as the definition of "tenant data" and "restricted data").
- **Q-B:** processor/controller terms differ by law (PDPL KSA, UAE Federal Decree-Law 45/2021, Egypt Law 151/2020, Qatar Law 13/2016); which defined terms must each market's law use? Does any market make us a controller for part of the processing (for example our own logs, abuse monitoring, AI improvement)? Does Seshna need to register as processor or appoint a DPO in any market? (research q6, scope item 18, 21, 22; UNVERIFIED.)

### 2.2 Subject matter, duration, nature and purpose
Intent: processing is to provide the Seshna service (discovery, Blueprint, ERP runtime, operate, platform) for the contract term plus the exit period. State nature (hosting, storage, AI-assisted drafting, filing support, messaging) and purpose.
- Source: [AGENTS.md](../../AGENTS.md) "Product in four lines"; tenant lifecycle states in data-retention.md section 7 (PLT-004: trial, active, suspended, exported, deleted).
- Open: trials are treated as live (ADR-0040 item 16, answer 4c; data-retention.md section 7). Should the addendum cover trials by default? **Q-C.**

### 2.3 Categories of data and data subjects
Intent: an annex listing categories by class: business records (C2), personal data of employees and payroll (C3), customer and supplier contacts (C2 plus PD), uploaded documents, chat transcripts, per-tenant memory, audit records. Data subjects: the customer's staff, applicants, customers' and suppliers' contacts, other individuals named in documents. Special categories: health or family data may appear in HR files.
- Source: data-classification.md section 1; data-retention.md section 6 (category table).
- **Q-D:** does any market require listing sensitive categories separately or limit processing of national ID, residence or bank data? Is HR data in a SaaS handled under special rules in Qatar or Egypt? (scope item 22; data-protection-and-residency.md open item 7; UNVERIFIED.)

### 2.4 Processing on documented instructions
Intent: Seshna processes only on the customer's documented instructions (the contract, the addendum, configuration, and chat or console actions by authorised users); tells the customer if an instruction seems unlawful. Agents draft and humans approve, so an AI-proposed action is not an instruction until an authorised person approves it.
- Source: AGENTS.md principle 3; [action-policy-table.md](../security/action-policy-table.md) (approval binding); [prompt-injection-defence.md](../security/prompt-injection-defence.md) (content read from documents is untrusted and never an instruction).
- **Q-E:** how should the addendum treat instructions embedded in documents the customer uploads, and our duty to flag unlawful instructions where the system cannot judge? Does AI-assisted processing need its own instruction wording?

### 2.5 Confidentiality
Intent: staff and contractors with access are bound by confidentiality; access limited to need; support access is logged and time-bound.
- Source: [access-policy.md](../security/access-policy.md); security-baseline.md rows 1, 3, 4 (MFA, RBAC, audit trail); employment and contractor templates (checklist row 15, LEG-014).
- Open: support access to tenant data and staff abroad accessing in-country tenant data is itself a question (scope item 23, Q-14, Q-9). **Q-F.**

### 2.6 Security measures
Intent: the annex describes measures **by reference** to [security-baseline.md](../security/security-baseline.md) (16 controls: identity and MFA, tenant isolation with one site and database per tenant, RBAC, immutable audit trail, encryption in transit TLS 1.2+ and at rest with per-tenant envelope keys, secrets management, daily encrypted backups with tested restore, logging and monitoring, vulnerability management, secure development, LLM safety, upload scanning, export and deletion, incident response, independent penetration test, policies) and [hosting-rules.md](../security/hosting-rules.md). Counsel should decide whether the DPA references a versioned snapshot, a URL, or an annex we maintain.
- Source: security-baseline.md; hosting-rules.md; data-classification.md.
- **Honesty point for counsel:** several controls carry a later gate (tenant MFA enforcement G3, backups G3, penetration test G3) and the baseline lists known issues to fix before real use. The annex must be true at signing; we will give counsel the status of each control at that time rather than the target. Patch and response SLAs are "TBD" in the baseline. **Q-G:** can the DPA state controls as commitments, or only as "appropriate measures at least equivalent to"? Does any market (KSA NCA ECC/CCC, CST cloud rules) impose named controls on us or on regulated customers? (scope item 19; [vendor-certification.md](../compliance/vendor-certification.md); UNVERIFIED.) No certification (SOC 2, ISO 27001) is held; do not reference one.

### 2.7 Sub-processors and change notice
Intent: general written authorisation with a published sub-processor list; advance notice of additions or replacements; the customer may object on reasonable grounds, with a defined remedy (for example termination and a refund of prepaid fees, wording for counsel); flow-down of equivalent data-protection terms; Seshna remains liable for sub-processors (liability scope: Q-P).
Categories to list (no provider is chosen yet; the approval list in hosting-rules.md is empty until G1, so no names appear here):
| Category | Purpose | Max data class | Region | Source |
|---|---|---|---|---|
| Cloud hosting, KSA region | Tenant hosting for KSA tenants | C3 | KSA | hosting-rules.md approval list; INF-001 |
| Cloud hosting, UAE region | Tenant hosting for UAE tenants (Egypt and Qatar placement per DAT-003, not decided here) | C3 | UAE or per DAT-003 | hosting-rules.md; [inf-017-in-country-hosting-fact-sheet.md](../compliance/inf-017-in-country-hosting-fact-sheet.md) |
| Model (LLM) providers | Model inference | C2/C3, minimised | per gateway rules | hosting-rules.md "LLM provider rules"; [06-model-strategy.md](../strategy/06-model-strategy.md); PLT-010 |
| Messaging providers (WhatsApp via Meta or a business solution provider, SMS, OTP, email) | Notifications and tenant messaging | C3 (phone, email) | TBD | hosting-rules.md; [opr-015-messaging-channel.md](../product/opr-015-messaging-channel.md) (Meta and any BSP is a sub-processor outside the tenant's region, UNVERIFIED) |
| Malware scanning | Upload scanning | C2 | TBD | hosting-rules.md |
| UAE accredited e-invoicing provider | Peppol delivery | C2 | UAE | hosting-rules.md; [uae-einvoicing-provider-selection.md](../compliance/uae-einvoicing-provider-selection.md) |
| Government endpoints (ZATCA, tax authorities) | Filing the customer's own returns and invoices | as filed | per authority | [e-invoicing.md](../compliance/e-invoicing.md) |
Notes: tax authorities and e-invoicing networks act on the customer's own legal duty; whether they are sub-processors, recipients or neither is **Q-H**. Customer-chosen connectors (the customer's own bank, accounting or messaging account) are not our sub-processors; counsel to confirm and word the boundary. The model providers are the most sensitive entry: provider terms must exclude training and give zero or minimum retention (hosting-rules.md, data-retention.md section 10); abuse-monitoring retention, if any, is disclosed in the list. Development hosts hold synthetic data only and are not sub-processors for tenant data (ADR-0018, hosting-rules.md).
- Change notice: period, channel (email, status page, in-app), and the objection window are **Q-I** (no figure proposed; we have no service-level numbers yet).
- Residual: the engine components are our own deployed software, not sub-processors. Open-source engine licensing is out of scope here ([counsel-brief-open-source-notice.md](counsel-brief-open-source-notice.md) Q3 asks whether legal pages must name the engine).

### 2.8 Assistance with data subject requests and customer duties
Intent: requests go to the customer (controller); Seshna gives tools and help: find, export, correct, restrict, erase. Where erasure meets a statutory retention period (issued e-invoice, posted journal, payslip) the field is restricted, not erased, until the period ends; posted records are not edited to satisfy erasure. Assistance extends to records of processing, impact assessments and consultation with regulators where the law gives such duties. Fees or "reasonable cost" wording is for counsel.
- Source: data-retention.md sections 7 and 11; CMP-017 (PDPL programme: records of processing, consent, subject requests, DPO decision); AGENTS.md principle 3 (ledger immutability).
- Open: which rights each law grants is UNVERIFIED (data-retention.md); no plan row yet for the subject-request tooling is recorded in that file. **Q-J:** does restriction in place of erasure satisfy each market's law, and how must the DPA describe it? Time to respond and who contacts the data subject. Does Seshna answer a subject directly if the subject writes to us?

### 2.9 Personal data breach notice
Intent: Seshna notifies the customer without undue delay after becoming aware of a breach affecting tenant data, with the facts known and updates; the customer decides on regulator and subject notices; Seshna keeps a breach log. Content of the notice: nature, tenants and data affected, region, time window (from the audit log), measures taken and contact.
- Source: [incident-response.md](../security/incident-response.md) (process step 4 assess and step 6 notify with pre-approved Arabic and English templates; Sev 1 definition includes confirmed data exposure and cross-tenant access); SEC-013 (PDPL breach notification process); [data-protection-and-residency.md](../compliance/data-protection-and-residency.md) "Product decisions already made" (breach log).
- Open: **the customer notice period is not decided and no number appears here.** Egypt is reported at 72 hours (SECONDARY; PE-1 in data-retention.md); KSA and UAE periods are UNVERIFIED; Qatar's 72-hour clock is a scope question (item 22). **Q-K:** what is the shortest period we can commit to across markets, what counts as awareness, and must we notify a regulator directly in any market as processor? Notice to the customer's own sub-processors (the customer's connectors) is out of scope.

### 2.10 Audit and information rights
Intent: Seshna provides information to show compliance and allows audits within limits. Options for counsel: independent report or test summary first (a penetration test is planned for G3, security-baseline row 15; no certification exists), then on-site or remote audit on notice and under confidentiality when a regulator requires it or after a breach; cost split; no access to other tenants' data or to security secrets (class C4).
- Source: security-baseline.md rows 4 and 15; SEC-008 (audit log, hash-chained, append-only); data-retention.md section 9.
- **Q-L:** what audit right does each law require us to grant, and may a regulator audit us directly as a processor? How do we preserve multi-tenant confidentiality in an audit? Whether to offer the audit log extract as the standard evidence.

### 2.11 Return and deletion on termination
Intent: on termination Seshna provides a full export in an open format, then deletes tenant data and certifies it, with named exceptions. Steps: notice, suspend, export (ledger, documents, signed e-invoice archive, payroll, attachments, audit log, Blueprint), owner confirms integrity by hash manifest, delete (live site, storage prefix, indexes, caches, memory, transcripts, embeddings, gateway logs), backups expire or are crypto-shredded, verify and certify. Sub-processors are told to delete and their confirmation or documented expiry is recorded.
- Source: data-retention.md sections 7 and 8; DAT-006 (export); DAT-007 (deletion certificate); PLT-004; ADR-0040 items 16 and 17 (compliance-store and archive data kept for the statutory period, trial deletion 30 days after trial end with notices at trial end, 7 days and 1 day before).
- Open: every time limit except the trial grace period (decided: 30 days after trial end, notices at trial end, 7 days and 1 day before; ADR-0040 item 17) (suspend, export window, grace period, backup expiry, recovery window before key destruction) is an undecided founder decision (D-1, D-5 in data-retention.md); **no figure is proposed.** The longest a deleted item can survive is the backup retention period, which must be disclosed. Whether regulators accept crypto-shredding as deletion is UNVERIFIED.
- **Q-M:** may the addendum keep the compliance store (statutory records, per market period) after exit, and under what role (processor, or controller of that archive)? Who bears the statutory record-keeping duty, tenant or us? (research q5; checklist question 5; data-retention.md rule 5, UNVERIFIED.) How should the exception list read in the certificate?

### 2.12 Cross-border transfers, by market
Intent: tenant data is hosted in the tenant's region (ADR-0006); the addendum lists where processing happens (hosting regions, model endpoints, messaging providers, our staff access locations) and the transfer mechanism per market; changes are notified under 2.7. Do not promise that data never leaves the country: the stated product position is not to market that until it is true.
| Market | What we know (all UNVERIFIED unless stated) | Source |
|---|---|---|
| KSA | PDPL (Royal Decree M/19 of 2021, amended M/148 of 2023); transfers need adequacy or safeguards, with a separate transfer regulation whose content we have not read; the law reaches processing of residents' data by entities outside the Kingdom (regulator FAQ, OFFICIAL for existence only); no in-Kingdom mandate for private ERP data confirmed; NCA CCC localisation for regulated entities (applicability UNVERIFIED) | data-protection-and-residency.md; data-retention.md PK-2 |
| UAE | Federal Decree-Law 45/2021; executive regulations reported not yet issued (single source); no general localisation law confirmed; DIFC and ADGM have own regimes (not retrieved); a "Federal Authority for AI and Data" was reported created 2026-06-14 (single source, not confirmed) | data-protection-and-residency.md |
| Egypt | Law 151/2020 with executive regulations issued in 2025; a licence or permit reported needed for transfers abroad; one-year compliance period reported (SECONDARY) | data-retention.md PE-1 (https://www.tamimi.com/law_update_articles/from-policy-to-practice-egypt-issues-executive-regulations-of-the-personal-data-protection-law/, accessed 2026-11-16, SECONDARY); scope item 21 |
| Qatar | Law 13/2016; localisation and processor duties not confirmed; no official English text | data-retention.md PQ-1 (https://www.dlapiperdataprotection.com/?c=QA&t=law, accessed 2026-11-16, SECONDARY); scope item 22 |
- Source for the model-provider route: data-protection-and-residency.md "The cross-border AI question" (interim rules: minimise, gateway region routing, approved providers, no training, minimum retention, disclosure; self-hosted open-weight models for KSA tenants if counsel restricts); LEG-012 (counsel opinion on PDPL cross-border processing by LLM providers); LEG-003 items 18 to 24.
- **Q-N:** for each market, the transfer mechanism (standard clauses, adequacy, consent, permit) for (a) hosting outside the market, (b) prompts and documents sent to a model endpoint outside the market, (c) messaging providers, (d) our staff working from another country. Whether the customer's consent is needed in addition to the DPA and what that wording is (scope item 24). Does transfer notice to a regulator fall on the customer, on us, or both? Does a free-zone customer change the regime (UAE, DIFC, ADGM)?

### 2.13 AI processing
Intent: a short clause so the customer knows how AI is used: models draft and humans approve; prompts and outputs logged per tenant in-region; no training on tenant data by us or by approved providers; no production prompts, outputs or transcripts in evaluation sets, only anonymised patterns promoted through DAT-008; per-tenant memory is listable and deletable. The anonymised-reuse right (Blueprint patterns) belongs to the contract (LEG-013), not the addendum; counsel to align the two so that "no training" and "anonymised reuse" do not contradict.
- Source: data-retention.md section 10; hosting-rules.md "LLM provider rules"; checklist rows 7 and 18; DAT-008; [ai-layer.md](../architecture/ai-layer.md).
- Constraint from the founders: **do not state that the AI never accesses client data or that a layer hides data from the model.** Describe what is true: minimisation, redaction where the task allows, provider terms, logging. (Founder rule on AI data-access claims, see [the 2026-12-03 log](../log/2026-12-03-eldon-claude-code-home-storytelling.md); wording is counsel's but the claim stays out.)
- **Q-O:** is an "AI features" annex needed in each market? Does automated decision-making law apply to AI-drafted records that a human approves?

### 2.14 Records, liability, term and order of precedence
Intent: Seshna keeps a record of processing on the customer's behalf and gives it on request; liability and caps follow the master contract unless counsel sets a separate data cap; the addendum lasts as long as Seshna holds tenant data (including backup expiry and the compliance store); the addendum prevails over the contract on data protection.
- Source: CMP-017; LEG-013 (contract template: liability cap for compliance output is a contract item, checklist row 7).
- **Q-P:** separate liability cap for data protection? Indemnity direction? Mandatory local terms that cannot be waived?

## 3. Annexes to prepare (list only)
1. Details of processing (2.2, 2.3).
2. Security measures reference (2.6).
3. Sub-processor list and change process (2.7). Starts with categories; names are filled at G1 when the approval list is no longer empty, and the website carries the live list ([website.md](../product/website.md) "Trust and security centre").
4. Market schedules: transfers, notice periods, registrations (2.9, 2.12).
5. Deletion and exit timetable and certificate form (2.11).
6. Contact points: security contact, data-protection contact, regulator contacts (incident-response.md "Contacts"; public contact is hello@seshna.com per the repo's public-site rule (`publicEmail` in [brand.json](../brand/brand.json)), a DPO address only if counsel says one is needed).

## 4. Questions for counsel, in priority order
All carry **UNVERIFIED** status. Each says what it blocks.
1. Q-N: cross-border mechanism per market for hosting, model providers, messaging and staff access. Blocks 2.7, 2.12, LEG-012.
2. Q-K: breach notice period we can commit to and regulator duties as processor. Blocks 2.9 and SEC-013.
3. Q-B: roles, registration and DPO per market. Blocks 2.1 and CMP-017.
4. Q-M: retention of the compliance store and archive after exit, and role for it. Blocks 2.11.
5. Q-G: security measures as commitments, named local controls (NCA, CST). Blocks 2.6.
6. Q-J: subject-request mechanics; restriction in place of erasure. Blocks 2.8.
7. Q-I and Q-H: sub-processor notice, objection remedy, and the status of authorities and networks. Blocks 2.7.
8. Q-L: audit rights. Blocks 2.10.
9. Q-A, Q-C, Q-D, Q-E, Q-F, Q-O, Q-P: structure, trials, sensitive data, instructions from documents, support access, AI annex, liability. Block drafting.
Counsel may fold these into LEG-003's questions 18 to 25 (scope item numbers above); we did not renumber that file.

## 5. What this outline does not do
- No legal wording, no clause text for signing, no claim that any clause meets any law.
- No figures for time limits, notice periods, retention or SLAs: these are open founder decisions or counsel answers.
- No provider names: none is approved.
- It does not change the plan, ADRs or any other doc. The DPA itself stays in LEG-015, after LEG-012 and LEG-013.
