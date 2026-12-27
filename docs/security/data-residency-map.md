# Data residency map

Status: draft
Owner: eldon
Approved by: pending (partner review with a different model; counsel under LEG-012 for every transfer reading)

Plan ID: DAT-003. What is stored where, and which model provider region sees what. Classes (C0 to C4, and the PD tag) are in [data-classification.md](data-classification.md), periods and deletion in [data-retention.md](data-retention.md), hosting rules in [hosting-rules.md](hosting-rules.md). Where an ADR or contract is Proposed or draft, the row inherits that status.

**This map is the design. No tenant data exists and nothing here is deployed:** no hosting provider or model provider is chosen, no production or staging environment exists ([../../infra/staging.md](../../infra/staging.md)), and `services/`, `web/`, `apps/` and `scripts/` contain no model provider integration (searched 2026-12-16).

**Evidence.** A linked repo file says what the project has decided or designed. An outside fact carries its URL and the access date 2026-12-16, or is marked UNVERIFIED. Every legal reading is UNVERIFIED: no counsel has reviewed one.

## 1. Places
| Place | Meaning |
|---|---|
| **Home** | The tenant's own country: KSA, UAE, Egypt or Qatar (four phase-1 markets, [ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md)). "Regional" includes backups, replicas and logs ([ADR-0040](../decisions/ADR-0040-tenant-provisioning-service.md) item 24, [ADR-0060](../decisions/ADR-0060-role-assignments-in-regional-store.md) item 14) |
| **Outside** | Any other country |

Home hosting follows Q-9: one major cloud's in-country regions, a local provider only where it has none ([../open-questions.md](../open-questions.md)). The candidates are in [hosting-shortlist.md](../architecture/hosting-shortlist.md); the choice is open, so whether each market has a usable region is UNVERIFIED.

## 2. Stores by data class
"Model" says whether content of that store may reach a model provider at all; section 3 says where that provider may be. "Processors" are parties besides our hosting provider, which holds every Home store.

