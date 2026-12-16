# CMP-018: do Saudi NCA cybersecurity controls apply to Seshna?

Plan ID: CMP-018. Owner: eldon. Date: 2026-12-16. Status: research draft, no decision. Market release: Saudi only (GOV-088).

**No lawyer has reviewed this file and nothing here is legal advice.** It reads the scope text of NCA documents. Whether a given fact puts us inside that text is for counsel (section 6).

Labels: **READ** (official NCA file read 2026-12-16; English unless marked Arabic), **UNVERIFIED** (not read, or our inference). The Arabic text of each NCA document prevails over the English.

## 1. Short answer

| Situation | What appears to bind | Who |
|---|---|---|
| Saudi customers are private, not critical national infrastructure (CNI), and we serve no government or CNI body | ECC and CCC do not bind us on their scope text | us |
| The same customer is a Saudi private company with 6+ staff (or SAR 3m+ revenue) and NCA has notified it | NCNICC-1:2025 binds the **customer**; its mandatory controls (for example MFA, logs, backups) cover systems it uses, including ours, and it may pass some to us by contract | customer |
| We have a Saudi private entity of that size and NCA notifies it | NCNICC binds that entity | us |
| We sell to one government body or CNI owner, operator or host | CCC provider controls **and** ECC bind us, even from outside the Kingdom | us |

Recommendation (ours, for the founders): do not sell to Saudi government or CNI customers until a separate ECC and CCC readiness decision; build the v1 baseline so it can meet the NCNICC small-and-medium set, which is what our 10-100 staff customers may be held to.

## 2. Documents and scope

