# ADR-0131: Secret and key store: Google Cloud KMS and regional Secret Manager (Dammam, Doha), Azure Key Vault Premium (UAE North); how ADR-0038 items 1 to 21 and the eight store criteria are met

Status: Proposed
Owner: partner
Approved by: pending (both founders; Eldon line-by-line under ADR-0035 Tier 3; own RULES 42 security review by a different model or founder, not yet done)

Plan ID: INF-018. Tier 3 under ADR-0035 (home of production secrets and signing keys). This is the "INF-001 store ADR" that [ADR-0038](ADR-0038-secrets-management.md) item 22 requires before any production secret, and the store ADR of [ADR-0129](ADR-0129-hosting-provider-google-cloud-primary-azure-uae-and-fallback.md) condition 1. It creates no account, project, vault, key or secret. It does not edit ADR-0038, ADR-0129 or [secrets-management.md](../security/secrets-management.md); where it proposes a change to them, the change is listed under "Proposed follow-ups" for their owners.

**What this record is.** A design proposal, written from provider documentation read on 2026-12-17. Listed support is not tested support: nothing here has been run against a real project or vault. Every provider claim carries a source id from the Sources section (official URL, accessed 2026-12-17) or is marked UNVERIFIED. Founder questions are listed at the end and are not decided here.

## Context
- ADR-0129 (Proposed) picks Google Cloud for Saudi Arabia (Dammam, `me-central2`) and Qatar (Doha, `me-central1`), Azure UAE North for UAE tenants (rule change still pending both founders, ADR-0129 condition 4) and Azure as fallback; Egypt is open. Its Decision item 5 proposes Cloud KMS with Cloud HSM plus a regional secret store on Google, Azure Key Vault Premium on Azure, and records the ed25519 limit.
- ADR-0038 (Accepted) fixes the interfaces (`SecretStore`, `Signer`), the inventory, the key hierarchy and 21 security conditions; item 22 forbids any production secret until this store ADR is accepted with its own security review. Section 3 of secrets-management.md lists eight selection criteria.
- ADR-0038 residual risk 4 asks this ADR to say which limits on the signer's KMS identity are enforced **outside** the signer (key policy per identity, KMS-side quotas, KMS audit logs reviewed outside the signer).
- ADR-0038 item 12 (signer authorisation) stays open until ADR-0042's compliance-store design lands. This ADR cannot close it.

## Decision (proposed)

### 1. Backend per region
| Region | Keys (`Signer`, wrap, HMAC) | Values (`SecretStore`) | Notes |
|---|---|---|---|
| Saudi Arabia, Dammam `me-central2` | Cloud KMS key rings in `me-central2`; every key at protection level `hsm` unless table 2 says otherwise. KMS lists Cloud HSM "Yes" for Dammam [G2]; key material "is confined to the selected region for the entire lifecycle of the key" [G2] | **Regional** Secret Manager secrets in `me-central2` only, reached only through the regional endpoint `secretmanager.me-central2.rep.googleapis.com` [G3]; an organisation policy restricts endpoint use [G3]; regional secrets "are not automatically replicated" [G4]. Each regional secret encrypted under a CMEK in the same region [G18] | Global secrets are forbidden: they "can be accessed globally" and automatic replication is "without restriction" [G3] |
| Qatar, Doha `me-central1` | Cloud KMS in `me-central1`, protection level `hsm`. Doha is "Multi-tenant only" for Cloud HSM [G2], so single-tenant HSM is not available there | Regional Secret Manager in `me-central1`, listed "Yes" [G3]; same rules as Dammam | No ZATCA key here; Qatar e-invoice keys (`Z5`) are not researched |
| UAE, Azure UAE North | Azure Key Vault **Premium**, HSM-protected keys (`EC-HSM`, `oct-HSM`) [A1]; [A1] lists key types, not regions, so Premium HSM keys **in UAE North** are UNVERIFIED (as in ADR-0129); RBAC permission model [A3]; soft delete and **purge protection on** [A4] | Key Vault secrets in separate vaults from keys (vault per application per environment, as Microsoft recommends [A3]) | Key Vault replicates within the region and to the paired region when it is in the same geography [A6]; UAE North pairs with UAE Central [A7], so copies stay in the UAE. Managed HSM in UAE North: UNVERIFIED (region page not found on 2026-12-17) |
| Egypt | none | none | No production secret for an Egyptian tenant exists until Egypt hosting is decided (ADR-0129 Decision item 4) and a store ADR covers it |

