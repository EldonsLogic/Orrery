# Hosting shortlist: in-country providers and pilot cost

Status: draft, no decision
Owner: partner
Plan ID: INF-001 (shortlist half; the choice is the founders')

The rule is already agreed (Q-9 and Q-129 in [open-questions.md](../open-questions.md)): one major cloud using its in-country regions, and a local provider only where it has none. This document lists the candidates, prices them at pilot size and ends with the decisions to take. It builds on the [INF-017 fact sheet](../compliance/inf-017-in-country-hosting-fact-sheet.md) (row numbers such as K13 or E1 point there) and does not restate its legal detail. Not legal advice; counsel (LEG-003) has not reviewed anything. No vendor was contacted.

All pages and price lists were read on 2026-12-10 unless a row says otherwise. Tags: **[P]** provider's own page or price list read; **[S]** secondary or search summary; **UNVERIFIED** not confirmed. Every monthly total is an **estimate**, not a quote.

## 1. Short answer

- **No provider checked covers all four markets.** None of Azure, Google, Oracle or AWS was found with a region in Egypt.
- **Microsoft Azure covers the most:** the UAE and Qatar are open, and its Saudi region is announced but still marked preview.
- **Google Cloud** is open in Saudi Arabia and Qatar, and has no UAE region.
- **Oracle** is cheapest, but its standard key service does not offer the key type Saudi e-invoice signing needs.
- **AWS is not usable now:** its UAE region is damaged and its Saudi region has no published prices.
- **Estimated cost:** about US$1,060 to US$1,350 a month per country on Azure or Google at pilot size, or about US$1,600 to US$2,060 with a standby database.

## 2. What the platform needs from a provider

| Need | Why | Note |
|---|---|---|
| Containers (managed Kubernetes or plain VMs) | Engine web and workers, gateway, platform services, cache | All candidates checked at price level sell it |
| MariaDB for the engine | The engine's documented prerequisite is MariaDB 10.6.6 or later ([engine install docs](https://docs.frappe.io/framework/user/en/installation)) [P] | **Managed MariaDB is rare:** AWS prices it [P]; Azure retired its service on 2025-09-19 ([Microsoft Lifecycle notice](https://learn.microsoft.com/en-us/lifecycle/announcements/azure-products-retirement-september-2025), read 2026-12-10) [P]; Google's managed database is MySQL, PostgreSQL or SQL Server only ([overview](https://docs.cloud.google.com/sql/docs/introduction)) [P]; no Oracle MariaDB price line was found (UNVERIFIED). On Azure, Google or Oracle we would run MariaDB ourselves on a VM, including backups and patching |
| Managed PostgreSQL | Platform stores, such as the role-assignment store proposed in [ADR-0087](../decisions/ADR-0087-regional-role-assignment-store-design.md) | |
| Object storage | Tenant files and encrypted backups, kept in the same country ([hosting rules](../security/hosting-rules.md)) | |
| Key service (KMS or HSM) that signs with **secp256k1** and never releases the key | Saudi e-invoice signing ([ADR-0038](../decisions/ADR-0038-secrets-management.md) item 3, accepted; [ADR-0042](../decisions/ADR-0042-zatca-phase-2-vendor-core-rebuild-state.md), still proposed). The pilot fallback with a key held in software is **not approved** (ADR-0038 founder decision 1) | The main technical filter, below |
| In-country logs and backups | Hosting rules | |

### Signing key support

| Provider | secp256k1 in the key service | Source |
|---|---|---|
| Azure Key Vault Premium | Yes, HSM-protected key `P-256K` | [key types](https://learn.microsoft.com/en-us/azure/key-vault/keys/about-keys-details) [P] |
| Google Cloud KMS | Yes, at HSM protection levels (not software or external) | [algorithms](https://docs.cloud.google.com/kms/docs/algorithms) [P] |
| AWS KMS | Yes, `ECC_SECG_P256K1` | [key specs](https://docs.aws.amazon.com/kms/latest/developerguide/symm-asymm-choose-key-spec.html) [P] |
| Oracle Vault | **Not offered:** Oracle's FAQ and key reference list the NIST curves P-256, P-384 and P-521 only. Whether Oracle's separate Dedicated KMS can do it is UNVERIFIED | [FAQ](https://www.oracle.com/apac/security/cloud-security/key-management/faq/), [key shape reference](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/key_management/models/oci.key_management.models.KeyShape.html) [P] |
| Huawei Cloud KMS | Yes in general (added in 2025); availability in its Cairo region UNVERIFIED | [create key API](https://support.huaweicloud.com/intl/en-us/api-dew/CreateKey.html), [what's new](https://support.huaweicloud.com/intl/en-us/wtsnew-dew/index.html) [P] |

Listed support is not a tested one. CMP-004 still has to prove signing against the Saudi tax authority's validator.

## 3. Coverage by market

| Provider | Saudi Arabia | UAE | Qatar | Egypt |
|---|---|---|---|---|
| Microsoft Azure | Saudi Arabia East (Dammam): **preview** ([region list](https://learn.microsoft.com/en-us/azure/reliability/regions-list)) [P] | UAE North (Dubai), open; UAE Central restricted [P] | Qatar Central (Doha), open [P] | none found |
| Google Cloud | Dammam, open (fact sheet 2.2) | none in its region list ([price page](https://cloud.google.com/products/compute/pricing/general-purpose)) [P] | Doha, open (fact sheet 5.2) | none found |
| Oracle Cloud | Riyadh, Jeddah ([region list](https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm)) [P] | Dubai, Abu Dhabi [P] | none in the list read | none found |
| AWS | announced, not in the price list's region index ([index](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/region_index.json)) [P] | listed but **damaged** (below) | none | none found |
| Huawei Cloud | Riyadh (fact sheet 2.2) | not researched | not researched | **Cairo**, launched 2024-05-21 ([release](https://www.huaweicloud.com/intl/en-us/news/20240523155312706.html), dated 2024-05-21 in its text and posted 2024-05-23; read 2026-12-10) [P] |

**AWS UAE.** AWS's own health feed ([current events](https://health.aws.amazon.com/public/currentevents)) [P] still lists the event as open. Its 2026-04-30 update says the region was damaged in the regional conflict and "is currently unable to reliably support customer applications". Its 2026-09-15 update says data held only in one of its zones cannot be restored. The same feed says the Bahrain region's data cannot be restored. The fact sheet did not record this.

## 4. Shortlist per market

"Data-residency rules" means what storing the data in that country helps with. It does not make us compliant, and it does not cover calls to AI models outside the country ([CMP-019](../compliance/cmp-019-saudi-ai-and-hosting-rules.md)).

### 4.1 Saudi Arabia

In-Kingdom storage means the stored data is not itself a transfer abroad under the personal-data law (K1, K2a; counsel confirms). Government customers' content may only sit with a provider registered with the communications regulator, CST (K10a [S]). The national cybersecurity cloud controls apply only if we serve government or critical-infrastructure customers (K5).

| Candidate | Residency position | Services | Estimate per month | Verdict |
|---|---|---|---|---|
| Google Cloud, Dammam | In-Kingdom; CST Category C (K13 [P]) | Signing key yes; PostgreSQL yes; MariaDB self-run | US$1,353 | **Shortlist: the open option today.** A Saudi billing address must buy through the reseller CNTXT; others need invoiced billing (fact sheet 2.2) |
| Azure, Saudi Arabia East | In-Kingdom; Microsoft's CST registration **UNVERIFIED** (K14) | Signing key yes (price published for the region); PostgreSQL storage price missing, so availability UNVERIFIED | US$1,137 | **Shortlist, not usable yet:** preview |
| Oracle, Riyadh or Jeddah | In-Kingdom; CST Category C (K13 [P]) | **No signing key in standard Vault** | US$569 without a signing key | Not shortlisted for e-invoicing tenants |
| AWS, Saudi region | UNVERIFIED | UNVERIFIED | UNVERIFIED | Not open |
| Local: stc/SCCC, Huawei Riyadh, Alibaba via SCCC | Huawei and Alibaba in K13; stc UNVERIFIED | UNVERIFIED | UNVERIFIED | Not needed while a major cloud is open |

### 4.2 United Arab Emirates

In-country storage avoids relying on the transfer grounds in the personal-data law (U1 [S]) and fits the health-data rule for health-sector tenants (U4 [S]). No provider certification requirement was confirmed.

| Candidate | Residency position | Services | Estimate per month | Verdict |
|---|---|---|---|---|
| Azure, UAE North | In-country | Signing key yes; PostgreSQL yes; MariaDB self-run | US$1,107 | **Shortlist** |
| Oracle, Dubai or Abu Dhabi | In-country | **No signing key in standard Vault** (matters only if UAE tenants ever need secp256k1) | US$569 | Reserve |
| AWS, UAE | In-country | Managed MariaDB and signing key listed | US$1,208 (list price only) | **Rejected now:** region damaged |
| Local: Core42, e&, du | Evidence weak (fact sheet 3.2) | UNVERIFIED | UNVERIFIED | Only if the chosen cloud has no UAE region |

### 4.3 Qatar

No general in-country hosting duty for private companies was found (Q1, Q6; absence not proven). Hosting in Qatar follows our own rule ([ADR-0006](../decisions/ADR-0006-tenancy-site-per-tenant.md)).

| Candidate | Residency position | Services | Estimate per month | Verdict |
|---|---|---|---|---|
| Azure, Qatar Central | In-country; the Qatar information-assurance (NIA) certificate lists this region (fact sheet 5.2 [P]) | Signing key yes; PostgreSQL yes; MariaDB self-run | US$1,127 | **Shortlist** |
| Google Cloud, Doha | In-country; certificate UNVERIFIED | Signing key yes; PostgreSQL yes; MariaDB self-run | US$1,062 | **Shortlist** |
| Local: Ooredoo Cloud, MEEZA | In-country (fact sheet 5.2) | UNVERIFIED | UNVERIFIED | Only if the chosen cloud has no Qatar region |

### 4.4 Egypt

Moving personal data out of Egypt needs a regulator licence or permit and other conditions (E1, E1a), so hosting inside Egypt is the simpler path. Controller or processor licences may still apply (E4).

| Candidate | Residency position | Services | Estimate per month | Verdict |
|---|---|---|---|---|
| Huawei Cloud, Cairo (hosted in Telecom Egypt data centres, [release](https://ir.te.eg/en/CorporateNews/PressRelease/198/Telecom-Egypt-Partners-with-Huawei-Cloud-to-Host-Huawei-s-First-Public-Cloud-in-Egypt-and-Northern-Africa), dated 2024-05-21, read 2026-12-10 [P]) | In-country | Signing key, managed database and Kubernetes **in Cairo UNVERIFIED** | UNVERIFIED | **First to evaluate** |
| Raya Data Center (sells cloud hosting, [release](https://rayacorp.com/raya-data-center-provides-comprehensive-cloud-computing-services-to-beltone-holding/) [P]) | In-country | UNVERIFIED | UNVERIFIED | Candidate; needs a quote |
| Telecom Egypt's own hosting | In-country [S] | UNVERIFIED | UNVERIFIED | Candidate; needs a quote |

Huawei is a global provider, not an Egyptian one. Whether it counts as the "local provider" in the agreed rule is a founder call (card 2).

## 5. Cost estimate at pilot size

### 5.1 Assumed pilot (an assumption, not a measurement)

One production environment per country for about five small companies:

- 2 application VMs, 4 vCPU and 16 GB each, on one managed Kubernetes cluster
- 1 engine database VM, 4 vCPU and 32 GB, running MariaDB (managed MariaDB on AWS)
- 2 small managed PostgreSQL instances, 2 vCPU and 8 GB each (16 GB on Oracle), 64 GB storage each
- 512 GB of VM disk (on AWS, 256 GB of VM disk and 256 GB of database storage); 250 GB of object storage
- 10 HSM signing or encryption keys, 100,000 key operations
- 1 load balancer, 2 public addresses, 20 GB of logs, 100 GB sent to the internet, 730 hours a month

The size is not tested. The [50-tenant spike](fifty-tenant-load-spike-report.md) used empty sites and says its sizing figures are UNVERIFIED.

### 5.2 Monthly estimate, US$, pay-as-you-go list price, rounded

| Line | Azure UAE | Azure Qatar | Azure Saudi (preview) | Google Dammam | Google Doha | Oracle KSA/UAE | AWS UAE (reference) |
|---|---|---|---|---|---|---|---|
| Application VMs | 343 | 343 | 343 | 454 | 345 | 134 | 344 |
| Kubernetes fee | 73 | 73 | 73 | 73 | 73 | 73 | 73 |
| Engine database | 226 | 216 | 226 | 306 | 232 | 91 | 462 |
| VM disks | 84 | 84 | 84 | 82 | 62 | 22 | 25 |
| PostgreSQL (both) | 248 | 278 | 278 | 359 | 272 | 243 | 240 |
| Object storage | 5 | 5 | 5 | 8 | 6 | 6 | 6 |
| Keys and signing | 52 | 52 | 52 | 27 | 27 | not offered | 12 |
| Load balancer and addresses | 26 | 26 | 26 | 26 | 26 | 0 | 34 |
| Logs | 49 | 49 | 49 | 0 | 0 | 1 | 13 |
| Internet traffic | 0 | 0 | 0 | 20 | 20 | 0 | 0 |
| **Total** | **1,107** | **1,127** | **1,137** | **1,353** | **1,062** | **569** | **1,208** |
| With a standby database | 1,623 | 1,662 | 1,683 | 2,059 | 1,598 | 913 | not computed |

Lines are rounded separately, so a column may differ from its total by a few dollars.

**Not included:** AI model fees, a staging environment, a second region or disaster recovery, web firewall or CDN, outbound NAT gateway, paid support plan, taxes, reseller margin, and any committed-use discount.

**UNVERIFIED parts of the estimate:** Google internet traffic (US$20 placeholder) and public address price (US$0.005 an hour assumed); Azure Saudi PostgreSQL storage (Qatar's rate used); Oracle public addresses taken as free, its smallest PostgreSQL shape, and 1 OCPU taken as 2 vCPU; all Egyptian and local-provider prices.

### 5.3 Unit prices used (US$)

| Item | Azure UAE / Qatar / Saudi | Google Dammam / Doha | Oracle | AWS UAE |
|---|---|---|---|---|
| App VM, per hour | `D4s_v5` 0.235 all | `n2-standard-4` 0.3108 / 0.2360 | E5: 0.03 per OCPU, 0.002 per GB | `m6i.xlarge` 0.2354 |
| Database VM, per hour | `E4s_v5` 0.31 / 0.296 / 0.31 | `n2-highmem-4` 0.4192 / 0.3184 | E5, as above | managed MariaDB `db.r5.xlarge` 0.584; storage 0.14 per GB-month |
| PostgreSQL, per hour each | `B2ms` 0.158 / 0.176 / 0.176 | 0.0661 per vCPU + 0.0112 per GB / 0.0502 + 0.0085 | 0.098 per OCPU on top of compute | `db.t4g.large` 0.152 |
| PostgreSQL storage, per GB-month | 0.138 / 0.164 / not listed | 0.272 / 0.2066 | 0.072 | 0.14 |
| VM disk | 128 GB 21.50, 256 GB 41.47 a month | 0.16 / 0.1215 per GB-month | 0.0425 per GB-month | 0.0968 per GB-month |
| Object storage, per GB-month | 0.0203 / 0.02 / 0.0203 | 0.03 / 0.023 | 0.0255 (first 10 GB free) | 0.025 |
| HSM elliptic-curve key, per month | 5.00 | 2.50 | n/a | 1.00 |
| Key operations, per 10,000 | 0.15 | 0.15 | n/a | 0.15 |
| Kubernetes cluster, per hour | 0.10 | 0.10 | 0.10 | 0.10 |
| Load balancer, per hour | 0.025 (+0.005 per GB) | 0.025 | within free allowance | 0.028 (+0.009 per capacity unit) |
| Logs, per GB taken in | 3.29 after 5 GB | 0.50 after 50 GB | 0.05 after 10 GB | 0.63 |

Price sources, all [P], read 2026-12-10:

- Azure: [retail price API](https://prices.azure.com/api/retail/prices), filtered by region (`uaenorth`, `qatarcentral`, `saudiarabiaeast`)
- Google: [VMs](https://cloud.google.com/products/compute/pricing/general-purpose), [database](https://cloud.google.com/sql/pricing), [disks](https://cloud.google.com/compute/disks-image-pricing), [object storage](https://cloud.google.com/storage/pricing), [keys](https://cloud.google.com/kms/pricing), [Kubernetes](https://cloud.google.com/kubernetes-engine/pricing), [load balancer](https://cloud.google.com/load-balancing/pricing), [logs](https://cloud.google.com/products/observability/pricing)
- Oracle: [price list API](https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/?currencyCode=USD) (list dated 2026-12-03), [PostgreSQL pricing](https://www.oracle.com/cloud/postgresql/pricing/)
- AWS: [price list files](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json) for `me-central-1`; [free internet traffic](https://aws.amazon.com/ec2/pricing/on-demand/)

## 6. Risks the choice does not remove

- **Losing a whole country's region.** Our rule keeps backups in the same country, and the AWS events show a region can be lost. Several zones in one region may not be enough. The founders and counsel should decide whether a second in-country location, or an encrypted copy abroad, is wanted. This document changes no rule.
- **We run the engine database ourselves** on Azure, Google or Oracle: failover, backups and restore tests are our work.
- **Damage reports for Azure, Google and Oracle** in the Gulf were not found in one search. That is not proof there were none.
- **Huawei vendor risk:** sanctions and export-control exposure was not researched. Check it before choosing Huawei for Egypt.
- **Provider terms** (data processing agreement, support, service levels, exit, sign-up rules for a company with no local entity) were not read.

## 7. Decision cards

### Card 1: which major cloud holds our customers' data?

- **What:** choosing the one big cloud company Seshna runs on in Saudi Arabia, the UAE and Qatar.
- **What it affects:** cost (estimated US$1,060 to US$1,350 a month for each country we switch on, Azure or Google), Saudi e-invoicing, and what infrastructure work gets built.
- **Option A (proposed): Microsoft Azure.** UAE and Qatar are open now and Saudi is announced, so it is the one choice that could cover all three. Condition: no Saudi customer data until its Saudi region is fully open and its Saudi regulator registration is confirmed.
- **Option B: Google Cloud.** Pick this if the first paying customer is Saudi and cannot wait. Saudi and Qatar are open now, but the UAE would need a second, local provider.
- **Option C: Oracle.** About half the price, with Saudi and the UAE open, but no Qatar, and its standard key service cannot do Saudi invoice signing. Not advised.
- **If you don't answer:** infrastructure setup (INF-002) and the production key store wait. Nothing live breaks, because nothing is hosted yet.

### Card 2: what do we do about Egypt?

- **What:** none of the big clouds checked has a data centre in Egypt.
- **What it affects:** when an Egyptian customer can go live, and extra cost (not yet known).
- **Option A (proposed): evaluate Huawei Cloud in Cairo when an Egyptian customer is in sight.** It is the only public cloud region found there. Price and the services we need are not confirmed, and you must agree it counts as the "local provider" in our rule.
- **Option B: ask Egyptian hosting companies (Raya, Telecom Egypt) for quotes now.** Gives real prices, but means contacting vendors and probably running more ourselves.
- **Option C: host Egyptian data abroad.** Needs a lawyer, a government licence and a new written decision replacing our in-country rule.
- **If you don't answer:** Egyptian customers cannot go live. The other three countries are not affected.

After the founders choose, the choice is recorded in its own decision record with a security review (ADR-0038 item 22) before any production secret is created.
