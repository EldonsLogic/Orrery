# Data retention and deletion test matrix

Status: draft
Owner: eldon
Approved by: pending (Tier 2: review by a different model or the partner)

Plan ID: SEC-035. Turns [data-retention.md](data-retention.md) (DAT-001) into checkable cases per data class from [data-classification.md](data-classification.md) section 6. For each class: when it is deleted or kept, who or what triggers it, what proof shows it happened, and which plan row will run the test. A class with no owner is flagged GAP and has a proposed row in section 5.

Docs only. Nothing here is built, and no test below exists yet. "Test row" names the row whose build must include the case; it does not claim the row covers it today. Periods are never stated here: they come from the country pack, or are open decisions D-1 to D-12 in data-retention.md (for example D-5, D-7, D-10). A case that needs a period reads it from the pack or from the decided value; while a period is unset the expected result is "keep, do not delete" (data-retention.md rule 7).

## 1. How to read a case
- **Trigger** is one of: tenant offboarding (T), user or admin request (U), schedule or expiry (S), source deleted (D, for derived data), rotation (R).
- **Proof** is something a test can assert without reading the data: an audit event, a certificate line, a failed lookup by tenant ID, an unreadable object after key destruction, or a hash. Proof never needs C3 values.
- **Negative case** is the check that the thing was NOT deleted (legal hold, statutory period, unset pack value). Every deletable class has at least one.
- Test rows: DAT-004 backups and restore, DAT-006 tenant export, DAT-007 tenant deletion and certificate, as the row names. Other rows are named where they own the store.
- Status: OWNED (a row owns the store and the test), PARTIAL (a row owns part), GAP (no row; section 5).

## 2. Cases per class
Class and PD come from data-classification.md section 6. "Retention rule" points at the section of data-retention.md.