Dev, staging and preview use their own projects or vaults with synthetic data only and never a production value (ADR-0038 item 1, SEC2-004). Projects and vaults are split per environment and per region; key projects are separate from workload projects so a broad project role in one cannot use keys in the other [G9].

### 2. Where each key in the inventory lives
| Id | Purpose | Google (Dammam, Doha) | Azure (UAE North) |
|---|---|---|---|
| `Z1` | ZATCA signing, `secp256k1` | `EC_SIGN_SECP256K1_SHA256` at `hsm` and `hsm-single-tenant` [G1]; Dammam only. Signatures are "normalized" (lower-S) only [G1]: CMP-004 must show ZATCA's validator accepts them | Not needed (no Saudi tenants in UAE North). `P-256K`/`ES256K` exists on `EC-HSM` [A1] if a UAE regime ever needs it |
| `S02`, `S03` CA, `S16`, `S28`, `S30` | Token, CA, audit-export, audit-record and set-hash signing | P-256 or P-384 ECDSA (or RSA) at `hsm` [G1]. A key's purpose "can't be changed" [G1], so `S28` (sign and encrypt) is two keys, a signing key and an `ENCRYPT_DECRYPT` key | `EC-HSM` P-256, P-384, P-521 or RSA [A1]; `S28` likewise two keys |
| `S15` | Compiled-artifact signing (contract allows only `ed25519`) | `EC_SIGN_ED25519` at `software` only, not `hsm`, `external` or `external-vpc` [G1] | No ed25519 on Key Vault or Managed HSM [A1][A2] |
| `S10a` | Regional KEK, wrap only | Symmetric `ENCRYPT_DECRYPT` at `hsm` [G1] | `oct-HSM` AES 256 with AES-KW (Premium) [A1] |
| `S10b` | Per-tenant DEKs | Wrapped under `S10a`; never stored in clear | Same |
| `S25`, `S29` | Used-OTP record HMAC, staff-reference HMAC | `HMAC_SHA256` at `hsm` [G1]; the key never leaves the KMS | `HS256` on `oct-HSM` (Premium) [A1] |
| `S23` | Gateway fingerprint HMAC | Held in the gateway's memory to match text (ADR-0038 item 17), so it is a `SecretStore` value, not a KMS key | Same |
| Values (`S01`, `S04`–`S09`, `S11`–`S14`, `S21`, `S22`, `S27`, `Z2`, `Z3`) | Credentials and secrets | Regional Secret Manager, CMEK in region | Key Vault secrets |

`secp256k1`, P-256 and ed25519 are marked "Not recommended" by Google, which advises P-384 or post-quantum algorithms [G1]. ZATCA fixes `secp256k1`, so `Z1` has no choice. Other signing keys use P-256 or P-384 as the consuming contract or ADR allows; P-384 is preferred where a new choice is made. This ADR changes no contract.

Key rings and keys are named by opaque ids, never a tenant name or VAT number, because whether they can ever be deleted is UNVERIFIED. Regional secrets can be accessed only "by applications or services running within the same location" [G4], so deploy jobs (`S18`) and any caller in another region need a path inside the region; that path is INF-002/INF-003's.

### 3. The ed25519 limit (ADR-0129 Decision item 5)
`S15` is per environment, not per tenant or region. Neither backend holds ed25519 in an HSM [G1][A1][A2]. The same limit hits the country-pack publisher key: [ADR-0071](ADR-0071-country-pack-store-and-signed-loader.md) 1.5 envelopes are ed25519 (`contracts/country-pack-store.md` assumption 2; ADR-0068's DDL-gate grant and ADR-0116's signed tool sets also name ed25519 and need the same sweep), and that key has no id in the secrets-management.md inventory (an item 14 gap for its owner). Options for `S15` (the same choice applies to the country-pack key):
- **(a) Google `software` key for `S15`, used for every region.** The key stays inside Cloud KMS and is not exportable, but is not HSM-backed. Google's ed25519 is PureEdDSA, which "takes raw data as input instead of hashed data" [G1], so every artifact payload, including UAE tenants' artifacts, would be sent to a Google region in Saudi Arabia or Qatar. Whether that is a cross-border transfer of tenant content is a question for counsel.
- **(b) Change the compiled-artifact contract from `ed25519` to ECDSA P-384** (`ES384`), which both backends hold at HSM level [G1][A1]. Signing then takes a digest, so artifact content never leaves the region. `contracts/` is Eldon's lane: this needs his ADR and PR, and a migration for already-signed artifacts (none in production).
- **(c) Per-region `S15` keys** with (a) in Google regions and no ed25519 in Azure: leaves UAE without a solution.
- **Proposed: (b), founder decision required (question FQ1).** Until it is decided, no production `S15` key is created; non-production may use (a).