| Class | Data | Store | Place | Processors | Model |
|---|---|---|---|---|---|
| C0 | Marketing site, public docs, a tenant's published logo | Web host, CDN | Any | Web host for previews and the marketing site (Vercel, [ADR-0018](../decisions/ADR-0018-development-environments-and-progress-viewing.md) item 2). The production app's host is decided with hosting (INF-001, [ADR-0022](../decisions/ADR-0022-web-stack.md) item 2) | Yes |
| C1 | Repo: code, docs, plans, component library, country packs, system prompts, synthetic samples, eval sets, reviewed anonymised samples | GitHub repo (public, [ADR-0021](../decisions/ADR-0021-public-repo-and-branch-protection.md)), build and preview hosts | Any | GitHub, Vercel, coding assistants | Yes |
| C1 | Application logs, metrics, cost and usage records (IDs only) | Central logging, region-local | Home | None named | No |
| C1 | Deletion certificates and tombstones | Control plane | Not decided | None named | No |
| C2 | Ledger, tax and VAT records, stock, sales and purchase documents, customer and supplier master data (PD) | Engine site database, one per tenant ([data.md](../architecture/data.md)) | Home | None named | Minimised |
| C2 | Issued e-invoices, signing and submission records | Separate compliance store and off-database archive with their own key ([ADR-0040](../decisions/ADR-0040-tenant-provisioning-service.md) item 16) | Home | Tax authority or accredited provider (section 4) | No task needs it |
| C2 | Blueprint revisions and tenant configuration | Blueprint store | Home | None named | Minimised |
| C2 | Chat transcripts, prompts, model outputs, run records | Operate store; gateway logs | Home | The model provider, for what is sent (section 3) | Yes, by definition |
| C2 | Per-tenant memory, search indexes, embeddings, caches | Operate store and derived stores | Home, class of source | None named | Memory: yes, as untrusted content |
| C2 | Gateway stored replies (24 h, tenant key), call traces (content-free) | Gateway | Home ([model-gateway.md](../architecture/model-gateway.md) sections 6.1, 7) | None | No |
| C2 | Audit log, gateway audit spool, security stream (references and hashes) | Append-only store, encrypted gateway volume ([ADR-0069](../decisions/ADR-0069-gateway-live-binding-audit-spool.md)) | Home by class. The store of record's location is undecided (ADR-0069) | None named | No |
| C2 | Member-to-role assignments | One regional store per country ([ADR-0087](../decisions/ADR-0087-regional-role-assignment-store-design.md)) | Home | None | Role ids only |
| C2 (+ PD) | Tenant registry, memberships, plans, entitlements, usage, flags, brand asset records, build states ([data.md](../architecture/data.md)); provisioning workflow records; pilot consent record (not built) ([model-gateway.md](../architecture/model-gateway.md) section 6.1) | Control-plane regional database | Home (see note below) | None | No |
| C2 + PD | Person accounts: name, email or phone, credential and MFA records, memberships | Identity service ([ADR-0007](../decisions/ADR-0007-identity.md) item 1): one store per country, linked by a thin cross-country directory (Q-14) | Home; counsel to confirm (LEG-003). The directory's contents and host country: Q-899 | Email, SMS or OTP sender (to choose) | No |
| C2 + PD | Our own sign-up and billing records about tenants (we are controller) | Platform account store | Not decided (Q-899) | Not chosen | No |
| C2 then C0 | Tenant brand assets (C2 until published) | Object storage, per-tenant prefix ([brand-asset-upload-security.md](brand-asset-upload-security.md)) | Home until published | Malware scanner (to choose) | No task needs it |
| up to C3 | Attachments, uploads, connector imports, import staging | Tenant file storage and staging area (C3 until scanned and classified) | Home | Malware scanner; isolated browser runner in Home ([isolated-browser-runner.md](../architecture/isolated-browser-runner.md)) | Redacted or tokenised |
| C3 | Employee records, government IDs, personal bank accounts, payroll, payslips, wage-protection files | Engine site database and file storage, masked by default | Home | Bank or wage-protection channel (not designed) | Redacted or tokenised; never national IDs or bank accounts in clear |
| C2 + PD | Support tickets and support session records ([data-classification.md](data-classification.md) section 6) | Support tool, not designed | Home (same file, section 7) | Not chosen | Not decided |
| C3 until classified, then C2 or C3 (+ PD) | Our stored copy of customer messages: inbound and outbound text, template values | Message records, not built ([connector-messaging.md](../../contracts/connector-messaging.md) section 11) | Home (same section) | Meta, SMS provider (section 4) | Treated as C3 until code classifies it |
| C2 (+ PD) | Marks of withdrawn Instagram messages: one hash and a time each, removed with the dedup keys by a purge after 193 hours or more; the purge has no timer yet (DSC-034) | The connector's durable store, sandbox only ([connector-messaging.md](../../contracts/connector-messaging.md) section 13) | Home | None named | No |
| C2 + PD | Messaging consent records and contact keyed hashes | Append-only consent records, not built ([connector-messaging.md](../../contracts/connector-messaging.md) sections 6, 11) | Home | None named | Not decided |
| C1 (PD possible) | Website analytics | Analytics tool, not chosen | Not decided; whether it is a transfer is open ([data-protection-and-residency.md](../compliance/data-protection-and-residency.md) open item 6) | Analytics provider, to choose | Not decided |
| Highest inside (C3) | Daily backups and tenant exports | Per tenant, encrypted | Home, same country | Backup service of the host | No |
| C4 | E-invoice signing keys, tax-authority API credentials, tenant data keys, connector tokens, provider keys (one per provider per market), webhook secrets | Secret manager and KMS per environment and region ([ADR-0038](../decisions/ADR-0038-secrets-management.md)); signing keys held separately | Home | KMS and secret manager only | Never |
| C4 | Break-glass credentials | Sealed account ([access-policy.md](access-policy.md); [ADR-0038](../decisions/ADR-0038-secrets-management.md) item 6) | Not decided | None | Never |
| C4 | Session, run and support access tokens | Issued by identity and gateway, short-lived | Follows the issuing service (identity: Home, Q-14) | None | Never |

