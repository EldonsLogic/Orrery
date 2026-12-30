# SEC-024: paper check of two key services, the engine paths of a removed person, and the new ADR-0040 step

Plan ID: SEC-024. Text only, a paper check. Written by Claude Opus 5.5 for the partner side under the #950 split ([comment 8205387132](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8205387132)). Companion of [ADR-0185](../decisions/ADR-0185-direct-changes-and-the-drift-checks-own-identity.md). Neither provider is chosen (ADR-0038 item 9; INF-001). This is a paper check, not a test: nothing was run against either service.

Method: every page below was fetched on 2026-12-30 and turned into text. Each quote was searched for again in that text. The words in quotation marks are the page's own. A need without such words is marked UNVERIFIED.

## 1. What ADR-0087 wants of the key service

G = Google Cloud KMS, A = Azure Key Vault. Pages (all accessed 2026-12-30):
- G-roles https://cloud.google.com/kms/docs/resource-hierarchy
- G-perm https://cloud.google.com/kms/docs/reference/permissions-and-roles
- G-cond https://cloud.google.com/iam/docs/conditions-overview
- G-alg https://cloud.google.com/kms/docs/algorithms
- G-rot https://cloud.google.com/kms/docs/key-rotation
- G-loc https://cloud.google.com/kms/docs/locations
- G-log https://cloud.google.com/kms/docs/audit-logging
- G-audit https://cloud.google.com/logging/docs/audit
- G-pam https://cloud.google.com/iam/docs/pam-overview
- G-del https://cloud.google.com/kms/docs/destroy-restore
- G-aad https://cloud.google.com/kms/docs/additional-authenticated-data
- A-rbac https://learn.microsoft.com/en-us/azure/key-vault/general/rbac-guide
- A-keys https://learn.microsoft.com/en-us/azure/key-vault/keys/about-keys-details
- A-hsm https://learn.microsoft.com/en-us/azure/key-vault/managed-hsm/overview
- A-ids https://learn.microsoft.com/en-us/azure/key-vault/general/about-keys-secrets-certificates
- A-reg https://learn.microsoft.com/en-us/azure/reliability/regions-list
- A-rel https://learn.microsoft.com/en-us/azure/reliability/reliability-key-vault
- A-log https://learn.microsoft.com/en-us/azure/key-vault/general/logging
- A-pim https://learn.microsoft.com/en-us/entra/id-governance/privileged-identity-management/pim-resource-roles-approval-workflow
- A-del https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview

