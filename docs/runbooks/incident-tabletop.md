# Incident tabletop pack

Status: draft
Owner: eldon
Gate: G3 (SEC-034; feeds SEC-013, CMP-017)
Plan: [../security/incident-response.md](../security/incident-response.md) (severity table, process, roles)

## Purpose
Three scripted, talk-through exercises for the founders and the named external adviser. Documents only: nobody touches a live system, no real customer data, no real keys. Run each exercise once before the first paying customer, record the score sheet in a session log, and file every gap as a plan row.

## How to run
1. Facilitator reads one inject at a time; players say what they do and who decides. Nobody reads ahead.
2. Roles follow the response plan: incident lead, communications lead, technical lead. With two founders, one person holds two roles; say out loud who holds which.
3. Players may name an audit-log evidence source but must not invent events that do not exist; a missing event is a finding, not an assumption.
4. Stop at the last inject, fill in the score sheet, list gaps.

## Common rules for all three
- Severity labels come from the response plan table: Sev 1 is confirmed data exposure, cross-tenant access, signing key compromise; Sev 2 is suspected exposure or e-invoice submission failing.
- Evidence source means the platform audit log (SEC-008 chain) or the in-country platform security stream; the exact event class names are not frozen, so each scenario names the class by meaning and the exercise checks that the real name exists when SEC-008 lands.
- Regulator-notice clock answers are all UNVERIFIED: PDPL (KSA, UAE), Egypt and Qatar duties and deadlines wait for CMP-064 (Egypt and Qatar map) and CMP-017 (PDPL programme). Players write down the question; they do not state a deadline as fact. Counsel (LEG-012) decides the real answers.
- Customer notices are stubs for counsel, never sent as written. Tenants are the owners of their data; we notify them first and they decide on notices to their own staff and customers where law allows.

---

## Exercise 1: Cross-tenant data exposure

**Sev level:** declare Sev 2 at inject 1 (suspected exposure); promote to Sev 1 at inject 2 (confirmed cross-tenant access). Score each classification from the matching inject.
**Evidence source:** tenant audit log, read events by actor and tenant for the suspect window, plus the platform security stream for any refused or forged-identity events (cross-tenant or tenant-in-payload refusals).
**First containment step:** the technical lead blocks the leaking route for every deployment that could serve it (feature flag, or a route block at the gateway; roll back the release if no flag covers it), then verifies the route is closed with a test request in each region. Suspending known tenants' sessions is an addition, never the only step, because the route could still serve other tenants. Logs are preserved before any fix; the incident lead opens the incident log.

| Inject | Time (T+) | What the players learn |
|---|---|---|
| 1 | 0 min | A customer owner writes to support: an invoice list shows a customer name they do not recognise. |
| 2 | 20 min | A screenshot arrives; the other tenant is a real, different customer in the same region. |
| 3 | 60 min | Audit log shows the read came through a report endpoint added in last week's release; the window is eight days. |
| 4 | 2 h | A second tenant in another region may also be affected; region of that tenant is unclear. |
| 5 | 6 h | The first customer asks in writing whether they must tell the regulator and their own customers. |

**Who decides what**
| Decision | Decides | Consulted |
|---|---|---|
| Open the incident and declare Sev 2 (inject 1) | Incident lead | Technical lead |
| Promote to Sev 1 (inject 2) | Incident lead | Both founders |
| Block the leaking route in every deployment that could serve it and verify it closed in each region (suspending tenants is only an addition) | Technical lead | Incident lead |
| Which tenants and records were read (metadata scope: tenants, time window, counts, from the audit log) | Technical lead from the audit log | External adviser |
| Approve reading tenant record contents, if the finding needs them (PLT-019, ADR-0038 items 6 and 13; break-glass does not cover such reads) | The tenant's owner or admin, before any read | Incident lead (requests the read), technical lead (performs only the approved read) |
| Notify affected tenants | Communications lead | Incident lead, counsel |
| Notify any regulator (we as processor or controller) | Both founders, on counsel's advice | Counsel, adviser |
| Roll back release or ship fix | Technical lead | Incident lead |