**Person accounts.** Q-14 (founder answer 2026-11-26, [../open-questions.md](../open-questions.md)) gives one store per country. [ADR-0007](../decisions/ADR-0007-identity.md) item 1 still says "held centrally", and several later texts still call Q-14 open ([ADR-0060](../decisions/ADR-0060-role-assignments-in-regional-store.md) item 5, [control-plane README](../../services/control-plane/README.md)). Memberships sit in two places: the identity service's membership list (ADR-0007 item 1) and the control-plane database ([data.md](../architecture/data.md)).

**Control-plane place.** For provisioning workflow records, "regional" and Home come from [ADR-0040](../decisions/ADR-0040-tenant-provisioning-service.md) items 2 and 24 (Proposed). For the rest of that database this map applies RULES 46 (production data stays in-country): data.md names no place, and the shared control plane in [hosting-rules.md](hosting-rules.md) means shared between tenants.

Development, preview and founder machines hold synthetic data only and may be outside the country ([ADR-0018](../decisions/ADR-0018-development-environments-and-progress-viewing.md)). Coding assistants (Claude Code, Codex, Antigravity, [../../agents/model-registry.md](../../agents/model-registry.md)) see C0 and C1 only. Vercel hosts previews and the marketing site; where the production app is served is decided with hosting (INF-001). The app's browser code calls our Home gateway directly (ADR-0022). Vercel lists no Middle East compute region and runs functions in `iad1` (US) by default (https://vercel.com/docs/regions, accessed 2026-12-16).

## 3. Which model region sees what
Every model call goes through our gateway ([ADR-0010](../decisions/ADR-0010-model-strategy.md)). The rules below come from [ADR-0053](../decisions/ADR-0053-model-gateway.md) (Proposed), [model-gateway.md](../architecture/model-gateway.md) section 6 and [model-call.md](../../contracts/model-call.md). Today every candidate endpoint is Outside (section 3.2).

### 3.1 What may leave the country
| Content | KSA, UAE, Qatar: no consented pilot | KSA, UAE, Qatar: consented pilot | Egypt (Proposed, ADR-0122) |
|---|---|---|---|
| L0 platform blocks (C0, C1; no tenant data) | May leave | May leave | May leave |
| Tenant C2 without PD | Stays (Q-880) | May leave within the consent scope | May leave under ADR-0122, after the placeholder swap |
| PD: names, ordinary business contacts | Stays | May leave within the consent scope, redacted where the task allows | May leave under ADR-0122 |
| C3 highly sensitive: national ID and passport numbers, bank details, salaries, legally sensitive categories | Stays | Redacted or tokenised; in clear only under a separate tenant opt-in (D-2, pending), never IDs or bank accounts | Placeholders only (ADR-0122) |
| C4 | Never sent | Never sent | Never sent |

