# SEC-017: first security certification

Status: accepted
Owner: eldon
Approved by: Eldon, 2026-12-17 ("get it over with"); partner review pending

Plan ID: SEC-017. Decision: recommended; accepted by Eldon 2026-12-17 ("get it over with"). No counsel or auditor was consulted; this is desk research of official sources. Building the controls below is separate work for plan rows that Eldon decides; rows in the partner's lane (infra, gateway, provisioning) need the partner's request (RULES 53). This file adds none.

Labels: **READ** (page fetched and read 2026-12-17, or read earlier in the repo file cited), **UNVERIFIED** (search snippet, secondary source, or our inference). Every URL accessed 2026-12-17 unless the cited repo file says otherwise.

## 1. Short answer

- **First: ISO/IEC 27001:2022 certification**, scoped to the Seshna SaaS platform and the team that runs it.
- **Later: one market regime, chosen by its trigger** (section 4). The most likely is the Saudi NCA ECC plus CCC readiness for a government or critical national infrastructure (CNI) customer. A SOC 2 Type 2 report is the later choice only if a US or multinational buyer asks for it.
- No regulator in Saudi Arabia, the UAE, Egypt or Qatar was found to require ISO/IEC 27001 or SOC 2 of a private SaaS vendor selling to private small and medium firms. The choice rests on fit and reuse: the regional regimes are management-system and control-catalogue regimes, and an ISO/IEC 27001 management system (ISMS) carries over to each of them. SOC 2 is a US auditor's report, not a certificate.
- Cost and effort: not stated in any primary source read. The repo's own estimate is "12-24 months, ESTIMATE" ([security-baseline.md](security-baseline.md) line 6), not a sourced figure.

## 2. Options

