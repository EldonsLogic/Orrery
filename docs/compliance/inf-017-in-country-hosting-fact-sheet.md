# In-country hosting provider fact sheet: KSA, UAE, Egypt, Qatar

Plan ID: INF-017
Date: 2026-12-02
Status: draft research, no decision

Input to INF-001 (hosting decision). This sheet chooses nothing, ranks nothing and recommends nothing. Not legal advice; every legal point needs counsel (LEG-003). Product context: a multi-tenant SaaS ERP holding company accounting, payroll and e-invoicing data for owner-led companies in the four phase-1 markets ([ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md)). Existing repo notes: [data-protection-and-residency.md](../compliance/data-protection-and-residency.md), [hosting-rules.md](../security/hosting-rules.md), [qatar-research.md](../compliance/qatar-research.md), [egypt-research.md](../compliance/egypt-research.md).

## How to read the evidence tags

Access date for every URL below: 2026-12-02.

- **[P]** a regulator, government, standards-body or provider page was read in this session (or its text was extracted and read locally).
- **[S]** secondary: a law-firm note or article, trade press, vendor marketing, an aggregator, or a fact seen only in a search-result summary. "(page read)" means the secondary page itself was read; "(search summary)" means the page body was not read and the source page for the specific fact was not confirmed. Treat all [S] as a lead to confirm.
- **UNVERIFIED** no source found. Two sub-cases, always named in the cell: *tried, unreadable* (page refused or empty) and *not researched*. Nothing under this tag may enter the product or a contract.

Fetch limits met: sdaia.gov.sa, uaelegislation.gov.ae, several Oracle marketing pages, DataCenterDynamics and the Egyptian MCIT site refused automated access (HTTP 403, rejected or reset); stc Cloud, the NCSA site and Al Meezan returned no text; the AWS and Azure interactive per-region matrices did not render, so static documentation tables (service endpoint pages, region lists) were used instead where they loaded. A research limit is not evidence that a fact is false.

## 1. Cross-country legal frame in one paragraph

Hosting in-country is a repo decision (ADR-0006, `hosting-rules.md`), not something this sheet shows to be legally required for a private-sector ERP in any of the four countries. What the sources read do show: KSA keeps strict localisation for government data and (via sector regulators) financial institutions, and treats personal-data export as a regulated transfer; Egypt requires a regulator licence or permit to move personal data out of the country; the UAE and Qatar regulate personal-data transfers but, in the sources read, do not forbid them; the UAE has a health-data localisation law. Residency may still be demanded by customer contracts, banks or government buyers (question 3 below).

## 2. Saudi Arabia (KSA)

### 2.1 Rules bearing on hosting