| Need (ADR-0087) | Google Cloud KMS | Azure Key Vault |
|---|---|---|
| 1. Decrypt granted by policy to one identity, standing (section 8, line 205) | Yes, on paper. G-roles: "You can allow and deny access to keys using Identity and Access Management (IAM) permissions and roles. You can't manage access to a key version." G-perm names the role "(roles/cloudkms.cryptoKeyDecrypter)". | Yes, on paper. A-rbac: "Azure RBAC for key vault also allows users to have separate permissions on individual keys, secrets, and certificates." The same page warns: "Assigning roles on individual keys, secrets and certificates is not recommended." |
| 1b. Decrypt as a time-boxed grant (line 251; founder question 6 open) | Yes for a service account, on paper. G-cond shows a condition "request.time < timestamp('2021-01-01T00:00:00Z')" and one that "ensures that the policy in the binding is only enforced for service accounts". | UNVERIFIED for a workload identity. The pages read cover time-limited activation for people (PIM), not for a managed identity. |
| 2. Separate signing keys; one key for one use | Enforced. G-roles: "all versions of a key have the same purpose. A key's purpose can't be changed after the key is created." So `assignment-audit-key` (sign and encrypt) needs two keys on G. | Restrictable, not enforced. A-keys: "You can restrict any of the cryptographic operations on a per-key basis by using the key_ops property of the JWK object." |
| 3. No export | UNVERIFIED. No sentence on the pages read says key material cannot be exported. | Yes, for a key created without a release policy. A-keys: "The service doesn't support EXPORT operations. Once a key is provisioned, you can't extract it or modify its key material." Exception, A-hsm: "Release an exportable HSM-protected key only to a workload that presents a valid Microsoft Azure Attestation token". So keys must be created non-exportable. |
| 4. Version pinning; old versions kept | Yes. Operations are per version, for example G-alg "cryptoKeyVersions.macSign". G-rot: "Previous key versions remain active and incur costs until they are destroyed." | Yes. A-ids: "An object-version is a system-generated, 32 character string identifier that is optionally used to address a unique version of an object." |
| 5. Region pinning per country | Saudi Arabia and Qatar only. G-loc lists "me-central1" (Doha) and "me-central2" (Dammam). It lists no location in the UAE or Egypt. G-roles: "Cloud KMS resources can't be moved to a different location after they are created." Cloud HSM in Doha is "Multi-tenant only". | Saudi Arabia, Qatar and the UAE; Egypt none. A-reg rows: Qatar Central, paired region "N/A", Doha; Saudi Arabia East, paired region "N/A", Dammam; UAE North (Dubai) paired with UAE Central (Abu Dhabi). A-rel: "If the region has a paired region and that paired region is in the same geography as the primary region, the contents are also replicated to the paired region." So UAE keys copy to the other UAE region. Whether Key Vault and Managed HSM are offered in each of these regions: UNVERIFIED. |
| 6. An audit line per use | Yes, but off by default. G-audit: "Except for BigQuery, Data Access audit logs are disabled by default". G-log: "Methods that require an IAM permission with the type property value of DATA_READ, DATA_WRITE, or ADMIN_READ generate Data Access audit logs." Where the log is stored (in-country): UNVERIFIED. | Yes, once logging is enabled. A-log: "When you enable logging, a new container called insights-logs-auditevent is automatically created" and "All key operations have the Key<action> format, such as KeySign and KeyList." Whether it is on by default, and where the log is stored: UNVERIFIED. |
| 6b. Tenant id as encryption context, visible in the log (line 251) | Bound, but not shown to be logged. G-aad: "Cloud KMS will not decrypt ciphertext unless the same AAD value is used for both encryption and decryption." Whether the value appears in the audit log: UNVERIFIED. | UNVERIFIED on both points. |
| 7. Two founders for the exceptional use | Only in preview. G-pam: "Administrators can mandate up to five approvals per level", under a "Preview" label (the "Pre-GA Offerings Terms"). Whether a workload can be the requester: UNVERIFIED. | No two-person rule. A-pim: "Requests are resolved by the first approver who approves or denies." |
| 8. Deletion with a waiting time | Yes. G-del: "The default scheduled for destruction duration is 30 days. You can set a custom scheduled for destruction duration for a key during key creation." | Yes, if purge protection is on. A-del: "it remains recoverable for a configurable period of 7 to 90 calendar days"; "Purge protection is an optional Key Vault behavior and is not enabled by default." |
| 9. HMAC inside the service, old versions kept (`audit-staff-ref-key`) | Yes. G-alg lists the purpose "MAC signing" with "cryptoKeyVersions.macSign". | Premium or Managed HSM only. A-keys lists "HS256 - HMAC using SHA-256" under the algorithms "supported with oct-HSM (symmetric/AES) keys in Azure Key Vault Premium" (author's reading: the HMAC list falls under that sentence). |

What this means (author's reading, not a vendor fact):
- Neither service gives a two-person approval on a key that ADR-0087 could rely on. The two-founder rule stays in the writer (ADR-0087 section 2), as written.
- On Google there is no location in the UAE or Egypt. On Azure there is none in Egypt (ADR-0060 item 14: a market without an in-country store is not served).
- On Google, a key that signs and encrypts (`assignment-audit-key`) has to be two keys. Line 251 already asks this.
- Logging must be switched on and checked before any key is used, on both services.

## 2. Engine paths by which a removed person keeps access

Source: the pinned engine named in `infra/dev/docker/engine-pins.json`, frappe 15.131.0 at commit `60bcacf2d515f87b31365c9c236740c1d9d938bb`. The checkout's tree id `cee5eb7b51aa37cd07c7ca169858f659d05c0da3` equals the pinned tree. Files are cited as `frappe@60bcacf path:line`. ERPNext 15.129.2 and HRMS 15.64.8 were not read, so their own scheduled jobs and links are not covered.

Our side ([contracts/engine-adapter.md](../../contracts/engine-adapter.md) section 5.9): "Shadow users have no password, API key or email delivery and cannot sign in." "Removing a member disables, never deletes, the shadow user." The adapter writes a member through `User.save()` (apps/engine/change_engine/change_engine/adapter/frappe_backend.py:4704-4718), so the engine's own hooks run.
- It sets `enabled` from the member's status and the roles from the `roleIds` the sync sends. A disabled member keeps whatever roles the sync lists. The contract does not require them to be empty, and a fixture sends a disabled member with a role (apps/engine/change_engine/change_engine/tests/test_bpl_027_fixture_real_adapter.py:2124).
- The adapter's site session sets no `frappe.local.login_manager` (no such name in frappe_backend.py). So the engine's logout-on-disable hook does not run there, and only the per-request `validate_user` closes a session.
- The act-as hook refuses a disabled shadow user (frappe_backend.py:4813-4814, :4831).

| Path | Where (pinned source) | Closed when the sync arrives | What stops it if no sync arrives (ADR-0087:136 item (8)) |
|---|---|---|---|
| Session cookie | `frappe@60bcacf frappe/sessions.py:309-320` (resume calls `validate_user`); `:241-246` (checks the cached `enabled`); `frappe/core/doctype/user/user.py:190, 271-278` (logout on disable, only when `frappe.local.login_manager` exists) | the next request fails `validate_user`; the logout hook does not run in the adapter (above) | the gateway denies first; a shadow user cannot sign in. A direct write to `enabled` would also skip the cache clear |
| Act-as per request (ours) | frappe_backend.py:4813-4814, :4831 | refused for a disabled shadow user | the gateway denies first |
| API key | `frappe/auth.py:714-737`: the key is looked up on an enabled record of the doctype the `Frappe-Authorization-Source` header names; for a doctype other than User, that record's `user` is set with no check that the User is enabled | disable, for keys on User only | none exists on a shadow User by contract; keys on another doctype that names the user: UNVERIFIED whether any such doctype holds one |
| OAuth token | `frappe/oauth.py:238-244` (expiry, not revoked, user enabled) | disable | needs a sign-in to obtain, which a shadow user cannot do |
| Queued background job | `frappe/utils/background_jobs.py:193-204` (`set_user(user)`, no `enabled` check) | **nothing** | **nothing: the engine acts by itself**. Whether a request through our gateway can enqueue a job as a shadow user: UNVERIFIED |
| Scheduled report email | `frappe/email/doctype/auto_email_report/auto_email_report.py:138-152` (the report runs with `user=self.user`), `:251-269` (mails `email_to`), `:307-322` (the scheduler queues every enabled report) | **nothing** (no user check in these lines) | **nothing: the engine acts by itself**, and mails go to the report's own recipients. Whether a shadow user can own a scheduled report through our gateway: UNVERIFIED |
| Auto repeat | `frappe/automation/doctype/auto_repeat/auto_repeat.py:233-256` (creates documents when the owner has read permission; no `set_user` in these lines); `frappe/permissions.py:510-535` (`get_roles` reads `Has Role`, not `enabled`) | only if the sync also sends no roles (above) | **nothing: the engine acts by itself** on the owner's permission while the roles stay. Auto Repeat is in use on our engine (apps/engine/change_engine/change_engine/outgoing_mail.py:48); whether a shadow user can own one: UNVERIFIED |
| Share of a document | `frappe/permissions.py:162` (`false_if_not_shared`) | still there after a disable or a role removal | used only by a request or a job as that user (rows above) |
| Assigned document | no permission comes from an assignment in `frappe/permissions.py`; mails toggled at `user.py:281` | disable | shadow users get no mail |
| Signed workflow link | `frappe/utils/verified_command.py:29-52` (no expiry); `frappe/workflow/doctype/workflow_action/workflow_action.py:128-149` (guest page), `:157` (confirm needs a session) | needs a session | shadow users get no mail; whether the gateway passes this route: UNVERIFIED |
| One-time login link | `frappe/www/login.py:195-201` (`login_as`, then `validate_user`) | disable | shadow users get no mail |
| Print link with key | `frappe/core/doctype/document_share_key/document_share_key.py:27-29` (90 days by default); `frappe/www/printview.py:381-388` | **nothing**: tied to the document, not the user | only the gateway, if it never passes the print route: UNVERIFIED |
| Open live socket | `realtime/middlewares/authenticate.js:33-53` (checks only at connect) | **nothing** until it disconnects | only the gateway, if it never passes the socket: UNVERIFIED |

So item (8) is not shown to be safe. Three paths exist by which the engine acts without the gateway on a user's behalf: queued jobs as the user, scheduled report emails run with the user's permissions, and auto repeat on the owner's permission while the roles stay. Whether a shadow user can reach each of them through our gateway is UNVERIFIED. Steps that would close them, as proposed words for the adapter contract (Eldon's lane, not changed here): when a member is removed, the sync (1) drops that user's queued jobs, (2) disables the scheduled reports and auto repeats that user owns, (3) sends no roles for a removed member and removes the user's shares together with the disable, and (4) revokes print keys that user created. While a tenant is denied (no sync reaches the engine), the scheduler and the workers of that site stop for the denied tenant, as ADR-0040 step 1 already does at tenant level ("scheduled jobs and e-mails stop too"). This is the stricter option. Whether the gateway passes any engine route (print, socket, method): UNVERIFIED, for the gateway owner (PLT-031).

## 3. The new step ADR-0040 needs (proposed words only)

ADR-0040 is **Proposed** on `main`, not Accepted. The coordinator's brief called it accepted. It is not edited here either way. ADR-0087:251 asks for "a new deprovisioning step in ADR-0040 ... with `verify_and_certify` probing the store only after the rows are deleted". Item 15 already has the new sentence. The step list of item 8 has no step for it.

ADR-0087:210 puts the store's row delete "in the same phase in which the ADR-0040 `crypto_shred` step destroys the tenant key". It does not say which comes first. Recommended, the stricter order: the store's delete first. If the store refuses, for example because the tenant is `unreconciled`, the key still exists, so a reconciliation can still decrypt.

Proposed new step, inside the phase of step 7 and before its key destruction, in ADR-0040 item 8:

> 7a. `delete_assignments`: in the phase of step 7, after the recovery window and the legal-hold check, and before step 7 destroys the tenant key, call the role-assignment store's `assignment-write.deprovision_tenant` for this tenant (ADR-0087 section 9, D4). The store checks the deletion evidence itself, writes its tombstone in the sink first and then in the store, and reports completion only when both are written. This service never deletes store rows, and `delete_site` never touches them. A refusal (for example while the tenant is `unreconciled` or denied) parks the step, and step 7 does not destroy the key meanwhile; the step is retried and never skipped. Step 8 probes the store only after this step is `done`.

Also proposed, for step 1 (`close_access`): "and call `assignment-write.start_deprovision` with the owner's signed deletion request, or with the trial evidence, before any other close (ADR-0087 sections 3 and 9); a refusal stops the workflow". ADR-0087:168 names the provisioning service as the caller of both methods. Open point: `start_deprovision` empties every member's effective set (ADR-0087:210, "from `start_deprovision` until then the tenant is locked for everyone"), and that may also shut the one correction login both founders kept for the e-invoice drain (ADR-0040 item 8 step 1, Q-953; answer 4a). Neither record settles how the two fit, so these words do not settle it either. Until it is settled, the step 1 words are not proposed for use.

## Not checked
- No call against either service was made; every row above is paper.
- Prices, quotas and latency were not checked.
- Whether each service offers KMS, HSM and logging in each named region was checked only where a row says so.
- ERPNext and HRMS sources were not read.
- The gateway's routes were not read.
