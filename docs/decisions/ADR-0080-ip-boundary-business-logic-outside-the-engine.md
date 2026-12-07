# ADR-0080: Rigid-zone and country business logic lives in our own services, outside the engine process

Status: Proposed
Owner: eldon
Approved by: Eldon (proposer, 2026-11-27); partner pending on this PR. The four points below are Eldon's summary of the partner's message of 2026-11-27, relayed in session; the partner confirms or corrects the wording on this PR.
Revised 2026-12-02, still Proposed: valuation stays with the engine, HRMS records are read through the adapter, and the import rule uses the partner's wording from his go on the module expansion (ADR-0076, PR #392).
Revised 2026-12-05, still Proposed (GOV-091, Q-743, Eldon's decision 2026-12-04): HRMS records are read through a read operation in the business-operations contract (ADR-0076 item 6; ADR-0089, Proposed, PR #513), not through the adapter, which changes configuration only. The 2026-12-02 line above is kept as history.

## Context
The partner raised four GPL points on 2026-11-27 (summary, see the header):
1. A payroll component built inside an engine app that imports HRMS would very likely be a GPL derivative. It could then never ship on-premises or to a reseller under proprietary terms. GOSI, Mudad, end-of-service and zakat logic is our most valuable IP and belongs in our own services that call the engine over its API.
2. No engine JS, CSS or templates ever reach a customer's browser; generated PDFs are output, not code.
3. Later handovers count as distribution: on-premises (LEG-017, G5), full bench backups that include code, sharing components with partners, and possibly acquisition due diligence.
4. The licence register lists only the lavaloon app as forbidden; the AGPL apps must be added.

Additions that do not come from those four points are marked where they appear: the per-market statutory list and the e-invoicing and tax boundary come from the module expansion (ADR-0076, PR #392); the wider handover list and the re-check at every engine bump come from the research rules in PR #388 (rules 3 to 5 and 10) and ADR-0074 (PR #407).

The research note `docs/research/gpl-saas-boundary.md` (PR #388, with dated sources; ADR-0074, both Proposed) is the basis. Hosted use with no copy handed over is not conveying (GPL-3.0 sections 0 and 2, [upstream licence text](https://raw.githubusercontent.com/frappe/erpnext/develop/license.txt), accessed 2026-12-02). Under the FSF's view, in-process Python apps that import ERPNext or HRMS are probably works "based on" them ([GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html), #MereAggregation and #IfInterpreterIsGPL, as cited in #388). That is a widely held view, not tested in court, and how it applies to our particular apps is a counsel question under ADR-0074 (UNVERIFIED). It costs nothing while no copy is conveyed. If we ever convey a copy of such an app, it would have to go out under the GPL (section 5(c)). Today our engine app imports ERPNext and HRMS only in tests and proofs (`git grep`, 2026-11-27).

ADR-0076 (Proposed, PR #392) adds the module suite. Its item 8 already places the payroll calculator in our own service; this ADR gives the general rule behind that and the import boundary.

## Decision
1. **Statutory and country logic outside the engine, under the existing authority rules.** Our own deterministic services hold the country-specific statutory logic that the engine does not already provide, outside the engine process. They call the engine through the engine adapter ([engine-adapter.md](../architecture/engine-adapter.md)) for configuration and through the business-operations contract (ADR-0076 item 6) for transactions and for reads of business and HRMS records. Contract 0.1.0 has no read of either kind: each read is added by a minor version of the contract with its own ADR (GOV-095 owns the HRMS read; the business-record read has no owning row yet; the Tool API read path is open as Q-796). This covers:
   - payroll calculation and its statutory files per market (Egypt social insurance and salary tax, the Qatar WPS file, Saudi GOSI and Mudad, the UAE WPS file; the market list is from ADR-0076);
   - end-of-service and gratuity;
   - zakat, corporate tax and withholding worksheets (we prepare, the company files);
   - e-invoicing orchestration where we build it ourselves (submission, status, archive, and the server side of the Egypt signing bridge; from ADR-0076 item 10).

   **What does not move:**
   - The engine stays the one calculation authority for the ledger, stock, valuation and the tax amounts on its own invoices, computed from its tax templates (ADR-0031). For valuation we supply approved configuration only (the method a person chose and approved, applied through the change engine); no service of ours computes or posts a valuation.
   - Saudi ZATCA Phase 2 keeps the ERPGulf MIT app path inside the engine ([ADR-0002](ADR-0002-seed-engine-frappe-erpnext.md)). This ADR does not move it.
   - Each statutory service is the single calculation authority for its own figures, as a vetted component under ADR-0031; no figure is computed in two places.

   **Authority, authorship and approval are unchanged.** ADR-0031 applies as accepted: deterministic code, which coding agents may write only under its four conditions, Tier 3; the product's own AI never produces figures, rates, rules or test expectations at runtime. Every posting a service produces (a payroll journal, a tax accrual) goes through the business-operations contract and keeps human approval under RULES 21 and the human floor ([ADR-0027](ADR-0027-human-floor-action-policy-and-agent-authority.md)). Each service stores its own rules and results.
2. **Thin engine apps.** `apps/engine/` is GPL-side and thin: hooks, fixtures, wiring and guards (including the change engine's apply path), with no business logic of the kind listed in point 1. Imports of `erpnext` or `hrms` there are allowed only in tests and proofs.
3. **Our services never import `frappe`, `erpnext` or `hrms`.** `services/` and anything outside the engine process never imports them.
4. **Fits ADR-0076 (Proposed, PR #392).** Payroll (CMP-048) and the Saudi zakat worksheet (CMP-049) are built as our own services under point 1, with their engine side limited to the records and fixtures they need. The existing slices follow this ADR: CMP-013 (zakat report), CMP-015 (payroll statutory files) and CMP-016 (GOSI). HRMS as the employee master is an exception to ADR-0002's skeleton limit and RULES 34 that ADR-0076 item 8 proposes, not this ADR; it holds only after ADR-0074 is accepted by both founders in writing, counsel's narrow check is done and the ERP-038 bench run passes. The ERP-038 hold is in PR #392. Until then the payroll service reads no HRMS function. The owners of those rows do not change.
5. **Enforcement.** CI checks enforce points 2 and 3, together with the browser asset rule in engine-adapter.md "Licence boundary". The checks are QA-022, QA-023 and QA-024. QA-031 adds the dependency licence allow-list (ADR-0076 item 9), with LGPL allowed only through a licence-register entry.

## Why
- **GPL derivation.** On the FSF's view, logic that imports ERPNext or HRMS in the same process is probably based on them ([GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html), #MereAggregation, #IfInterpreterIsGPL; research note 3a in PR #388). Separate services that talk over an API are the arrangement the FAQ treats as separate programs (#GPLInProprietarySystem). Applying this to our code is a counsel question under ADR-0074 (UNVERIFIED).
- **Options stay open.** On-premises installs (LEG-017), resellers and partner sharing hand over copies. A sale of the company is different: a share sale need not convey any copy, while an asset transfer or code handed over in due diligence may; which applies is a counsel question (ADR-0074, LEG-021 in PR #407; UNVERIFIED). Logic kept outside the engine process is not based on the GPL code under the view above, so its licensing stays our choice, subject to counsel's answer. Logic kept inside it would likely have to go out under the GPL if a copy were ever conveyed.
- **IP.** The statutory engines (GOSI, Mudad, end-of-service, zakat, e-invoicing rules) are what is hard to copy. They are our moat, and the engine is replaceable (engine-adapter.md "Replaceability test").

## Alternatives rejected
- **Build payroll as an engine app on HRMS.** It is fastest to start, but on the FSF's view the logic would have to go out under the GPL the first time a copy is conveyed (UNVERIFIED for our code, counsel under ADR-0074). It also ties our IP to one engine.
- **License our engine apps GPL and keep all logic there.** It is legal while we stay SaaS only, but it gives away the most valuable code. It also closes the on-premises and reseller options without counsel.
- **Decide later, case by case.** Moving logic out after it has grown inside the engine is a rewrite. The partner's point is to decide before CMP-048 and CMP-049 start.

## Consequences
- **Cost: API round trips.** A payroll run reads the HRMS records it needs (employees, attendance) through a read operation in the business-operations contract and posts its payroll journal through the contract's `post_payroll_journal`, not through in-process calls. That is slower and needs paging in that read operation, which contract 0.1.0 does not have yet (added by a minor version with its own ADR).
- **Cost: transactions.** Transactional consistency across our service and the engine is no longer a single database transaction. Configuration goes through the engine adapter (idempotent `apply` and `rollback` with idempotency keys, the change engine's journal and rollback). Business records go through the business-operations contract (decision point 1; ADR-0089, Proposed, PR #513): one idempotency key per intent, `get_outcome` for an unknown outcome, settled by the reconciliation job (contract section 7, PLT-038; that job is not built yet, PLT-038 is blocked); the caller never retries under a new key before it settles. Reversing a posted business record would be a contract operation (none in contract 0.1.0; adding one needs a minor version and an ADR). Until it exists, a wrong payroll journal is not corrected through the adapter or by a direct engine write; the correction is a human-approved reversing journal through that operation, tracked by GOV-096. Each rigid-zone service states its consistency design in its spec before it is built.
- Engine-side reports that would have run on HRMS data are rebuilt on our services' own stores, or read through the business-operations contract.
- HRMS may become the employee master (records, documents, leave, attendance, expenses) under ADR-0076 item 8. Its functions are never used for statutory logic, and its salary structures and slips are not used.
- New plan rows: GOV-079 (this ADR and its doc edits), QA-022 (eldon: the services import check), QA-023 (partner: no engine asset routes in the gateway), QA-024 (partner: the apps/engine import check).
- The licence register now lists the AGPL apps as forbidden (the partner's point 4) and adds the re-check at every engine bump (from PR #388 rule 10; blocking a bump on an AGPL move combines rules 7 and 10).

## Supersedes
None. Consistent with ADR-0076 (point 4). ADR-0002 and ADR-0031 apply unchanged (point 1).