| # | Rule | Source | Tag |
|---|---|---|---|
| K1 | Personal Data Protection Law (PDPL), Article 29: transfer of personal data outside the Kingdom is allowed only under conditions; regulator SDAIA. | https://insightplus.bakermckenzie.com/bm/data-technology/saudi-arabia-updates-data-transfer-regulations-and-introduces-the-first-set-of-standard-contractual-clauses ; https://www.kslaw.com/insights/articles/international-personal-data-transfers-under-saudi-arabias-data-protection-law | [S] |
| K2 | Regulation on Personal Data Transfer outside the Kingdom, updated version in force from its publication on 2024-09-01, with first Standard Contractual Clauses; minimum-necessary data; a pre-transfer risk assessment; SDAIA risk-assessment guideline reported 2025-02. | same two URLs | [S] |
| K3 | SDAIA has not disclosed a list of countries deemed adequate (per commentary). | https://insightplus.bakermckenzie.com/bm/data-technology/saudi-arabia-updates-data-transfer-regulations-and-introduces-the-first-set-of-standard-contractual-clauses (search summary) | [S] |
| K4 | Official SDAIA text of PDPL Article 29 and the 2024 transfer regulation was not read. Proposed PDPL amendments on storage abroad were mentioned in a search result; adoption status unknown. | sdaia.gov.sa refused access (tried, unreadable); amendments lead: https://ae.linkedin.com/in/mihir-patel01 (low-quality source) | UNVERIFIED |
| K5 | NCA Cloud Cybersecurity Controls CCC-2:2024 apply to cloud providers (CSPs) and their tenants (CSTs). In-scope tenants: government agencies (inside or outside the Kingdom) and private entities that own, operate or host Critical National Infrastructure. Providers serving only private entities that are not CNI and no in-scope tenant are listed as outside scope. The Arabic text is binding. | https://cdn.nca.gov.sa/api/files/public/upload/6d5408a3-d8e6-4e96-963b-2c7198e5b7c2_CCC-2-2024-EN-.pdf (scope section) | [P] |
| K6 | CCC-2:2024 Annex D records that subcontrols 2-3-P-1-10 and 2-3-P-1-11 ("provide cloud computing services from within the Kingdom", covering storage, processing, disaster recovery, monitoring and support) were deleted; "controls related to data localization have been transferred ... to the National Data Management Office (NDMO) at SDAIA", and entities must consult NDMO on localisation before acting. | same PDF, Annex D (Table 6) | [P] |
| K7 | CCC-2:2024 defines data classification Levels 1 to 4 (top secret, secret, confidential, public) following the national classification. | same PDF | [P] |
| K8 | Whether the SaaS company or its tenants fall under CCC (CNI-owning customers, government customers) depends on the customer base, not on the product. | derived from K5 | UNVERIFIED (counsel) |
| K9 | CST Cloud Computing Services Provisioning Regulations: decision 506/1445, dated 2023-10-08. The page gives no class definitions; the PDF was not retrieved. | https://cst.gov.sa/en/RulesandSystems/RegulatoryDocuments/Pages/CCRF.aspx | [P] |
| K10 | Cloud providers must register with CST and obtain a class designation (A, B or C per this source); for government-agency data "localisation is exclusive: all data must remain within Saudi Arabia, subject only to narrow law-based exceptions". Financial-institution data hosted offshore needs prior Saudi Central Bank approval. No separate rule for private-sector non-personal data is stated. | https://www.morganlewis.com/blogs/sourcingatmorganlewis/2026/03/saudi-arabia-cloud-compliance-part-1-data-residency-and-contractual-expectations (dated 2026-03-27, page read) | [S] |
| K10a | CST regulations reportedly bar transfer of public-sector data abroad and require consent of both CST and the customer before a provider moves any data out of Saudi Arabia. | https://resourcehub.bakermckenzie.com/en/resources/global-data-and-cyber-handbook/emea/saudi-arabia/topics/data-localization-and-regulation-of-non-personal-data (search summary) | [S] |
| K10b | NDMO/SDAIA localisation rules that K6 points to (and the National Data Governance Policy) were not read; this is the main KSA gap. | | UNVERIFIED (not researched at source) |
| K11 | Class meaning as reported by a vendor: Class A public data; Class B public and confidential; Class C up to top secret for individuals, private, non-profit and government sectors; a separate "Qualifying" category. | https://www.huaweicloud.com/intl/en-us/securecenter/compliance/compliance-center/ksa-classc.html (search snippet; the FAQ page itself did not load) | [S] |
| K12 | A "Class D" appears in no source read. | | UNVERIFIED |
| K13 | CST registry on 2023-11-15: 30 registered providers, 17 in Category C; Google Cloud joined SAP, Oracle, Alibaba Cloud, Cloud4C and Huawei Cloud as global providers in Category C. | https://www.cst.gov.sa/en/media-center/news/CST-announces-an-increase-in-the-number-of-global-cloud-computing-service-providers-in-the-Kingdom-t | [P] |
| K14 | Current full CST registry (including AWS, Microsoft, stc/SCCC, Mobily) was not readable. | cst.gov.sa registry pages returned 404 or no table | UNVERIFIED (tried, unreadable) |

### 2.2 Providers with an in-country region or data centre

Common blocker check: none of the sources read states a local-company requirement for AWS, Microsoft, Oracle, Huawei or Alibaba. Sign-up rules per provider are UNVERIFIED unless stated.