### 4. Provider access and foreign-law exposure
Google and Microsoft are US companies (ADR-0129 Risks). What each provider offers, as read:
- **Google, Dammam.** Two routes [G12]: "Sovereign Controls Foundation/Advanced by CNTXT", where "CNTXT augments Google Cloud by offering a managed Cloud External Key Manager (EKM) with Key Access Justifications (KAJ)"; or "KSA Data Boundary with Access Justifications", which is "restricted to customers with a billing address that is located outside of KSA" [G13] and lists Cloud KMS, Cloud HSM and Secret Manager among its products [G14]. KAJ lets us "set a policy on Cloud KMS keys to view, approve, and deny key access requests depending on the provided justification code" for select data boundaries [G11]. Limit: `external` and `external-vpc` levels list only P-256 and P-384 for elliptic-curve signing and are "limited to symmetric encryption and asymmetric signing" [G1], so an external key manager can hold `S10a` (symmetric) and P-256/P-384 signing keys, never `Z1` or an ed25519 key.
- **Google, Doha.** A "Qatar Data Boundary" "sets data location controls to support Qatar-only regions" [G13]. Whether KAJ approve/deny is available with it: UNVERIFIED.
- **Azure, UAE North.** Microsoft states Key Vault and Managed HSM "are designed, deployed, and operated so that Microsoft and its agents are precluded from accessing, using, or extracting any data that's stored in the service, including cryptographic keys" [A10], and that for Managed HSM "Microsoft personnel have no way of recovering the security domain" [A10]. Customer Lockbox's supported-services list does not include Key Vault [A11] (it includes Storage, AKS, PostgreSQL and VMs). Managed HSM external key management exists for customer-managed-key encryption at rest [A8]; its fit for us is not researched.
- None of these removes the 18 U.S.C. 2713 exposure ADR-0129 records; they add approval or logging around provider access. Which package to buy, through whom, is question FQ3.

### 5. Limits on the signer enforced outside the signer (ADR-0038 residual risk 4)
1. **Key policy per identity.** Each Saudi tenant gets its own key ring in Dammam; `roles/cloudkms.signerVerifier` (or a custom role with sign only) is granted at key-ring or key level, the lowest level being CryptoKey [G9], to that tenant's own signer workload identity only (the inventory already calls the `Z1` reader an "isolated per-tenant signer service"). A compromised signer identity can then sign only with its own tenant's keys. Whether the signer runs as one identity per tenant is a design choice for CMP-004 and ADR-0042; if it runs as one shared identity, this limit is lost and residual risk 4 stands in full.
2. **Quotas are not a limit we rely on.** Since 2024-10-28 KMS allows "over-quota requests for hardware (Cloud HSM) keys as long as the Cloud KMS system is not overloaded" [G10]. A per-unit rate cap therefore stays in the signer, and the outside check is the audit reconciliation in point 3.
3. **KMS audit logs reviewed outside the signer.** Sign calls are Data Access audit log entries [G6], and Data Access audit logs "are disabled by default for all services except some BigQuery services" [G7]. This ADR requires Data Access logs (`DATA_READ`, `DATA_WRITE`, `ADMIN_READ`) on for `cloudkms.googleapis.com` and `secretmanager.googleapis.com` in every production project, routed in-region to our audit store (SEC-008). The audit page read describes a `caller_provided_context` field, "context from the caller" [G6]; the signer can set it, so a compromised signer can also forge it. The page read does not show the signed digest in the entry (UNVERIFIED). So a job that does not share the signer's identity reconciles **counts**: KMS sign calls per key per time window against the compliance store's signed-ICV records, with an alert on any excess. It catches extra signatures, not a payload swapped inside a counted call. On Azure, Key Vault logging is something you enable, written as `AuditEvent` entries [A5]; the same diagnostic settings and reconciliation apply.
4. **Admin and use split at the provider: predefined roles are not enough.**
   - Google: `roles/cloudkms.admin` excludes "cryptographic operations" [G9] but includes `cloudkms.cryptoKeys.setIamPolicy` and `cloudkms.keyRings.setIamPolicy` [G9], so a key admin can grant itself sign rights. The split holds only with IAM deny policies, which Google names as the guardrail [G8]: deny sign, decrypt, MAC and secret access to every principal except the named workload identities. This ADR requires them.
   - Azure: Key Vault Crypto Officer's data actions are `Microsoft.KeyVault/vaults/keys/*` and Key Vault Administrator's are `vaults/*` [A15], so both include signing. The admin identity uses a custom role without sign, decrypt, unwrap or secret get; neither built-in role is assigned to any standing identity.
   - **The store's real root** is whoever can change IAM: Google organisation and project IAM admins, Azure Owner and User Access Administrator. No standing identity holds these roles; they sit under break-glass custody (founder question 6).