**Regulator-notice clock questions (UNVERIFIED until CMP-064 and CMP-017)**
- Are we a processor or a controller for this data, and does the answer change who must notify?
- Which regulator in each of the affected tenants' countries, and does the clock start at discovery, confirmation or awareness by the tenant?
- Does data of a tenant in another country trigger a second clock, and a cross-border transfer question?
- Must we tell the tenant within a fixed time by contract (LEG-012 terms), separate from any law?

**Prompts:** Could we list every record read, per tenant, in under an hour? What if the audit log has a gap? Who talks to the second tenant, and what do they hear first?

---

## Exercise 2: E-invoicing signing key compromise

**Sev level:** Sev 1 (signing key compromise).
**Evidence source:** signer audit records (every signature is audited with unit, invoice counter, invoice hash and key version, never the key) and secret-store or KMS per-call audit exported to the audit store.
**First containment step:** the technical lead blocks the signer for the affected unit (stop signing, refuse new signing requests), disables every key reachable from the compromised identity and revokes that identity's access at the trusted boundary (cloud console, KMS or secret store) promptly, because freezing one signer unit may leave reachable keys usable (ADR-0038 residual risk 4). Tenant consultation and certificate reissue are separate from this immediate containment and follow it.

| Inject | Time (T+) | What the players learn |
|---|---|---|
| 1 | 0 min | An alert: signing calls for one tenant's unit arrive at 03:00 from a worker pool that should be idle. |
| 2 | 30 min | The per-call log shows 40 signatures with hashes that match no invoice in the ledger. |
| 3 | 1 h | A contractor's laptop with a cloud-console session was lost two days ago. |
| 4 | 3 h | The tenant asks if their invoices are still valid and whether they can keep trading today. |
| 5 | 1 day | The tax authority's portal rejects a batch for chain mismatch. |

**Who decides what**
| Decision | Decides | Consulted |
|---|---|---|
| Declare Sev 1, freeze the unit | Incident lead | Technical lead |
| Disable reachable keys and revoke the compromised identity's access (immediate containment, no consultation first) | Technical lead | Incident lead |
| Request a new certificate (reissue, after containment) | Technical lead, with the tenant owner's consent | Counsel on authority duty |
| Tell the tenant what to do about invoices in flight | Communications lead | Incident lead, tenant's accountant |
| Contact the tax authority | Both founders, on counsel's advice | Counsel, tenant |
| Manual or fallback invoicing during freeze | Tenant owner | Accountant, counsel |

**Regulator-notice clock questions (UNVERIFIED until CMP-064 and CMP-017)**
- Does the authority require notice of a compromised key or certificate, and within what time (ZATCA, UAE provider, Egypt, Qatar)?
- What is the revocation and re-onboarding process and how long until the unit can sign again?
- Are the 40 unmatched signatures themselves reportable?
- Is a personal-data clock also running if invoice contents were exposed?

**Prompts:** Which tenants share the pool? How do invoices already submitted stay valid? Where does the tenant record what they did by hand?

---

## Exercise 3: Model provider logs customer data