| # | Document | Scope text (short) | Label |
|---|---|---|---|
| D1 | [ECC-2:2024, Essential Cybersecurity Controls](https://cdn.nca.gov.sa/api/files/public/upload/86e09090-44e4-481f-bc28-355673607654_ECC--2024-EN.pdf) ([page](https://nca.gov.sa/en/regulatory-documents/controls-list/ecc/)) | Government bodies and their companies, and private entities that own, operate or host CNI; others "strongly encouraged" | READ |
| D2 | [CCC-2:2024, Cloud Cybersecurity Controls](https://cdn.nca.gov.sa/api/files/public/upload/6d5408a3-d8e6-4e96-963b-2c7198e5b7c2_CCC-2-2024-EN-.pdf) ([page](https://nca.gov.sa/en/regulatory-documents/controls-list/ccc/)) | Tenants: the D1 population that uses or plans to use cloud. Providers: any provider serving such a tenant. Its definition of cloud computing covers SaaS, and a provider is anyone providing cloud services "either directly or indirectly" from data centres inside or outside the Kingdom | READ |
| D3 | [NCNICC-1:2025, controls for private entities without CNI](https://cdn.nca.gov.sa/api/files/public/upload/8087e55a-b9f8-444c-9d51-c619a76a9fe7_NCNICC-AR-.pdf) (Arabic; [second copy](https://cdn.nca.gov.sa/api/files/public/upload/721bed5c-5304-497c-a5ac-a92a049e6306_NCNICC-AR-.pdf); [NCA news, 2025-12-28](https://nca.gov.sa/ar/news/2086/)) | Large, medium and small private entities without CNI in the Kingdom **that the authority circulates it to** (notifies). Others are asked to use it as appropriate | READ (Arabic, our translation) |
| D4 | [DCC-1:2022, Data Cybersecurity Controls](https://cdn.nca.gov.sa/api/files/public/upload/1c2cfb9c-7788-4549-9f29-f337500f1787_Data-Cybersecurity-Controls-.pdf) | Government and CNI private entities; all physical and digital data | READ (scope) |
| D5 | [TCC-1:2021, Telework](https://cdn.nca.gov.sa/ar/telework_cybersecurity_controls-en.pdf) ([page](https://nca.gov.sa/en/regulatory-documents/controls-list/tcc/)) | Government and CNI private entities | READ (scope) |
| D6 | [CSCC-1:2019, Critical Systems](https://cdn.nca.gov.sa/ar/cscc-en.pdf) | Systems the owning or operating organisation deems critical. A newer version may exist (the NCA list page was empty) | READ (scope) |
| D7 | NCS-1:2020 National Cryptographic Standards (cited by D1, D2, D3) | Not read | UNVERIFIED |
| D8 | [OSMACC](https://nca.gov.sa/en/regulatory-documents/controls-list/osmacc/), [OTCC](https://nca.gov.sa/en/regulatory-documents/controls-list/otcc/), [e-commerce guidelines](https://nca.gov.sa/en/regulatory-documents/guidelines-list/cgec/), [managed SOC policy](https://nca.gov.sa/en/regulatory-documents/frameworks-and-standard-list/npmcoc/) | Not read. Our inference: social accounts and industrial control systems are not what our platform does | UNVERIFIED |

Data localisation: ECC-2 (old sub-control 4-2-3-3) and CCC-2 (old 2-3-P-1-10 and 1-11) **deleted** their in-Kingdom hosting clauses and point to NDMO at SDAIA (READ, update annexes of D1, D2). NDMO rules are not read; see [cmp-019 Saudi review](cmp-019-saudi-ai-and-hosting-rules.md) row A6. Two in-Kingdom points remain: ECC 4-1-3-2 (managed security operations centres using remote access must be wholly in the Kingdom) and CCC 1-4-P-1-1 (cybersecurity posts in the provider's in-Kingdom data centres held by Saudi nationals).

## 3. NCNICC: what our typical customer may have to do

Categories follow the Monsha'at definitions (D3, pages 5 and 7):

| Category | Size | Mandatory set, once notified |
|---|---|---|
| A, large | more than 250 full-time staff, or more than SAR 200m revenue | 3 domains, 22 subdomains, 65 main controls |
| B, small and medium | 6 to 249 full-time staff, or SAR 3m to 200m revenue | 1 domain (defence), 13 subdomains, 26 main controls |

Companies below both floors are not in either category. For category B the governance domain, penetration testing (2-11), web application protection (2-15) and the third-party and cloud domain (3) are recommended only (D3, pages 14-25). The NCA may add controls for a particular entity.

Mandatory category B items and where we stand. "Planned" means a design line exists in the repo; nothing below is a statement that it is built.

| NCNICC area (B mandatory) | What Seshna must give the customer | Current repo position | Gap |
|---|---|---|---|
| 2-1 asset inventory | Nothing beyond listing our service | Customer's own duty | none for us |
| 2-2 identity: password login, MFA for remote access, least privilege, segregation of duties, periodic access review | MFA for every user, roles, duty separation, an access review report | [security-baseline](../security/security-baseline.md) rows 1, 3: MFA available to tenants, enforced for owner/admin (G3); SEC-005 done | NCNICC wants MFA for remote access generally: let a tenant enforce it for all users; add a tenant access-review export |
| 2-3 system protection, clock synchronisation | Anti-malware and hardened defaults on our side; one accurate time source | baseline rows 9, 12; a synchronised UTC clock is required for signing ([ADR-0042 review](../security/adr-0042-security-review.md)) | no time source named (D3 accepts SASO's, among others) |
| 2-4 email protection incl. SPF, DKIM, DMARC | SPF, DKIM and DMARC on any domain we send from, including on a customer's behalf | Customer email goes through the customer's own provider, with SPF, DKIM and DMARC as their go-live items ([ADR-0081](../decisions/ADR-0081-email-sending-connector.md)); our notification sender is not chosen ([hosting-rules](../security/hosting-rules.md)) | SPF, DKIM, DMARC on our own notification domain |
| 2-5 network: firewalls, secure wireless | Ours: firewalls, gateway | threat-model (WAF planned, T16) | provider not chosen (INF-001) |
| 2-6 mobile devices and BYOD | Our staff device rules; customer's own | [access-policy](../security/access-policy.md) Devices row covers founders' machines; no mobile or BYOD rule | mobile and BYOD rule |
| 2-7 data protection, secure disposal | Classification, per-tenant deletion | [data-classification](../security/data-classification.md), [data-retention](../security/data-retention.md), baseline row 13 | planned |
| 2-8 encryption at rest and in transit | Both | baseline row 5 | matches. NCS basic level is mandatory for A, recommended for B; not read |
| 2-9 backups with tested restore | Periodic backups and restore test | baseline row 7 (G3) | planned |
| 2-10 vulnerability management, incl. external applications | Patching, scanning of internet-facing apps, severity-based fixes | baseline row 9; SLAs TBD | set SLAs; external scanning |
| 2-12 event logs | Security event logs and audit trail, exportable to the customer | baseline rows 4, 8; retention TBD | set retention (ECC asks at least 12 months, D1 2-12-3-5; D3 states no period in the controls read) |
| 2-13 incidents: **report to the NCA, share information** | Timely notice to the tenant with the facts it needs to report | [incident-response](../security/incident-response.md) step 6; SEC-013 todo | add NCA as a named path for Saudi tenants; deadline not found in D3 |
| 2-14 physical security | Provider's data centre evidence | hosting not chosen | ask in INF-001 |

Category A customers would also need, among other items, contracts with us covering confidentiality and incident communication (3-1-1), classification before cloud hosting and return of data in a usable form at exit (3-2-1-1), separation of their environment from other tenants (3-2-1-2), a licensed managed SOC subscription (2-12-1-2) and Saudi nationals heading their cybersecurity function (1-1-2). Our per-tenant site and database (baseline row 2) and tenant export (row 13) answer most of the cloud items.

## 4. If we take a government or CNI customer: CCC plus ECC

CCC says providers inside or outside ECC scope must meet both ECC and CCC (D2, implementation rule 2). CCC has 37 provider main controls and 94 sub-controls; which are mandatory varies with the data classification level (1 top secret to 4 public). On our reading of annex A, table 2, all are mandatory at levels 1 to 3; at level 4 several are optional (among them 1-3-P-1, 1-4-P-1 and 2, 2-11-P-1 and the advanced cryptography sub-control 2-7-P-1-1) and 2-3-P-1-9 does not apply. The table's footnote markers look numbered one off from their texts, including one on a level 3 cell, so counsel should confirm. Summary by family:

| Family | What it asks of us (examples) | Today | Size of gap |
|---|---|---|---|
| Governance (ECC 1; CCC 1-1 to 1-5) | A cybersecurity function independent of IT (ECC 1-2-1); **all cybersecurity posts filled by full-time Saudi professionals** (ECC 1-2-2); risk register; change management; staff vetting | Two founders; separation of duties recorded as weak (threat model) | **Large**: needs Saudi hires |
| Assets, identity, system protection (CCC 2-1 to 2-3) | MFA for privileged users and offered to tenants; tenant approval before we access their assets; endpoint detection; full separation between tenants; isolated community cloud for government and CNI | JIT support access with tenant notice; per-tenant site | Medium; community-cloud isolation not designed |
| Network (2-4) | Monitoring, DDoS protection, separate delivery, management and corporate networks | Not designed (no provider) | Medium |
| Data, cryptography, keys (2-6, 2-7, 2-15) | Advanced level of NCS-1:2020 (optional at level 4); key ownership and recovery; no production data outside production without masking | [secrets-management](../security/secrets-management.md), hosting-rules production-data line | Medium; NCS not read |
| Backup, vulnerability, testing (2-8 to 2-10) | External components assessed monthly, internal quarterly; **penetration test every six months** | One test planned at G3 (SEC-016) | Medium (cost) |
| Logs and incidents (2-11, 2-12) | SIEM with continuous monitoring; protected logs; 12 months retention; tell the tenant of incidents in real time; report to the NCA | Alerts planned (row 8) | Large |
| Physical, web, development, media (2-13, 2-14, 2-16, 2-17) | Data-centre controls; secure development and protected test data | Baseline rows 10-12 | Small to medium |
| Resilience (3-1) | Disaster recovery and continuity procedures | Backups only | Medium |
| Third parties (ECC 4-1; CCC 4-1) | Supplier security documentation and risk management (includes model and hosting providers); managed SOC in the Kingdom | Processor list empty | Medium |

## 5. What to do now (no new plan rows; inputs to existing ones)

1. INF-001 (partner): ask each shortlisted provider for its CCC compliance evidence, CST registration and NCA-relevant in-Kingdom options.
2. SEC-013: add NCA incident reporting for Saudi tenants next to PDPL.
3. Security baseline and SEC-016 owners: log retention of at least 12 months is the safe default for Saudi tenants; SPF, DKIM, DMARC; clock source.
4. Sales and Discovery: before a Saudi sale, record whether the customer is a government body or owns, operates or hosts CNI, and whether it has been notified under NCNICC.
5. Do not describe the product as "NCA compliant" in any customer or public text. No assessment has been made.

## 6. Counsel to confirm (open: Q-894)

1. Is a company established outside Saudi Arabia, serving only private non-CNI Saudi customers, bound by any NCA control set?
2. How does an entity learn it is within NCNICC: individual notice, a general circular, or publication? Is a controls list alone a circular?
3. Do the CNI definition or sector lists catch any expected customer segment, and does serving a CNI company's non-critical business (or its affiliate) pull us into CCC?
4. If we serve one in-scope tenant, does CCC apply to the whole service or only to that tenant's environment?
5. Do CCC and ECC Saudi-national posts apply to a foreign provider's staff abroad?
6. NDMO localisation rules for government and CNI data, and CST registration (also [counsel scope](../legal/counsel-scope-of-work.md) Q19 and LEG-011).
7. Incident reporting deadline and channel to the NCA, and whether a processor reports or only the customer.
8. Does the Arabic text of D1 to D3 change any reading above?

## 7. Related earlier notes to correct later

[country-matrix.md](country-matrix.md) K18, [vendor-certification.md](vendor-certification.md) row 4 and [03-regulations.md](../research/03-regulations.md) K18 mark NCA applicability UNVERIFIED and do not mention NCNICC. This file adds it; they are not edited here.