### 6. Durability, restore and losing a region (ADR-0038 item 15, ADR-0129 condition 5)
- **Google keys cannot be backed up.** Key material is confined to its region for life [G2]; there is no export. Only imported keys can be restored "by providing the same original key material" [G5]. Secret Manager backup and restore is Preview and Dammam and Doha are not in its region list [G3]. So losing `me-central2` loses `S10a`, then every `S10b`, then every backup encrypted under them, even backups held elsewhere, and every `Z1` (ZATCA renewal with new keys).
- **Azure** replicates Key Vault to UAE Central [A6][A7]; failover is Microsoft's decision, "best-effort", and the vault is read-only after it [A6]. Key Vault backups "can't be decrypted outside of Azure" and restore only within "the same Azure subscription and Azure geography" [A6]. Managed HSM can be re-created from a full backup and its security domain [A9].
- ADR-0038 item 15 asks for the store and key metadata backed up in-country and a tested restore before any production secret. For Google, that is possible for secret values (our own export job, encrypted, in-country) and for key metadata, not for KMS key material. Options for `S10a` are question FQ4; this ADR does not decide them.

### 7. Waiting period before destruction (criterion 6, D-3, SEC2-038)
Google: key versions are scheduled for destruction, default 30 days, custom duration set at key creation, and an organisation policy can enforce a minimum [G5]; the allowed range is UNVERIFIED (not in the page text read). Azure: soft-delete retention is 7 to 90 days, fixed per vault at creation; purge protection "is not enabled by default" [A4] and is required here. Because Azure's period is one value per vault, D-3's 30 days (tenant keys) and 7 days (ZATCA keys after renewal) need separate vaults; ZATCA keys are not on Azure, so every UAE vault uses 30 days.

## ADR-0038 items 1 to 21
"App" means the item is met by our own code or process and does not depend on the backend; the backend only must not block it.