| Option | What it is | Who issues it | Fit for our buyers (owner-led, 10-100 staff, four markets) | Label |
|---|---|---|---|---|
| ISO/IEC 27001:2022 | Requirements for an ISMS with risk assessment and treatment; any size and sector; certification is optional and done by accredited certification bodies; all of clauses 4 to 10 apply to claim conformity | Accredited certification body | Internationally recognised; the regional regimes below are ISMS-style, so the same system is reused | UNVERIFIED (iso.org returned 403; snippets of [iso.org/standard/27001](https://www.iso.org/standard/27001) and [iso.org/standard/82875.html](https://www.iso.org/standard/82875.html)) |
| SOC 2 (Type 1 or Type 2) | An assurance report by a CPA on controls relevant to security, availability, processing integrity, confidentiality or privacy, against the AICPA Trust Services Criteria; Type 2 also tests operating effectiveness over a period | CPA firm, under AICPA standards | Recognised by US buyers; an attestation report, not a certification; no regional regulator found that names it | READ in part ([AICPA SOC 2 topic page](https://www.aicpa-cima.com/topic/audit-assurance/audit-and-assurance-greater-than-soc-2)); Type 1 and 2 difference UNVERIFIED ([AICPA SOC 2 guide listing](https://www.aicpa-cima.com/cpe-learning/publication/soc-2-reporting-on-an-examination-of-controls-at-a-service-organization-relevant-to-security-availability-processing-integrity-confidentiality-or-privacy), snippet) |
| Saudi NCA ECC-2:2024 plus CCC-2:2024 | Control catalogues; bind government bodies, CNI owners, operators and hosts, and cloud providers serving them, from inside or outside the Kingdom | NCA assessment (for providers, tied to CST registration) | Not binding for private non-CNI customers; large gap (Saudi national cybersecurity staff, SIEM, six-monthly penetration tests) | READ in [cmp-018](../compliance/cmp-018-nca-controls-applicability.md) sections 1, 2 and 4 (2026-12-16) |
| Saudi NCNICC-1:2025 | Controls for private non-CNI entities that the NCA notifies; small and medium set is 26 main controls | Binds the notified customer, not a certificate for us | What our Saudi customers may be held to; we must supply evidence for their mandatory items | READ in [cmp-018](../compliance/cmp-018-nca-controls-applicability.md) section 3 |
| UAE IA Regulation (TDRA) | Management and technical controls; mandatory for government and entities TDRA designates as critical; all other UAE entities are "highly" recommended to adopt it voluntarily | Compliance assessment; AWS calls its review an "attestation" | Voluntary for our buyers | READ ([AWS UAE IAR page](https://aws.amazon.com/compliance/UAE_IAR/)); supersession by a UAE Cybersecurity Council IA Standard v2.1 (Nov 2025) UNVERIFIED (one law-firm snippet) |
| Dubai ISR (DESC) | Minimum security requirements for Dubai government entities; Law 15 of 2024 extends DESC rules to critical non-government entities | DESC audit | Only if we sell to a Dubai government or critical entity | UNVERIFIED ([Dubai Law 15 of 2024](https://dlp.dubai.gov.ae/Legislation%20Reference/2024/Law%20No.%20(15)%20of%202024%20Concerning%20the%20Dubai%20Electronic%20Security%20Centre.html), snippet; version 3.x per press) |
| Qatar NIA certification (NCSA) | Certification against the National Information Assurance Policy under the NCSA compliance framework; accredited auditor, then an NCSA decision | NCSA after an accredited audit | Mandatory for government agencies; reach into the private sector reported as "adoption in all sectors" | Process READ ([Azure Qatar NIA page](https://learn.microsoft.com/en-us/azure/compliance/offerings/offering-qatar-nia), via [INF-017 fact sheet](../compliance/inf-017-in-country-hosting-fact-sheet.md) 2026-12-03); private-sector scope UNVERIFIED (policy text not read) |
| Egypt | Cloud First Policy (2024): cloud providers adopt security certificates issued by the Egyptian Supreme Cybersecurity Council; providers with in-country data centres register with NTRA | ESCC, NTRA | Whether it binds a foreign SaaS serving private firms is unknown | UNVERIFIED ([Digital Policy Alert summary](https://digitalpolicyalert.org/change/12348-cybersecurity-requirements-in-cloud-first-policy-2024), secondary) |

## 3. What customers and regulators require, by market

| Market | Private non-government customer (our segment) | Government or critical customer |
|---|---|---|
| Saudi Arabia | No NCA certificate required of us on the scope text read; a notified customer must meet NCNICC and may pass items to us by contract | ECC plus CCC bind us as provider (cmp-018 section 4); hosting in a CST-registered region (for example Google Cloud Dammam holds a CST Class C licence "based on an assessment by the National Cybersecurity Authority (NCA)" against ECC and CCC, READ, [Google Cloud KSA page](https://cloud.google.com/security/compliance/ksa)) |
| UAE | IA Regulation voluntary (READ, AWS page above) | IA Regulation mandatory for government and designated critical entities; Dubai ISR for Dubai government (UNVERIFIED) |
| Qatar | Unknown (UNVERIFIED) | NIA policy and certification; Azure Qatar Central holds NIA certification (READ, Azure page above) |
| Egypt | Unknown (UNVERIFIED) | Cloud First Policy certificates (UNVERIFIED) |

What buyers in our segment ask for in practice (a security questionnaire, an ISO certificate, a SOC report) was not found in any primary source: UNVERIFIED. GTM interviews can confirm it.

## 4. Recommendation

1. **First: ISO/IEC 27001:2022**, scope: the Seshna SaaS platform, its hosting, the gateway and the people who operate it. Reasons: recognised in all four markets and internationally; the regional regimes (NCA, UAE IA, Qatar NIA) are ISMS and control-catalogue regimes, so the risk assessment, Statement of Applicability and evidence are reused; a certificate is issued by an accredited body, which fits buyers who ask "are you certified".
2. **Later: one of the following, picked when its trigger occurs** (none is started now):
   - first Saudi government or CNI customer: NCA ECC plus CCC readiness (cmp-018 section 4);
   - first Qatar or UAE government or critical customer: NIA certification or UAE IA compliance;
   - first US or multinational buyer that asks for it: SOC 2 Type 2.
3. Do not call the product "ISO certified", "SOC 2 compliant" or "NCA compliant" in any text until the certificate or report exists (cmp-018 section 5 item 5).

## 5. Controls this choice drives (list only; no rows added)

ISMS-level items ISO/IEC 27001 asks for (clauses 4 to 10; UNVERIFIED wording, standard not read in full):
- ISMS scope and context statement.
- Information security policy and roles.
- Risk assessment and risk treatment plan; Statement of Applicability against Annex A.
- Supplier management for hosting, model providers and connectors.
- Awareness and training for everyone with production access.
- Documented evidence and records kept for audit.
- Internal audit and management review; corrective actions.

Technical and operational controls: already listed with their gaps in [cmp-018](../compliance/cmp-018-nca-controls-applicability.md) section 3 (gap column) and [security-baseline.md](security-baseline.md). Not copied here. Points that also serve the certification audit:
- Penetration test (SEC-016) as audit evidence.
- Incident response and notification (SEC-013, [incident-response.md](incident-response.md)).
- Access review export and MFA for all users.
- Log retention of at least 12 months.
- Backup restore tests.
- Vulnerability fix SLAs.

Rows in the partner's lane (infra, gateway, provisioning) need the partner's request (RULES 53).

Still open, outside the repo: auditor or certification-body engagement and evidence collection (tracked by the founder).

## 6. Sources (accessed 2026-12-17)

- ISO/IEC 27001 pages: https://www.iso.org/standard/27001 , https://www.iso.org/standard/82875.html (403 to our fetch; snippets only, UNVERIFIED).
- AICPA SOC 2: https://www.aicpa-cima.com/topic/audit-assurance/audit-and-assurance-greater-than-soc-2 (READ); SOC 2 guide listing https://www.aicpa-cima.com/cpe-learning/publication/soc-2-reporting-on-an-examination-of-controls-at-a-service-organization-relevant-to-security-availability-processing-integrity-confidentiality-or-privacy (snippet).
- Saudi NCA ECC, CCC, NCNICC: links and reads in [cmp-018](../compliance/cmp-018-nca-controls-applicability.md) (2026-12-16).
- Google Cloud KSA compliance (CST Class C, NCA assessment): https://cloud.google.com/security/compliance/ksa (READ).
- UAE IA Regulation, AWS page: https://aws.amazon.com/compliance/UAE_IAR/ (READ); UAE IA Regulation v1.1: https://government.ae/-/media/guidelines/Guidelines-2020/UAE-IA-Regulation-v11-1.pdf (not read).
- Dubai Law 15 of 2024 (DESC): https://dlp.dubai.gov.ae/Legislation%20Reference/2024/Law%20No.%20(15)%20of%202024%20Concerning%20the%20Dubai%20Electronic%20Security%20Centre.html (snippet, UNVERIFIED).
- Qatar NIA, Azure: https://learn.microsoft.com/en-us/azure/compliance/offerings/offering-qatar-nia (READ 2026-12-03 per INF-017); Google Cloud NIA: https://cloud.google.com/security/compliance/nia (snippet).
- Egypt Cloud First Policy: https://digitalpolicyalert.org/change/12348-cybersecurity-requirements-in-cloud-first-policy-2024 (secondary, UNVERIFIED).