| ID | Store or artefact (class) | Retention rule | Trigger and who | Proof | Test row | Status |
|---|---|---|---|---|---|---|
| M-01 | General ledger, journals, tax and VAT records (C2) | Section 6: whole life of tenant; pack period after exit; never auto-purged while active (D-3 proposes on request only; pending D-3) | T: owner exit, DAT-007 job. U: owner request after pack period (proposed, pending D-3) | Active tenant: purge job refuses and logs the refusal. After exit: certificate lists the data as the kept exception until period end, then a destruction event | DAT-007 (negative case and exit case); DAT-006 for the export | PARTIAL: exit path owned; the job that destroys at period end has no owner (G-3) |
| M-02 | Issued e-invoices and notes, signed XML and PDF (C2, PD) | Section 6: immutable archive, pack period | As M-01 | Archive object unchanged (hash equal) before export and after any erasure request; erasure request on a buyer field in it yields "restricted", not edited | DAT-007, DAT-006; restrict path: G-4 | PARTIAL |
| M-03 | E-invoice signing keys, certificate secrets, tax-authority credentials (C4) | Handling table: destroyed on rotation, tenant deletion and as the crypto-shredding step; never exported | R: rotation by tenant admin. T: DAT-007 | Old key id marked destroyed in the KMS audit trail; signing with it fails; export manifest contains no C4 item | SEC-011 (rotation, per-tenant keys); DAT-007 (tenant deletion); DAT-006 (export excludes) | PARTIAL: depends on SEC-011 per-tenant key design |
| M-04 | Tenant encryption keys, provider keys, connector tokens (C4) | Same; keys destroyed after the recovery window (D-5) | T: DAT-007 after window. S: end of window | Decrypt of a live object and of an unexpired backup both fail after destruction; destruction event in audit; window end date recorded | DAT-007, DAT-004 (backup unreadable) | PARTIAL: window length is D-5 |
| M-05 | Payroll runs, payslips, wage-protection files, end-of-service (C3, PD) | Section 6: whole life; pack period; unset markets keep | T: DAT-007. Unset pack: no deletion | Unset market (KR-8, UR-7, ER-5, QR-4): deletion job skips and logs "unset, kept". Set market: destroyed after period, event logged | DAT-007 (unset-keeps case); period job: G-3 | PARTIAL |
| M-06 | Employee master data, national IDs, permits, personal bank accounts (C3, PD) | Section 6: pack period after leaving; mask at exit, erase at period end | U: leaver recorded by HR role. S: period end | Fields masked on the leaver date (API returns masked value, support view masked); after period end the lookup by employee ID fails and a pseudonymous tombstone remains | No row owns leaver masking or period-end erasure | GAP (G-3, G-4) |
| M-07 | Job applicants not hired (C3, PD) | D-6 undecided | S | None possible until D-6 is decided | none | GAP (G-5, blocked on D-6) |
| M-08 | Customer and supplier contacts (C2, PD; C3 if a person's government identifier is stored) | Section 6: restrict if inside statutory records, else erase | U: data-subject request through the tenant. D: relationship ends | Contact absent from search, chat context, models and non-statutory exports; still present inside the posted document; erase after period | CMP-017 (PDPL programme: subject requests, a process row; tooling not named) | GAP (G-4: tooling has no named owner) |
| M-09 | Stock, prices, purchase and sales documents (C2) | Follows M-01 for posted documents; otherwise tenant life | T | As M-01 | DAT-007, DAT-006 | PARTIAL: exit path owned; period-end destruction is G-3 |
| M-10 | Blueprint drafts, published revisions, configuration history (C2) | Section 6: whole life; deleted with tenant. Transcript expiry does not remove a Blueprint (the section 10 draft-expiry rule covers unposted model-drafted business records, not Blueprints) | T: DAT-007 | After deletion no store answers for the tenant ID; deleting or expiring a transcript leaves its Blueprint draft and revisions fetchable (negative case) | DAT-007, OPR-012 (negative case) | PARTIAL: negative case has no row wording |
| M-11 | Tenant brand assets (C2 before publication, C0 after) | Section 6: whole life; deleted with tenant | T: DAT-007. U: owner removes asset | Storage prefix empty for the tenant; a published asset's URL returns not found; no cached copy served after removal | PLT-017 (storage), DAT-007 | PARTIAL: edge cache purge for a published (C0) asset has no row (G-6) |
| M-12 | Uploaded documents, attachments, connector imports (up to C3, L3) | Section 6: D-7; erase after import confirmed unless attached to a statutory record; flagged raw content per Q-G in prompt-injection-defence.md | S: import confirmed plus D-7 period. T: DAT-007. Hold: skip | Object gone and a deletion event with object hash; an object attached to a posted record is kept and the event says why | none for the schedule; DAT-007 for tenant exit | GAP (G-1, blocked on D-7) |
| M-13 | Chat transcripts, prompts, model outputs, agent run records (C2+, PD) | Section 10: until user or admin deletes, or tenant default expires (D-10); gateway prompt and output logs for a short fixed period (D-10) | U: user or admin deletes. S: tenant default. T: DAT-007 | Transcript fetch fails after deletion; the audit-log entries for actions it caused remain; gateway log record gone after its period | OPR-012 (owns retention); DAT-007 (tenant exit) | OWNED (periods wait on D-10) |
| M-14 | Evidence for an approval: exact payload, hash, approver (C2) | Section 10: audit-log period, independent of transcript deletion | U: delete transcript | After transcript deletion the approval evidence still verifies against its hash | OPR-012, SEC-008 | OWNED (negative case) |
| M-15 | Per-tenant memory, embeddings, search indexes, caches (class of source) | Section 10: memory entries expire by default; derived data never outlives its source | S: memory expiry. U: admin deletes entry. D: source deleted or restricted. T: DAT-007 | Entry absent from list and from retrieval; no index hit for deleted source text; a rebuild after source deletion does not bring it back | OPR-014 (done: expiry and delete of memory); DAT-007 (tenant); derived-data check on source deletion: G-2 | PARTIAL |
| M-16 | Audit log (C2, PD actor identity) | Section 9: life of tenant; then at least the longest pack period (D-4); never edited | T: DAT-007 (after the audit period, see M-17). U: erasure request | Chain verifies after an erasure request (only the user-to-name lookup removed); no edit path exists; export includes the log | SEC-008 (integrity), DAT-006 (export), DAT-007 | PARTIAL: lookup-removal path has no row (G-4) |
| M-17 | Platform audit events about a deleted tenant: staff access, support sessions, deletion events (C2) | Section 11: kept, no tenant business content | T | After deletion, platform events remain and contain no tenant content (scan for C2 and C3 fields) | DAT-007, PLT-019 | PARTIAL |
| M-18 | Application logs, metrics, traces (C1 by design); billing-relevant usage records follow our own accounting retention, see M-28, not D-9 | Section 9: short fixed period (D-9), region-local, IDs only | S | Records older than the period gone; a canary string of tenant content planted in a test request never appears in any log (leak is an incident) | PLT-015 | PARTIAL: period is D-9; canary test not in PLT-015's wording |
| M-19 | Security logs (C1 by design) | Section 9: longer than application logs (D-9) | S | As M-18, with the longer period | PLT-015 | PARTIAL |
| M-20 | Support tickets and support session records (C2, PD) | Section 6: D-8 | S. T: DAT-007 | Ticket and attachments gone; the access record of who viewed remains in the audit log | PLT-019 (access records); ticket retention: G-7 | PARTIAL |
| M-21 | Support access tokens, break-glass credentials (C4) | Auto-expiring | S: expiry | Token rejected after expiry; expiry event logged | PLT-019 | OWNED |
| M-22 | Backups (class of the highest data inside, C3) | Section 8: per tenant, encrypted, same country, expire on schedule (D-5); not archives; restore replays the deletion log | S: expiry. T: key destruction. Restore: replay | Backup older than D-5 absent; unexpired backup of a deleted tenant unreadable after key destruction; after a restore drill the deleted tenant and erased subject do not reappear | DAT-004 (expiry, restore replay), DAT-005 (drill result), DAT-007 | PARTIAL: deletion-log replay on restore is not in DAT-004 or DAT-005's wording (G-8) |
| M-23 | Tenant exports (C3) | Section 7: short-lived link, owner only, audited | U: owner requests. S: link expiry | Link fails after expiry; export event in audit; manifest hash matches; export contains no C4 item and no engine internals | DAT-006 | OWNED |
| M-24 | Tenant lifecycle: trial, suspended, exported, deleted (all classes) | Section 7: steps 1 to 7; trial deleted 30 days after trial end with notices (ADR-0040 item 17); times D-1 | T: lifecycle state change | State machine refuses delete before export confirmed or grace period ended; trial notices at end, 7 days and 1 day before; legal hold blocks delete | PLT-004 (states), DAT-007 | PARTIAL: PLT-004 is not marked as owning the notices or the hold check |
| M-25 | Legal hold (flag on tenant, record set, person, date range) | Section 5: stops every deletion and expiry job, including backups and AI stores; set and lifted as R4 with a second approver | U: tenant owner or platform legal contact | With a hold set, every job in this matrix (M-01 to M-24, M-30) skips the held data and logs "held"; lift needs a second approver; a hold never expires silently (an alert at its review date is an inference to confirm) | none | GAP (G-2) |
| M-26 | Deletion certificate (C1) | Section 11: kept | T | Lists scope, dates, store checklist, export hash, sub-processor confirmations, kept exceptions; contains no tenant content | DAT-007 | OWNED |
| M-27 | Tombstone (C1) | Section 11: kept, stops resurrection | T, erasure | A restore or replay does not recreate the tenant or the erased subject | DAT-007, DAT-004 | PARTIAL (same as G-8) |
| M-28 | Platform account, sign-up and billing records about tenants (C2, PD) | Section 6: our own statutory period (UNVERIFIED, LEG-010) | S | Not deleted with the tenant; absent from the tenant export; deleted only at our period end | none | GAP (G-9) |
| M-29 | Website analytics (C1, possibly PD) | Section 9: minimal, consent-first, D-9 | S | Records older than the period gone; none stored before consent | none (marketing site) | GAP (G-10) |
| M-30 | Model-provider copies: prompts, outputs and any abuse-monitoring retention held by a provider (class of data sent, minimised C2) | Section 10: only an approved provider with written no-training and zero or shortest retention; any monitoring retention disclosed; delete confirmation or documented expiry in the certificate (section 7) | T: DAT-007 asks each sub-processor. S: provider expiry | Certificate carries the provider's confirmation or documented expiry for the tenant; no provider on the list without its terms recorded; a C3 field never reaches a provider without zero retention (negative case) | DAT-007 (certificate line); provider terms: LEG-012 (counsel opinion, not a test) | PARTIAL: no row builds the sub-processor deletion request or tracks the evidence (G-11). No provider is chosen, so no figure is asserted |
| M-31 | Eval sets, golden files, synthetic data, anonymised samples (C1) | No limit | none | No production prompt, output or transcript in any eval set (scan of the eval inputs against production IDs) | DAT-008 (promotion step) | PARTIAL: the scan has no row (G-12) |

## 3. Classes from the classification table with no row of their own
data-classification.md section 6 lists these; each is covered above as noted. Component library, country packs, system prompts and role specs (C1) are repo content with no retention case: kept in git, nothing to test. Dev and staging data is synthetic only (ADR-0018); the check that no real data sits there is a deletion-adjacent control, listed as G-13.

Every class in data-classification.md section 6 appears above or in this section.

## 4. Cross-cutting cases that every job must pass
| ID | Case | Expected |
|---|---|---|
| X-01 | Pack value unset for the market | Job keeps the data and logs "unset, kept" (rule 7) |
| X-02 | Two rules cover one record | The later end date applies (rule 2) |
| X-03 | Legal hold set | Job skips and logs "held"; backups and AI stores included (M-25) |
| X-04 | Job errors midway | Deletion is reported failed, never complete (rule 6); a partial run does not issue a certificate |
| X-05 | Model asked to propose or change a period | Refused; no model path reads or writes a period (rule 1) |
| X-06 | Deletion after restore | Replay of the deletion log runs before the system opens (section 8) |
| X-07 | Derived data after source removal | Embedding, index, cache and summary of the source are deleted or rebuilt without it (section 10) |
| X-08 | Proof contains tenant content | Test fails: a certificate, event or log may hold IDs, hashes and dates only |

## 5. Gaps and proposed rows
Proposed rows are suggestions for the plan owner; none is added to PLAN.md by this PR. IDs are left open on purpose. All are blocked on nothing unless noted.

| Gap | What has no owner | Classes | Proposed row |
|---|---|---|---|
| G-1 | Scheduled deletion of raw uploaded documents after import, with the held-for-statutory-record exception | M-12 | Upload retention job and its test (needs D-7) |
| G-2 | Legal hold flag and the check every deletion job calls; derived-data cleanup when a source is deleted or restricted | M-25, M-15, X-03, X-07 | Legal hold service and derived-data propagation, with tests |
| G-3 | Period-end destruction job reading the country pack, including leaver masking and erasure; "unset keeps" behaviour | M-01, M-05, M-06 | Retention expiry job driven by the pack, with tests |
| G-4 | Data-subject tools: find, export, correct, restrict, erase; restrict-not-erase for fields inside statutory records; audit-log name-lookup removal | M-02, M-06, M-08, M-16 | Data-subject request tooling and its test cases (data-retention.md says no row yet exists; CMP-017 is a process row, tooling unconfirmed) |
| G-5 | Retention for unsuccessful applicants | M-07 | Decision D-6, then a case in the expiry job |
| G-6 | Cache purge when a published brand asset is removed | M-11 | Add to PLT-017's acceptance test |
| G-7 | Support ticket retention | M-20 | Decision D-8, then a case in the expiry job |
| G-8 | Deletion-log replay and tombstone check during restore | M-22, M-27, X-06 | Add to DAT-004 and DAT-005 acceptance tests |
| G-9 | Retention of our own billing and account records about tenants | M-28 | Decision after LEG-010, then a case in the expiry job |
| G-10 | Marketing-site analytics retention and consent | M-29 | Decision D-9, then a check on the marketing site |
| G-11 | Sub-processor deletion request, tracking and evidence for the certificate | M-30 | Sub-processor deletion tracker, linked to DAT-007 |
| G-12 | Scan that no production content enters eval sets | M-31 | Add to DAT-008 acceptance tests |
| G-13 | Check that no real data exists on dev, staging and preview hosts | section 3 | Add to QA or infra checks (ADR-0018) |

Count: 31 cases: OWNED 5, PARTIAL 19, GAP 7 (M-06, M-07, M-08, M-12, M-25, M-28, M-29). The dev-host check (G-13) is a gap outside the 31. PARTIAL cases name the part that has no owner.

## 6. Limits of this document
- It lists cases, not code. Whether each named row's current wording includes the case was read from the PLAN.md row titles only; the owning session must confirm against its own acceptance test and add the case.
- It states no retention period. All periods are in data-retention.md or are open decisions, and counsel (LEG-003) must confirm the per-country figures.
- DAT-004, DAT-006 and DAT-007 are partner rows; DAT-007 and DAT-006 depend on PLT-004. A matrix case for a partner row is a request to that owner, not an instruction (AGENTS.md lanes).