| Item | How it is met on these backends | Status |
|---|---|---|
| 1 One store per environment and region; `S10a`/`S10b` | Table 1: KMS plus regional Secret Manager per region and environment; Key Vault per environment in UAE North; `S10a` symmetric HSM keys wrap `S10b` [G1][A1] | Met in design |
| 2 Signing keys in KMS/HSM where the algorithm is supported | Table 2; every signing key at HSM except `S15` (section 3) | Open on `S15` (FQ1) |
| 3 Non-exportable `secp256k1` signer; no digest oracle | `Z1` at `hsm` in Dammam [G1][G2]; recompute-and-check logic is App (signer) | Partly: the KMS part is met in design (CMP-004 to prove); the issuance-record proof (steps 2 and 3) waits for item 12 |
| 4 One key and CSID per unit; OTP rules | Key ring per tenant, one key per unit (section 5.1); OTP rules App | Met in design |
| 5 Least privilege by workload identity; admin/use split | GKE Workload Identity Federation gives "short-lived access tokens instead of service account keys" [G15]; Azure Entra Workload ID uses OIDC federation [A12] (max 20 federated credentials per managed identity [A12]); federated credentials are unsupported on user-assigned identities only in Malaysia South [A14]; admin/use split only with deny policies and a custom Azure admin role (section 5.4) | Met in design; GKE in Dammam UNVERIFIED (ADR-0129) |
| 6 No human reads C4; break-glass | Store root and KMS admin roles held by no standing human; break-glass grants are time-boxed. Google's IAM docs list a Privileged Access Manager for "temporary elevated access" (navigation of [G20] only; behaviour UNVERIFIED); Azure equivalent not researched (UNVERIFIED). Two-founder approval enforcement at the provider: UNVERIFIED | Open (FQ6) |
| 7 Rotation, dual-slot | App for values. Cloud KMS "does not support automatic rotation of asymmetric keys" [G19]: `S02`, `S15`, `S16` rotation is our scheduled job | Met in design |
| 8 No side channels | App; provider logs never contain values (Secret Manager and KMS audit entries carry names, not payloads: UNVERIFIED until tested) | Met in design, test SEC2-T08 |
| 9 Decided-now list | No change | n/a |
| 10, 11 Pilot fallback signer | Dammam lists `secp256k1` at HSM [G1][G2]; if CMP-004 passes there, the fallback has no remaining use | Founders (FQ2) |
| 12 Signer authorisation | Depends on ADR-0042's compliance store | **Open**; not met by this ADR |
| 13 Break-glass logging and review | Off-box log: provider audit logs routed to SEC-008 (section 5.3); review App | Met in design once SEC-008 exists |
| 14 Inventory completeness | `S25`, `S28`–`S30` placed in table 2. The store root is the IAM-admin roles (section 5.4), held by no standing identity. No unseal material on these managed services; Azure Managed HSM security-domain keys would need ids if Managed HSM is used. The ed25519 country-pack publisher key (section 3) has no id | Partly: the country-pack key needs an id from its owner |
| 15 Durability and restore | Section 6 | **Open** (FQ4) |
| 16 Shared readers | KMS key-level grants per tenant [G9]; Key Vault roles can be set "on individual keys, secrets, and certificates" [A3], though Microsoft does "not recommend" it, so per-tenant UAE vaults are proposed instead. Per-call tenant context from the platform via IAM conditions: UNVERIFIED | Partly met; residual risk 4 stays for `S09`, `S10b`, `S12` |
| 17 Fingerprints | App; `S23` is a value (table 2) | Met in design |
| 18 Provisioning identity | App plus workload identity (item 5). How a workload proves its tenant before an `S03` certificate is INF-002's | Waits for INF-002 |
| 19 No clear secrets on disk for pilot or production | App (engine `site_config.json` work); provider-independent | Waits for PLT-003 |
| 20 ZATCA lifecycle | Disable a key version at once; destroy only after the ADR-0040 item 16 gate, then scheduled destruction [G5] | Met in design |
| 21 OTP lock and used-OTP record | `S25` is a KMS HMAC key at HSM in Dammam [G1]; records store the key version. Where the lock and record live is for ADR-0042's compliance store | Partly open (store choice) |

## secrets-management.md section 3: the eight criteria
| # | Criterion | Google Dammam / Doha | Azure UAE North |
|---|---|---|---|
| 1 | Runs in the tenant's region | KMS and regional Secret Manager in both regions [G2][G3]; key material confined to region [G2] | Key Vault Premium HSM keys in UAE North UNVERIFIED (table 1); Key Vault in UAE North, replicated to UAE Central [A6][A7]; Managed HSM "doesn't store/process customer data outside the region" [A8] |
| 2 | Non-exportable `secp256k1` signing | Yes at `hsm` / `hsm-single-tenant` [G1]; Dammam HSM "Yes" [G2]. Not tested (CMP-004) | `P-256K` on `EC-HSM` [A1]; not needed for UAE |
| 3 | Separate admin and use roles | Only with IAM deny policies: the admin role can set IAM policy [G8][G9] (section 5.4) | Only with a custom admin role: Crypto Officer and Key Vault Administrator include signing [A15]; Managed HSM has Administrator, Crypto Officer, Crypto User, Policy Administrator, Crypto Auditor [A13] (data actions not read) |
| 4 | Per-call audit log exported to our store | Yes once Data Access logs are turned on [G6][G7] (off by default) | Yes once logging is enabled [A5] |
| 5 | Workload identity, no static root credential | GKE Workload Identity Federation [G15] | Entra Workload ID [A12]; UAE North not on the unsupported-region list [A14] |
| 6 | Waiting period before destruction | Default 30 days, minimum enforceable by policy [G5] | 7 to 90 days, purge protection required [A4] |
| 7 | Licence fits SaaS use | Managed services under provider terms; no open-source licence involved. Provider terms not read (ADR-0129): UNVERIFIED, LEG-004 | Same |
| 8 | Cost per tenant and per signature | HSM EC key version about US$2.50 a month (US$0.003424658 an hour) for the first 2,000 [G16]; HSM key operations US$0.15 per 10,000 (shortlist, read 2026-12-10), so about US$0.000015 a signature; regional secret versions free up to 6, then about US$0.06 a month each, access US$0.03 per 10,000 after 10,000 [G17]. Single-tenant Cloud HSM US$4.79 an hour per instance (about US$3,500 a month) [G16]. Dammam regional price differences: UNVERIFIED | HSM EC key US$5.00 a month, operations US$0.15 per 10,000 (shortlist section 5.2, read 2026-12-10; Azure price page did not render prices on 2026-12-17, UNVERIFIED today) |