- **Consented pilot** (Q-680): written consent with who, when and scope, read on every call, allowed while that market's safeguard files are unfinished (KSA and UAE: SCCs and transfer risk assessment, UAE also the processing record; Qatar: DPIA). Whether consent alone is enough in law is UNVERIFIED. **Not built** (Q-887), so no tenant can be a pilot yet.
- **Egypt** ([ADR-0122](../decisions/ADR-0122-egypt-placeholders-amend-q880-q881.md), Proposed; founders' answer Q-891): for every Egyptian customer a call may leave before a PDPC licence once highly sensitive details are swapped for placeholders by deterministic code and restored in the reply. It amends the Q-880 and Q-881 rules for Egypt, and they stand for anything the swap does not hide; ADR-0053 and model-gateway.md still show the older rule. The provider can still learn the kind of each hidden value and whether two are equal. Whether placeholder text is personal data under Law 151/2020 is UNVERIFIED.
- **Today:** nothing is wired. The gateway and the Operate Egypt gate refuse swapped text as PD (ADR-0122 Consequences), so no Egyptian tenant content is sent.
- **Unreadable is restricted:** an unknown class is C3, a missing PD flag is PD, a missing market policy refuses the call.

### 3.2 Where the providers process
No runtime provider or model is chosen. The only Arabic evaluation so far covers Claude classes (Q-123 in [../open-questions.md](../open-questions.md); [model-gateway.md](../architecture/model-gateway.md) section 3.1). None of the rows below shows a verified Home endpoint in any of the four markets for those models.

| Route | Where prompts are processed | Source (accessed 2026-12-16) |
|---|---|---|
| Anthropic API, direct | `inference_geo` is `global` (default) or `us`; data at rest (workspace geo) is `us` only. Outside for all four markets | https://platform.claude.com/docs/en/manage-claude/data-residency |
| Amazon Bedrock | UAE (`me-central-1`): the Claude Fable 5.2 and Mythos 5.2 rows read are "Global" only, so Outside. Other Claude models, Saudi and Qatar: UNVERIFIED (page only partly read) | https://docs.aws.amazon.com/bedrock/latest/userguide/models-region-compatibility.html |
| Google Cloud Vertex AI | Lists Doha (`me-central1`) and Dammam (`me-central2`) among generative AI locations. Which model is served in which region: UNVERIFIED (table cells not readable) | https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/locations |
| Microsoft Foundry | "Standard" and "Regional Provisioned" process within the chosen Azure geography; "Global" anywhere; "Data Zone" covers US, EU and APAC only. Whether any model has a Standard deployment in the UAE, Qatar or Saudi Arabia: UNVERIFIED | https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/deployment-types |
| OpenAI API, Google Gemini API, other providers | UNVERIFIED (not read) | none |
| Self-hosted open-weight model in Home | Would keep content Home. Not planned until the ADR-0010 triggers are met | [ADR-0010](../decisions/ADR-0010-model-strategy.md) |

Provider terms on training, retention and abuse-monitoring copies are UNVERIFIED for every provider; a route needs them in writing before it enters the routing table ([hosting-rules.md](hosting-rules.md)).

## 4. Other processors that receive tenant data
None is on the approval list yet ([hosting-rules.md](hosting-rules.md)), so none may receive tenant data.

| Processor | Receives | Where | Basis |
|---|---|---|---|
| Hosting provider (per market) | Everything in section 2 marked Home | Home; not chosen | [hosting-shortlist.md](../architecture/hosting-shortlist.md) |
| Meta (WhatsApp, Messenger, Instagram), SMS provider | Phone numbers or handles, message text and template values (C3 until classified) | Outside; cross-border basis UNVERIFIED. Production held until LEG-003 and LEG-012 | [connector-messaging.md](../../contracts/connector-messaging.md) sections 11, 13 |
| Email provider | Recipient address and rendered email (C2 + PD) | UNVERIFIED | [connector-email.md](../../contracts/connector-email.md) |
| Payment gateway (the tenant's own account) | Payment and order references; the payer types card data on the gateway's page | UNVERIFIED | [connector-payments.md](../../contracts/connector-payments.md) |
| Courier | Consignee details, parcel and cash-on-delivery amount | UNVERIFIED | [shipping-connector.md](../../contracts/shipping-connector.md) |
| Tax authorities, UAE accredited service provider | E-invoices, including buyer details | The statutory channel of each market; ASP processing place UNVERIFIED | [../compliance/e-invoicing.md](../compliance/e-invoicing.md), [uae-einvoicing-provider-selection.md](../compliance/uae-einvoicing-provider-selection.md) |
| Malware scanner, email or OTP sender | Uploaded files; address or phone | To choose | [hosting-rules.md](hosting-rules.md) |

Website analytics would add a processor for marketing-site visitor data: none is chosen.

A support session from abroad is also access from Outside: whether each law treats it as a transfer is UNVERIFIED ([ADR-0007](../decisions/ADR-0007-identity.md) item 7; Q-14, still open on this).

## 5. Open points
| Point | Where it is tracked |
|---|---|
| Counsel confirmation of one identity store per country; staff access from abroad | Q-14, LEG-003 |
| What the cross-country directory holds and which country hosts it; where sign-up and billing records sit | Q-899 |
| Transfer mechanism for model calls, per market | LEG-012 |
| Saudi books and records on servers outside the Kingdom | Q-863 |
| Qatar books and backups in Qatar | Q-889 |
| Pilot consent scope, check and control-plane field | Q-885, Q-887 |
| Egypt placeholder wiring and gateway acceptance | ADR-0122, PLT-043, PLT-010 |
| In-country regions and model endpoints | INF-001 (provider choice), PLT-010 |

Review this map when a store, processor, provider or market is added, and at each gate.