**Sev level:** Sev 2 at declaration (suspected exposure); raise to Sev 1 when exposure is confirmed (inject 3).
**Evidence source:** the gateway trace record per call (content-free: tenant, model, tokens, audit id) and the audit log capture start and end entries, joined by the one audit id; provider written confirmation is external evidence.
**First containment step:** the technical lead switches model routing for the affected tenants to another approved provider or to the no-model fallback. Before asking for deletion, the incident lead preserves the scoped, authorized evidence (the trace records, the provider's advisory and written confirmations); asks the provider in writing at once to stop further capture and retention, without waiting for evidence or confirmations; then, once evidence is preserved, asks it to delete the existing records and prove it.

| Inject | Time (T+) | What the players learn |
|---|---|---|
| 1 | 0 min | The provider emails an advisory: a logging setting was on for a subset of accounts for 30 days. |
| 2 | 1 h | Our account is in the subset; zero data retention was in our terms. |
| 3 | 4 h | Provider confirms prompts were stored, in a region outside the tenants' country. |
| 4 | 1 day | Gateway traces show which tenants sent prompts in the window and when; what the prompts contained is unknown unless authorized evidence shows it. |
| 5 | 2 days | A tenant in a regulated sector asks for a written account. |

**Who decides what**
| Decision | Decides | Consulted |
|---|---|---|
| Declare Sev 2, raise to Sev 1 | Incident lead | Technical lead |
| Switch routing or disable AI features | Technical lead | Incident lead |
| Preserve scoped, authorized evidence, then demand deletion and written proof from the provider | Incident lead | Counsel |
| Tenants affected and when they sent (prompt contents recorded as unknown unless authorized evidence supports it) | Technical lead from traces | Adviser |
| Notify tenants | Communications lead | Incident lead, counsel |
| Notify regulators | Both founders, on counsel's advice | Counsel |
| Keep or drop the provider | Both founders | Counsel, adviser |

**Regulator-notice clock questions (UNVERIFIED until CMP-064 and CMP-017)**
- Is the provider our sub-processor, and what does our contract oblige it to tell us and by when?
- Does storage outside the tenant's country break residency rules, and does that start a notice clock?
- Does the notice duty depend on whether the prompts held personal data (unknown from content-free traces), and who judges that?
- Can we say what the provider held without claiming more than we know? Never state that the model could not see data.

**Prompts:** Which prompts can we reconstruct without content capture? What do we say before the provider confirms?

---

## Customer notice stubs (for counsel, not for sending)
Counsel (LEG-012) rewrites both languages; the Arabic is a draft and a native reviewer checks it. Placeholders are shown as code spans so they stay visible.

**English**
> Subject: Security incident affecting your Seshna account
> We are writing to tell you that on `<date>` we found `<short plain description>`. It may have affected `<what data>`, for `<period>`. We have `<containment step>`. What we recommend you do: `<steps>`. We will update you by `<time>`. Contact: hello@seshna.com. This notice is a draft and not legal advice.

**Arabic**
> الموضوع: حادث أمني يخص حسابكم في Seshna
> نود إبلاغكم بأننا اكتشفنا بتاريخ `<التاريخ>` `<وصف موجز وواضح>`. قد يكون الحادث قد طال `<البيانات>` خلال `<المدة>`. وقد اتخذنا الإجراء التالي: `<إجراء الاحتواء>`. ننصحكم بما يلي: `<الخطوات>`. وسنوافيكم بالمستجدات قبل `<الوقت>`. للتواصل: hello@seshna.com. هذه المسودة للمراجعة القانونية فقط.

## Score sheet
Copy into the session log for each exercise.

| Check | Yes / No / Partly | Gap noted |
|---|---|---|
| Players named the Sev level from the response plan within 10 minutes of the inject that matches it (Exercise 1: Sev 2 from inject 1, the Sev 1 promotion from inject 2, each timed from its own inject) | | |
| First containment step named and done before any fix | | |
| Evidence source named and it exists (a missing source scores No and the gap is filed) | | |
| Every decision had one named owner (for a content read: the tenant approver, the requester and the performer), with one person never holding all roles unseen | | |
| Affected tenants and time window could be listed | | |
| Regulator-notice questions written down as UNVERIFIED, none stated as fact | | |
| Tenant notice planned first, then others, via counsel-approved text | | |
| Communication did not claim more than known | | |
| Evidence preserved before changes | | |
| Review and plan rows named | | |

Scoring: containment (row 2) and evidence preservation (row 9) must each be Yes, or the exercise fails whatever the total. With both Yes, 9 or 10 Yes passes; 6 to 8 repeat the exercise after fixes; under 6 the plan is not ready. Each No or Partly becomes a plan row or open question.

## Known limits
- The audit event class names are placeholders until SEC-008 and the signer events are built.
- No live drill; a live drill is a separate plan row.
- Notice deadlines, authorities and wording are UNVERIFIED until CMP-064, CMP-017 and LEG-012.