Rough per-tenant figure, Saudi tenant with 3 e-invoice units and about 20 secrets, 3,000 invoices a month: 3 `Z1` keys (US$7.50), secrets (about US$1), signatures (under US$0.01), plus its share of `S10b` and logging. Logging volume and cost are UNVERIFIED.

## Alternatives rejected
- **Global or automatically replicated Secret Manager secrets.** They are not region-bound [G3]; fails criterion 1.
- **Single-tenant Cloud HSM for every region now.** Not available in Doha [G2]; about US$3,500 a month per instance [G16]. Kept as question FQ5 for Dammam.
- **Self-hosted OpenBao or Vault.** ADR-0038 already rejects them for `Z1`; on these providers the managed store meets the criteria without running a store ourselves.
- **External key manager for every key.** Cannot hold `secp256k1` or ed25519 [G1].

## Consequences
- **Easier:** one interface (`SecretStore`, `Signer`) with two backends; per-tenant key rings give a provider-enforced limit on the signer; costs are small next to compute.
- **Harder:** two providers' IAM, logging and backup models; data-access logging must be switched on and paid for; Google key material has no backup, so region loss is permanent for `S10a` and `Z1`.
- **Unchanged residual risks:** ADR-0038 residual risks 1 to 5 stand, except that risk 4 for `Z1` is narrowed to one tenant per signer identity if section 5.1 is adopted.
- **Proposed follow-ups (for their owners; not done here):** secrets-management.md D-1 records this ADR; ADR-0129 condition 1 points here; INF-005 already depends on INF-018; an Eldon-lane contract ADR if FQ1 picks (b); CMP-004 adds the lower-S check and one-identity-per-tenant signer test; SEC-004 tests section 5.1.
- **Must be done before any production secret:** this ADR accepted after its own RULES 42 review; FQ1 to FQ6 answered; Data Access logs on; restore tested (item 15); ADR-0129 accepted.

## Questions for the founders (not decided here)
FQ = founder question in this ADR; these are not the `Q-` numbers of open-questions.md.