**AWS, Saudi Arabia region (city not stated)**
- Launch: announced, "on track to launch in December 2026", investment over USD 5.3 billion. https://www.aboutamazon.com/news/aws/aws-cloud-region-saudi-arabia (published 2026-08-31) [P]. Not live as of the AWS endpoint docs read on 2026-12-02: no Saudi region code appears in the region table (https://docs.aws.amazon.com/general/latest/gr/rande.html) nor on the RDS, EKS or KMS endpoint pages [P]. Zones at launch: three per a search result [S]: https://www.zawya.com/en/press-release/aws-to-launch-first-cloud-infrastructure-region-in-the-kingdom-of-saudi-arabia-by-december-2026-473490.
- Region name, city, CST class, NCA: UNVERIFIED (not published in sources read). MySQL/MariaDB (RDS), Kubernetes (EKS), KMS: no Saudi endpoints exist yet [P]; launch services UNVERIFIED (AWS says core services are "included in all Region launches" generically: https://aws.amazon.com/about-aws/global-infrastructure/regions_az/ [P]).

**Microsoft Azure, Saudi Arabia East**
- Eastern Province, three availability zones, "will be available to customers in November 2026" (announcement 2026-08-31). GA confirmation on or before 2026-12-02 not found, UNVERIFIED. https://news.microsoft.com/source/emea/2026/08/microsoft-announces-saudi-arabia-east-datacenter-region-will-be-available-in-november-2026/ [P]
- Azure region list: Saudi Arabia East, Dammam, 3 availability zones, flagged "coming soon" (legend: "in preview"); https://learn.microsoft.com/en-us/azure/reliability/regions-list [P]. So not GA on the page read.
- Azure Database for MySQL flexible server: Saudi Arabia East not listed (https://learn.microsoft.com/en-us/azure/mysql/flexible-server/overview) [P]. AKS, Key Vault HSM, CST class, certifications, sales restrictions: UNVERIFIED (not researched at source).

**Google Cloud, Dammam (me-central2)**
- Launched November 2023 per a Google blog seen in search (https://cloud.google.com/blog/products/identity-security/google-cloud-expands-services-in-saudi-arabia-delivering-enhanced-data-sovereignty-and-ai-capabilities) [S].
- Certification: CST "Class C license (covering Qualifying, Class A, B, and C licenses)". https://docs.cloud.google.com/docs/dammam-region-access [P]. Also https://www.cst.gov.sa/en/media-center/news/CST-announces-an-increase-in-the-number-of-global-cloud-computing-service-providers-in-the-Kingdom-t [P]
- Buying blocker: with a KSA billing address "you are required to purchase ... through CNTXT" (Google's exclusive reseller in the region); Dammam access is for KSA-based customers signed up through CNTXT; non-KSA billing accounts need Invoiced Billing. https://docs.cloud.google.com/docs/dammam-region-access [P]. Sovereign options (Sovereign Controls Foundation/Advanced, KSA Data Boundary) are named on the same page [P].
- Zones a, b, c: https://docs.cloud.google.com/compute/docs/regions-zones [P] (row from an extract of a truncated page). VM: Compute Engine in me-central2 per that page.
- Managed MySQL: Cloud SQL lists me-central2 (Dammam), https://docs.cloud.google.com/sql/docs/mysql/locations [P]. KMS: me-central2 listed with Cloud HSM and Cloud EKM both "Yes", https://docs.cloud.google.com/kms/docs/locations [P]. GKE in Dammam: the GKE doc read does not enumerate regions, UNVERIFIED (Google says new regions generally offer GKE: https://cloud.google.com/about/locations [P], generic).

**Oracle Cloud Infrastructure, Riyadh (me-riyadh-1) and Jeddah (me-jeddah-1)**
- Both listed in the commercial region table, one availability domain each (Oracle: new geographies launch with one AD): https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm [P]; the table has no status or date column. Opening dates (Jeddah February 2020, Riyadh mid-2024, sources differ): search summary, source page not identified [S].
- CST Class C reported by Oracle (page itself returned 403): https://blogs.oracle.com/cloud-infrastructure/post/oci-achieves-cst-class-c-in-saudi-arabia [S]; CST names Oracle in Category C [P] (K13).
- Managed MySQL/MariaDB (MySQL HeatWave), Kubernetes (OKE), Vault/HSM, sign-up rules: UNVERIFIED.

**Huawei Cloud, Riyadh**
- CST Class C granted to the Riyadh region: https://www.huaweicloud.com/intl/en-us/securecenter/compliance/compliance-center/ksa-classc.html [P]. Opened 2023, hosted in an stc center3 facility: https://datacenterdynamics.com/en/news/huawei-to-host-saudi-cloud-region-in-center3-data-center/ [S].
- Managed database, Kubernetes, KMS/HSM, sign-up rules: UNVERIFIED.

**Alibaba Cloud, Riyadh (via the SCCC joint venture with stc)**
- CST Category C: [P] (K13). Riyadh region live from 2022 as a partner-operated region: https://vision2030.ai/sectors/technology/saudi-arabia-cloud-regions/ [S] (aggregator, low weight).
- All service, certification and sign-up facts: UNVERIFIED.

**stc / SCCC (local telco cloud)**
- stc offers sovereign cloud on Oracle Alloy: https://www.oracle.com/sa/news/announcement/blog/stc-offer-sovereign-cloud-services-in-saudi-arabia-with-oracle-alloy-2024-04-23/ (search snippet; page returned 403) [S].
- CST class, certifications, managed database, Kubernetes, KMS/HSM, sign-up rules: UNVERIFIED (https://cloud.stc.com.sa returned no text).

**Mobily, Zain KSA, other local clouds:** no standalone cloud platform confirmed; UNVERIFIED.

## 3. United Arab Emirates (UAE)

### 3.1 Rules bearing on hosting

| # | Rule | Source | Tag |
|---|---|---|---|
| U1 | Federal Decree-Law 45 of 2021 (PDPL): Article 22 permits transfers abroad to jurisdictions with adequate protection (list to be approved by the UAE Data Office); Article 23 covers transfers without adequacy on stated grounds (e.g. explicit consent, contract necessity). One commentator notes no contractual-safeguards route. | https://www.dlapiperdataprotection.com/index.html?c=AE&t=transfer ; https://www.trade.gov/market-intelligence/united-arab-emirates-allows-cross-border-data-flows-personal-data ; https://www.twobirds.com/en/insights/2021/uae/how-does-the-new-uae-federal-decree-law-on-personal-data-protection-compare-against-the-gdpr | [S] |
| U2 | As of 2025-01-06 the executive regulations had not been published and the Data Office "has not yet been established" (page last modified 2025-01-27, page read). | https://www.dlapiperdataprotection.com/index.html?c=AE&t=transfer | [S] |
| U2a | Status of the executive regulations and the Data Office on 2026-12-02: not found. | | UNVERIFIED (not researched beyond one search) |
| U3 | Official text of the PDPL was not read. | uaelegislation.gov.ae returned HTTP 403 | UNVERIFIED (tried, unreadable) |
| U4 | Federal Law 2 of 2019 (ICT in health fields), Article 13: health data may not be transferred outside the UAE except as exempted; exceptions broadened by Ministerial Resolution 51 of 2021. Relevant to health-sector tenants and any health data in HR records. | https://www.bakermckenzie.com/-/media/files/insight/publications/2019/03/bmham-client-alert--uae-issues-law-to-protect-health-data-and-restrict-its-transfer-outside-the-country--march-2019_updated.pdf?la=en ; https://cms.law/en/are/legal-updates/uae-health-data-new-data-transfer-permissions | [S] |
| U5 | Abu Dhabi Department of Health imposes data localisation on licensed healthcare entities (not general business). | https://insightplus.bakermckenzie.com/bm/data-technology/uae-abu-dhabi-department-of-health-requires-licensed-entities-to-comply-with-strict-data-localization-requirements | [S] |
| U6 | A general UAE law forcing private-sector accounting or payroll data to stay in-country: none found in the sources read. | | UNVERIFIED (absence not proven) |
| U7 | DIFC (Data Protection Law 5 of 2020), ADGM (Data Protection Regulations 2021), UAE Information Assurance Regulation, emirate cloud policies, UAE e-invoicing accredited-provider hosting duties: not researched. | | UNVERIFIED |

### 3.2 Providers with an in-country region or data centre

**AWS, Middle East (UAE), me-central-1**
- GA: region "Middle East (UAE) | me-central-1" is in the AWS endpoint table [P] (https://docs.aws.amazon.com/general/latest/gr/rande.html). Three availability zones, second Middle East region after Bahrain: https://aws.amazon.com/blogs/aws/now-open-aws-region-in-the-united-arab-emirates-uae (search summary, body not read) [S].
- Managed MySQL/MariaDB: RDS endpoint rds.me-central-1.amazonaws.com listed (https://docs.aws.amazon.com/general/latest/gr/rds-service.html) [P]; engine types (MySQL, MariaDB) not stated there, UNVERIFIED. Kubernetes: EKS endpoints listed (https://docs.aws.amazon.com/general/latest/gr/eks.html) [P]. KMS: kms.me-central-1 listed (https://docs.aws.amazon.com/general/latest/gr/kms.html) [P]; CloudHSM: not researched. VM: EC2 not checked, UNVERIFIED.
- Launch date, city, certifications (ISO 27001, Dubai ISR, UAE IAR), sign-up rules for non-UAE companies: UNVERIFIED (not researched at source).

**Microsoft Azure, UAE North and UAE Central**
- Region list (https://learn.microsoft.com/en-us/azure/reliability/regions-list) [P]: UAE North, Dubai, 3 availability zones, paired with UAE Central; UAE Central, Abu Dhabi, no zones, carries a restricted-access icon ("restricted to support specific customer scenarios"). So UAE North is the generally open region; UAE Central is restricted.
- Azure Database for MySQL flexible server lists UAE North (zone-redundant HA yes) and UAE Central (zone-redundant HA no): https://learn.microsoft.com/en-us/azure/mysql/flexible-server/overview [P]. AKS, Key Vault HSM, certifications, non-UAE sign-up rules: UNVERIFIED (not researched at source).
- Core42 runs a sovereign public cloud built on Azure inside the UAE: https://news.microsoft.com/en-xm/2025/05/27/microsoft-and-core42-present-comprehensive-whitepaper-on-the-critical-role-of-sovereign-public-clouds-in-the-ai-era/ (search summary) [S].

**Oracle Cloud, Dubai and a second UAE region**
- Region table lists UAE East (Dubai) me-dubai-1 and UAE Central (Abu Dhabi) me-abudhabi-1, one availability domain each, no status column: https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm [P]. Oracle calls Dubai the first of two planned UAE regions (search summary; page returned 403): https://blogs.oracle.com/cloud-infrastructure/why-customers-in-the-uae-are-moving-regulated-workloads-to-oracle-cloud [S]. Launch dates: UNVERIFIED. Oracle publishes an advisory on the UAE health data law: https://oracle.com/a/ocom/docs/oci-uae-health-data-law-advisory-v2.pdf [S].
- Managed MySQL (HeatWave), OKE, Vault/HSM, certifications, sign-up rules: UNVERIFIED (not researched at source).

**Core42 (G42 group) sovereign cloud and e& / du telco clouds**
- Core42 offers Sovereign Public Cloud (on Azure), Sovereign Private Cloud (OpenShift based) and Signature Private Cloud; ISO 27001, SOC 2 and HIPAA listed by an AMD partner page; data in G42-owned UAE facilities: https://www.amd.com/fr/products/accelerators/instinct/eval-request/core42.html ; https://www.redhat.com/en/about/press-releases/red-hat-and-core42-set-standard-sovereign-ai-infrastructure [S] (weak sources).
- e& markets Core42-powered sovereign AI compute: https://prodnew.etisalat.ae/en/enterprise-and-government/ai-solutions/sovereign-ai-compute.html [S]. du sovereign cloud: only a headline seen ("Ooredoo and du launch sovereign clouds in Qatar and UAE", https://developingtelecoms.com/telecom-technology/telecom-cloud-virtualization/18727-ooredoo-and-du-launch-sovereign-clouds-in-qatar-and-uae.html.md) [S].
- Managed database, KMS/HSM, SME self-service sign-up for foreign companies: UNVERIFIED.

**Others (Alibaba Cloud and Huawei Cloud UAE, Khazna as data-centre operator, Google Cloud UAE):** not researched; UNVERIFIED.

## 4. Egypt

### 4.1 Rules bearing on hosting

| # | Rule | Source | Tag |
|---|---|---|---|
| E1 | Personal Data Protection Law 151 of 2020, Article 14: transfer abroad is prohibited unless the destination gives protection no lower than the Law and a licence or permit is obtained from the Personal Data Protection Centre (PDPC); Article 15 lists exceptions that involve the data subject's direct consent in listed cases such as medical care, legal claims and public interest (exact structure of Article 15 not confirmed). | https://www.dlapiperdataprotection.com/index.html?t=law&c=EG (last modified 2026-02-13, page read) | [S] |
| E2 | Regulator: PDPC under the Minister of Communications and IT (Article 19); fee caps in Article 26 (licences up to EGP 2,000,000; permits up to EGP 500,000); decisions within 90 days, silence is rejection. | same | [S] |
| E3 | Executive Regulations: Ministerial Decision 816 of 2025, issued 2025-11-01, made public 2025-12-25; enforcement from 2026-11-01 (CMS) or 2026-10-31 (Clyde & Co). A search summary of Chambers gives the number as "81 of 2025": conflict, 816 is the figure on the two pages read. | https://cms.law/en/are/legal-updates/egypt-s-pdpl-executive-regulations-issued-one-year-compliance-countdown-begins (modified 2026-09-24, page read); https://www.clydeco.com/en/insights/2026/01/egypt-regulatory-update-on-data-privacy (2026-01-21, page read); https://chambers.com/articles/a-first-look-at-egypt-s-personal-data-protection-executive-regulations (search summary) | [S] |
| E4 | The Regulations operate a licensing regime for most controllers and processors and a licence or permit for transfers outside Egypt, including to cloud environments; review period 90 working days (CMS). Reported fee 50 percent of the controller licence fee and article number "Article 16": search summary only, source page not identified. PDPC guidance on transfers still expected (search summary). | CMS and Clyde pages above (page read) | [S] |
| E5 | The enforcement date has passed on 2026-12-02. Whether the PDPC is issuing licences and permits in practice, and the current list of approved destinations: not found. | | UNVERIFIED (not researched beyond one search) |
| E6 | Egyptian Tax Authority e-invoice and e-receipt: a pre-clearance model; no rule that invoice data be stored or hosted in Egypt found. | https://vatit.com/e-invoicing-guide/egypt/ ; https://www.avalara.com/us/en/vatlive/country-guides/africa-and-middle-east/egypt-vat/egyptian-e-invoicing.html | [S], absence of a hosting rule UNVERIFIED |
| E7 | Central Bank of Egypt cloud rules, ITIDA/NTRA cloud policy, "books kept in Egypt" rules for accounting records: not researched. | | UNVERIFIED |

### 4.2 Providers with an in-country region or data centre

No hyperscaler region in Egypt was found. The AWS endpoint table lists none (https://docs.aws.amazon.com/general/latest/gr/rande.html [P]); the Azure region list and geographies page list none (https://learn.microsoft.com/en-us/azure/reliability/regions-list [P]); Google's regions-zones page lists none (https://docs.cloud.google.com/compute/docs/regions-zones [P], extract of a truncated page); Oracle's region table lists none (https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm [P]). **Local and regional clouds in Egypt were not researched individually**; the findings below come from one extended search.

- Microsoft and Telecom Egypt: a 2019 agreement extended Microsoft's network to Egypt (a point of presence, not a region): https://news.microsoft.com/2019/02/27/microsoft-collaborates-with-telecom-egypt-to-extend-its-global-cloud-network-to-egypt/ [S].
- Khazna Data Centers and Benya Group: agreement (2023-11-19) for a 25 MW hyperscale data centre at Maadi Technology Park, USD 250 million combined; status at signing "prepare to break ground"; operating status UNVERIFIED. https://khaznadatacenters.com/press-release/khazna-data-centers-and-benya-group-ink-historic-deal-to-establish-egypts-first-premier-hyper-scale-data-center-during-cairo-ict-2023/ [P]. This is a data-centre operator, not a cloud with managed services.
- Government cloud data centre (inaugurated; government use) and planned hyperscale zones (Heca Data MoU, a Hassan Allam data-centre licence): https://www.datacenterdynamics.com/en/news/egypt-launches-govt-cloud-computing-data-center/ ; https://www.datacenterdynamics.com/en/news/heca-data-plans-integrated-zone-for-hyperscale-data-centers-in-egypt/ (snippets only) [S]. Not commercial regions.
- Local telco and hosting clouds (Telecom Egypt/WE, Vodafone, Orange Business, Raya, Egypt Cloud, others): not researched. City, status, certifications, managed MySQL/MariaDB, Kubernetes, KMS/HSM, VM, foreign-buyer rules: all UNVERIFIED (not researched).

## 5. Qatar

### 5.1 Rules bearing on hosting

| # | Rule | Source | Tag |
|---|---|---|---|
| Q1 | Law 13 of 2016 (Personal Data Privacy Protection), Article 15: transfers are not banned; a controller may restrict flows only where processing breaches the law or would seriously harm the data subject, per summaries. Enforcement by the National Cyber Security Agency (NCSA); one source names its division "National Cyber Governance and Assurance Affairs". Article text and the regulator's exact name not read. | https://www.dlapiperdataprotection.com/index.html?c=QA&t=law ; https://www.pwc.com/m1/en/services/consulting/technology/cyber-security/documents/pwc-data-privacy-book-qatar-english.pdf (search snippets) | [S] |
| Q2 | Cloud First Policy (MCIT, P005 v1.0.0, April 2024) applies to government agencies only; requires a five-level classification (C0 public to C4 national security) aligned with the National Information Assurance (NIA) policy; C4 is exempt from the cloud policy; it says "endorsed CSPs ... passed Qatar's data residency, security and operational requirements" without naming them in the text read. It reads with the NIA Policy and the NCSA Cloud Security Policy. | https://hukoomi.gov.qa/-/media/df/assets/documents/p005_cloudfirst_v100_en_0.pdf | [P] |
| Q3 | NCSA Cloud Security Policy and the NIA text: named in Q2, not read. | NCSA site returned no text | UNVERIFIED |
| Q4 | NCSA National Data Classification Policy launched May 2023, scope government and vital sectors. | https://www.qna.org.qa/en/News-Area/News/2023-05/06/0027-ncsa-due-to-launch-national-data-classification-policy | [S] |
| Q5 | Qatar Central Bank cloud computing regulation (2024) and data rules apply to QCB-licensed entities (residency and cross-border), not to a general SME. | https://services.google.com/fh/files/misc/google_cloud_user_guide_to_qcb_cloud_computing_regulation.pdf (snippet) ; repo note qatar-research.md | [S] |
| Q6 | A general in-country hosting duty for private-sector SaaS: none found. "Books in Qatar" rule for cloud accounting systems: not researched. | | UNVERIFIED |

### 5.2 Providers with an in-country region or data centre

**Microsoft Azure, Qatar Central (Doha)**
- Launch announced 2022-08-31, "available today"; hosted in a MEEZA data centre (location detail [S]: https://datacenterdynamics.com/en/news/new-microsoft-occupied-meeza-data-center-inaugurated-in-doha-qatar). https://news.microsoft.com/en-xm/2022/08/31/microsoft-opens-first-global-datacenter-region-in-qatar-bringing-new-opportunities-for-a-cloud-first-economy/ [P]
- Certification: NCSA National Information Assurance certification; Qatar Central is listed in scope, certificate valid three years with annual maintenance audit. https://learn.microsoft.com/en-us/azure/compliance/offerings/offering-qatar-nia (updated 2025-08-22) [P]
- Region list: Qatar Central, Doha, 3 availability zones: https://learn.microsoft.com/en-us/azure/reliability/regions-list [P]. Azure Database for MySQL flexible server lists Qatar Central (zone-redundant HA yes, geo-redundant backup no): https://learn.microsoft.com/en-us/azure/mysql/flexible-server/overview [P]. AKS, Key Vault HSM, non-Qatari sign-up rules: UNVERIFIED (not researched at source).

**Google Cloud, Doha (me-central1)**
- Region open: blog dated 2023-03-31, three zones, Compute Engine, Cloud Run, Cloud SQL, GKE, Spanner at launch. https://cloud.google.com/blog/products/infrastructure/new-google-cloud-region-now-open-in-qatar [P]. Launch event 2023-05-22 per https://mcit.gov.qa/en/node/20949 [S].
- Zones a, b, c: https://docs.cloud.google.com/compute/docs/regions-zones [P] (extract of a truncated page). Cloud SQL lists me-central1 (Doha): https://docs.cloud.google.com/sql/docs/mysql/locations [P]. Cloud KMS: me-central1 listed, Cloud HSM "multi-tenant only", Cloud EKM yes: https://docs.cloud.google.com/kms/docs/locations [P].
- Certifications (no NCSA certificate named in the post), sign-up rules for non-Qatari companies: UNVERIFIED (not researched at source).

**Ooredoo Cloud and Oracle Alloy**
- Ooredoo Cloud: IaaS with self-service portal, automated backups, disaster recovery, data "within the geographical boundaries of Qatar" (press release 2025-05-11); data centre location, certifications, managed database, Kubernetes, KMS/HSM: not stated, UNVERIFIED. https://www.ooredoo.qa/web/en/press-release/ooredoo-qatar-empowers-businesses-with-secure-and-sovereign-cloud-offering-to-propel-business-growth-and-innovation/ [P]
- Oracle Alloy partnership to run an Ooredoo-branded sovereign cloud: https://www.ooredoo.qa/web/en/press-release/ooredoo-qatar-announces-strategic-partnership-with-oracle-to-deploy-oracle-alloy-sovereign-cloud-and-ai-platform/ (snippet; date and go-live status UNVERIFIED) [S].

**MEEZA (Qatar managed data-centre and cloud operator)**
- MEEZA and Microsoft announced a Sovereign Private Cloud on Azure Local in MEEZA data centres (QNA report dated 2026-10-14): https://qna.org.qa/en/News-Area/News/2026-10/14/meeza-microsoft-launch-sovereign-private-cloud-for-enterprises-in-qatar [S]. MEEZA's own managed services, certifications and database/Kubernetes/KMS offers: UNVERIFIED.

**AWS Qatar:** no region or local zone on the AWS regions page [P] (https://aws.amazon.com/about-aws/global-infrastructure/regions_az/). **Oracle direct Qatar region, Vodafone Qatar, Alibaba, Huawei Qatar:** not researched; UNVERIFIED.

## 6. Cross-country summary table

"None found" means none in the sources read, not proof of absence.

| | KSA | UAE | Egypt | Qatar |
|---|---|---|---|---|
| Personal-data law, regulator | PDPL, SDAIA [S] | FDL 45/2021, UAE Data Office (not yet established as of 2025-01) [S] | Law 151/2020, PDPC [S] | Law 13/2016, NCSA [S] |
| Cross-border personal data | Allowed on conditions; SCCs, risk assessment; no adequacy list [S] | Adequacy or Article 23 grounds; regs unpublished 2025-01 [S] | Licence or permit from PDPC (Art. 14); regs enforce from Nov 2026 [S] | Not banned; NCSA may restrict [S] |
| General localisation duty for private ERP data | None found; localisation moved to NDMO (CCC-2:2024 Annex D) [P] | None found; health data law (Art. 13 FL 2/2019) [S] | None found beyond the transfer permit | None found |
| Government and regulated sector | Government data stays in KSA; SAMA approval for offshore financial data [S] | Health data; Abu Dhabi DoH [S] | CBE rules not researched | Government Cloud First (agencies only) [P]; QCB for banks [S] |
| Hyperscaler with local region | Google Dammam (GA 2023 [S], via CNTXT); Oracle Riyadh/Jeddah (listed); Azure Saudi Arabia East ("coming soon"/preview on the region list; announced for Nov 2026); AWS (announced for Dec 2026, no Saudi endpoints yet) | AWS me-central-1; Azure UAE North (open) and UAE Central (restricted); Oracle Dubai and Abu Dhabi (listed) | None found | Azure Qatar Central (2022); Google Doha (2023) |
| Local clouds and telcos | stc/SCCC (on Oracle Alloy), Huawei (center3), Alibaba via SCCC | Core42, e&, du (details UNVERIFIED) | Not researched; Khazna build announced 2023 | Ooredoo (IaaS), MEEZA |
| Regulator-recognised certification | CST Category C: Google, Oracle, Alibaba, Huawei [P] | None confirmed | None confirmed | NCSA NIA certificate: Azure [P] |
| Managed MySQL/MariaDB (M), Kubernetes (K), KMS/HSM (H) in-country | Google Dammam: M [P], H [P], K UNVERIFIED; others UNVERIFIED | AWS: M endpoint, K and KMS endpoints [P]; Azure UAE: M [P]; rest UNVERIFIED | UNVERIFIED (no region) | Google Doha: M [P], H multi-tenant [P], K at launch [P]; Azure Qatar: M [P]; rest UNVERIFIED |
| Known buying blocker for a non-local company | Google via CNTXT only for KSA billing [P] | UNVERIFIED | UNVERIFIED | UNVERIFIED |

## 7. Open questions for the founders

1. Which customer types are in scope for phase 1: any government agency, CNI owner, bank, health provider or listed company? That decides whether CCC controls, SAMA, QCB or health-data rules reach us (K5, K8, K10, U4, Q5).
2. Does the founders' position follow the repo decision (hosting in-country per tenant region) regardless of whether the law requires it, or only where a rule or contract requires it? The sources read show no general legal duty for private ERP data in KSA, UAE or Qatar.
3. Is a customer contract, bank or tax-authority expectation in any market known to require in-country hosting (counsel question)?
4. Will the company buy through a local reseller or entity where a provider requires it (Google via CNTXT in KSA)? Is a local entity planned in each market?
5. Egypt: is a PDPC licence for the company as processor and a transfer permit acceptable to the founders if hosting is outside Egypt, given that no hyperscaler region in Egypt was found and local clouds were not researched? Should a follow-up research row cover Egyptian local clouds?
6. Which certification evidence do the founders require from a provider (CST class, NCSA NIA certificate, ISO 27001, SOC 2) before shortlisting?
7. Does the product need managed MariaDB/MySQL and managed Kubernetes from the provider, or will the company run both itself on VMs? (This decides whether the UNVERIFIED service rows matter.)
8. Backups, logs and the AI gateway: do they follow the same country rule as primary data (hosting-rules.md says yes for backups and logs)?
9. Is the browser-runner placement (ADR-0052, one isolated account per region) acceptable on each provider's account model?

## 8. What this sheet does not establish

- It does not establish that any law requires in-country hosting of private-sector accounting, payroll or e-invoicing data in any of the four countries. It records what sources read say, most of them law-firm summaries.
- It does not read the official text of KSA PDPL Article 29, the 2024 transfer regulation, the UAE PDPL, Egypt's Law 151 and its Regulations, Qatar's Law 13 or the NCSA policies. Article numbers marked [S] are from secondary sources.
- It does not establish which region is live today where launch was announced (AWS KSA, Azure Saudi Arabia East) or the launch dates of AWS UAE and Oracle's second UAE region.
- It confirms managed database, Kubernetes and key-management listings only where a provider's static documentation table was read (AWS UAE endpoints, Google Cloud SQL/KMS locations, Azure MySQL list). Engine types (MySQL versus MariaDB) were not checked, nor Kubernetes on Google Dammam/Doha beyond the launch blog, nor any local cloud. VM (IaaS compute) availability is noted only where a region page implies it; it was not separately checked.
- It does not confirm sign-up rules, pricing, support, SLAs, contract terms, sub-processor lists, data-processing terms or export and exit terms for any provider.
- KSA localisation: NDMO/SDAIA localisation rules and the National Data Governance Policy were not read (K10b); the CST consent-before-export rule (K10a) and the proposed PDPL storage-abroad amendments (K4) rest on search summaries only.
- Egypt: Egyptian local clouds and telcos, the Central Bank of Egypt rules and accounting-record location rules were not researched. Qatar and UAE local clouds are covered only from press pages and search summaries.
- It does not cover the foreign AI model question (is calling an out-of-country model a transfer), tax-authority approvals for e-invoicing hosting, or DIFC and ADGM regimes.
- The CST registry, the NCA CCC cloud-service-level mapping annex and any CST class definitions in the regulation PDF were not read; the class meanings here are a vendor's description.
- Statuses can change; every row is a 2026-12-02 snapshot. Re-check before INF-001 closes.