- **FQ1 Compiled-artifact signing key.** (b) change the contract to P-384 (Eldon's lane), (a) Google software key, or (c) per-region keys. Proposed: (b).
- **FQ2 Pilot fallback signer (ADR-0038 items 10, 11, D-4).** Withdraw it formally once CMP-004 passes in Dammam, or keep it proposed.
- **FQ3 Provider-access package.** For Dammam: CNTXT Sovereign Controls (needs CNTXT, a KSA billing path) or KSA Data Boundary with Access Justifications (billing address outside KSA only), or none; for Doha: Qatar Data Boundary or none; for UAE: rely on Microsoft's stated controls or add Managed HSM. Ties to LEG-010 (billing) and counsel on 18 U.S.C. 2713.
- **FQ4 Region loss for `S10a` (ADR-0129 condition 5).** Accept that losing Dammam or Doha makes every backup unreadable; or use an imported `S10a` whose material is escrowed offline in-country under two-person custody (weakens non-exportability for that one key); or a second in-country key location if one appears.
- **FQ5 Single-tenant Cloud HSM in Dammam** (about US$3,500 a month) or multi-tenant `hsm`.
- **FQ6 Break-glass at the provider.** Which mechanism enforces two founders and a one-hour box on KMS admin and store root (Google Privileged Access Manager, Azure Privileged Identity Management; both UNVERIFIED for this use).

## Sources (all accessed 2026-12-17)
- [G1] Cloud KMS algorithms: https://docs.cloud.google.com/kms/docs/algorithms
- [G2] Cloud KMS locations: https://docs.cloud.google.com/kms/docs/locations
- [G3] Secret Manager locations: https://docs.cloud.google.com/secret-manager/docs/locations
- [G4] Regional secrets overview: https://docs.cloud.google.com/secret-manager/docs/regional-secrets-overview
- [G5] Destroy and restore key versions: https://docs.cloud.google.com/kms/docs/destroy-restore
- [G6] Cloud KMS audit logging: https://docs.cloud.google.com/kms/docs/audit-logging
- [G7] Configure Data Access audit logs: https://docs.cloud.google.com/logging/docs/audit/configure-data-access
- [G8] Cloud KMS separation of duties: https://docs.cloud.google.com/kms/docs/separation-of-duties
- [G9] Cloud KMS permissions and roles: https://docs.cloud.google.com/kms/docs/reference/permissions-and-roles
- [G10] Cloud KMS quotas: https://docs.cloud.google.com/kms/quotas
- [G11] Key Access Justifications overview: https://docs.cloud.google.com/assured-workloads/key-access-justifications/docs/overview
- [G12] Dammam region access: https://docs.cloud.google.com/docs/dammam-region-access
- [G13] Assured Workloads data boundaries: https://docs.cloud.google.com/assured-workloads/docs/data-boundaries
- [G14] Assured Workloads supported products: https://docs.cloud.google.com/assured-workloads/docs/supported-products
- [G15] GKE Workload Identity Federation: https://docs.cloud.google.com/kubernetes-engine/docs/concepts/workload-identity
- [G16] Cloud KMS pricing: https://docs.cloud.google.com/kms/pricing
- [G17] Secret Manager pricing: https://docs.cloud.google.com/secret-manager/pricing
- [G18] Secret Manager CMEK: https://docs.cloud.google.com/secret-manager/docs/cmek
- [G19] Cloud KMS key rotation: https://docs.cloud.google.com/kms/docs/key-rotation
- [G20] IAM Workload Identity Federation (page navigation lists Privileged Access Manager): https://docs.cloud.google.com/iam/docs/workload-identity-federation
- [A1] Key Vault key types: https://learn.microsoft.com/en-us/azure/key-vault/keys/about-keys-details
- [A2] Managed HSM key types: https://learn.microsoft.com/en-us/azure/key-vault/managed-hsm/about-keys-details
- [A3] Key Vault RBAC guide: https://learn.microsoft.com/en-us/azure/key-vault/general/rbac-guide
- [A4] Key Vault soft delete: https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview
- [A5] Key Vault logging: https://learn.microsoft.com/en-us/azure/key-vault/general/logging
- [A6] Key Vault reliability and recovery: https://learn.microsoft.com/en-us/azure/key-vault/general/disaster-recovery-guidance
- [A7] Azure paired regions: https://learn.microsoft.com/en-us/azure/reliability/regions-paired
- [A8] Managed HSM overview: https://learn.microsoft.com/en-us/azure/key-vault/managed-hsm/overview
- [A9] Managed HSM disaster recovery: https://learn.microsoft.com/en-us/azure/key-vault/managed-hsm/disaster-recovery-guide
- [A10] Key sovereignty and control (Managed HSM): https://learn.microsoft.com/en-us/azure/key-vault/managed-hsm/mhsm-control-data
- [A11] Customer Lockbox for Azure: https://learn.microsoft.com/en-us/azure/security/fundamentals/customer-lockbox-overview
- [A12] AKS Workload ID: https://learn.microsoft.com/en-us/azure/aks/workload-identity-overview
- [A13] Managed HSM built-in roles: https://learn.microsoft.com/en-us/azure/key-vault/managed-hsm/built-in-roles
- [A14] Workload identity federation considerations (unsupported regions): https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation-considerations
- [A15] Azure built-in roles, security (Key Vault role data actions): https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/security
- Prices also from [hosting-shortlist.md](../architecture/hosting-shortlist.md) section 5.2 (read 2026-12-10).

## Supersedes
none. Proposes follow-ups to secrets-management.md D-1 and ADR-0038 items 10, 11 and 15 through their owners; it edits neither.
