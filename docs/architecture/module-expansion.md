# Module expansion: architecture

Status: proposed
Owner: eldon
Approved by: pending. Follows [ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md) (Proposed, merged with PR #392, not yet accepted) and [ADR-0080](../decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md) (Proposed, merged with PR #400). Nothing here is binding until those are accepted. Each item names the ADR item it comes from. Anything with no ADR item is marked **Proposal** and needs acceptance with GOV-086 or GOV-087.

How the full phase-1 module suite fits the architecture: what stays the same, the few things that are new, who writes which fact, and what has to be proven first. The scope, markets and gates are in ADR-0076; the module list is in [module-map.md](../product/module-map.md).

## 1. What does not change
- Each module is a Blueprint component behind our own UI. Same path as the trading core: Blueprint entities, workflows, roles and reports; compiler; certified component; flag per tenant (ADR-0076 item 19).
- The engine stays invisible (ADR-0016) and no per-client code is written (ADR-0008). Statutory parts come from country packs.
- Rigid zone, human floor and review tiers stay as in ADR-0031 and ADR-0027 (ADR-0076 item 21). The product's own AI never drafts components that touch ledger, tax, stock or permissions at runtime.
- The engine adapter is not widened to carry module logic (section 2).

## 2. New: business-operations contract (ADR-0076 item 6)
The engine adapter ([engine-adapter.md](engine-adapter.md)) changes configuration only. Business transactions go through a **separate contract of narrow, permission-checked operations**, for example reserve stock, import a bank statement, submit an approved invoice, post a payroll journal.
- Each operation is atomic, or records a result per item. There is **no generic batch-write call**. Batch reads are allowed where profiling shows a need.
- It runs with the calling user's permissions, never caller-supplied roles (AGENTS.md security rules; the Tool API rule in [tool-api.md](../../contracts/tool-api.md)), and every call is logged (principle 8). The adapter's authorisation rule ([4.2](../../contracts/engine-adapter.md)) checks the calling service for configuration operations only and does not cover these operations; their authorisation model is part of GOV-086.
- It is a new contract to design, version and test (PLAN GOV-086).

## 3. New: one writer per fact (ADR-0076 items 7 and 8)
| Fact | Single writer |
|---|---|
| Customers, items, stock, invoices, receivables, journals; ledger, stock and valuation calculation | The engine (ADR-0031). Our services supply approved valuation configuration only (ADR-0080 point 1, Proposed) |
| Payment capture, payouts, deliveries, receipts a POS vendor issued | The provider that produced them |
| Consent, approvals, workflow state, provider mappings | Seshna |
| Employee records, documents, expiry, leave, attendance, expenses | One employee master per tenant: HRMS, **only after** ADR-0074 option C is accepted in writing, counsel's narrow check is done and ERP-038 passes |
| Salary amounts and components, statutory payroll calculation | The payroll service, one calculator per market (ADR-0080). HRMS salary structure and slip records are not used and are covered by field-level permission tests |

Rules that follow:
- Events are written through an **outbox in the same transaction as the record**.
- A timeout after submitting to a provider is an **unknown outcome**: reconcile before any retry. **Proposal** (not in ADR-0076, for GOV-087): reconciliation of provider fact against engine record as a scheduled job per provider.
- **Proposal** (not in ADR-0076, for GOV-087): a record-owner table (fact, writer, reader, reconciliation job) as the working form of this section, kept in the architecture folder once written.

## 4. Services and connectors
```
 web/app screens ──> services (Blueprint, Operate, storefront, payroll) ──> business-operations contract (writes and HRMS reads) ──> engine (+ HRMS)
                                  │
                                  ├──> engine adapter (configuration only) ──> engine
                                  └──> connectors/  (payments, messaging, SMS, email, shipping, UAE e-invoice provider, Egypt signing bridge, POS import)
```
- **Connectors** are one contract plus a small adapter per provider, with credentials per tenant; inbound content is untrusted (principle 7). Contracts exist or are in flight: payments (DSC-021, ADR-0077, PR #393), messaging and SMS (DSC-022, ADR-0078, PR #394), email (DSC-025, ADR-0081, PR #409). Those ADRs are not in the tree until their PRs merge.
- **Storefront** (ADR-0076 item 24): our own service on its own instance. Store traffic never reaches the tenant's engine; only real orders touch the books. Invoices and VAT come from the engine and the e-invoicing path, never from shop code.
- **POS** (item 25): a connector to an existing vendor; receipts the vendor issued are imported as already reported. For Egypt the vendor must be on ETA's approved list (not located, UNVERIFIED) and be the named e-receipt issuer.
- **Payroll service** (item 8): needs HRMS employee records and writes the payroll journal through the business-operations contract. It reads them through a **read operation in the business-operations contract** (Eldon's decision, Q-743 option (a), 2026-12-04), not through the adapter, which stays configuration-only. ADR-0076 item 8 and ADR-0080 still say "through the adapter" (Proposed); GOV-091 corrects them. Statutory rates, bands and file formats are effective-dated configuration in the country packs.
- **Import boundary** (item 9, ADR-0080): `services/` and anything outside the engine process never imports `frappe`, `erpnext` or `hrms`. `apps/engine/` is thin (hooks, fixtures, wiring, guards, no business logic). A CI licence check (QA-031, PR #435) enforces the licence list.

## 5. Egypt e-invoice signing bridge (ADR-0076 item 10)
The only part we ship to a customer's machine, so it is an **architecture item with Tier 3 review**, not configuration.
- Pattern: the customer's own eSeal token from an ITIDA-licensed provider, signed locally by the bridge.
- Needs: code signing, auto-update, no engine names anywhere, and a defined behaviour when the machine is off (invoices queue, the owner sees an alert, ETA's same-day rule is tracked, UNVERIFIED).
- First step in M0: ask the four ITIDA providers whether a remote signing API exists, which would remove the bridge. Seshna-held keys in an HSM or KMS only if that proof shows we must.
- Each Egyptian B2C channel names its e-receipt issuer before its build starts.

## 6. Safety and operations
- **Per-market AI readiness** (item 11): on Egyptian tenant data the model gateway blocks foreign model calls until a PDPC transfer licence or an in-region route is approved. The core works with agents off.
- **Kills, never a global OFF** (item 12): a tenant rule outranks a global OFF in PLT-016, so a pause is a kill. A pause on a `money` flag stops new charges, pay links and payouts only; callbacks, refunds and reconciliation keep running. Releasing it needs a proposer and a different approver. **This is not met today** (ADR-0076 item 12): the shipped PLT-016 flag release takes one staff subject and one step-up. GOV-089 (Tier 3) fixes it and is a go-live prerequisite of DSC-023, the payments build. Each module has a kill that leaves the core untouched, drilled before launch.
- **Customers' own accounts** (item 23): gateway account, Meta verification, SMS sender approval, email domain, eSeal, ETA registration and bank WPS setup are the customer's go-live items. Seshna holds no merchant account and no card data.
- **Capacity**: a G2 mixed-load benchmark including HRMS is the partner's row; INF-010 stays at G5.

## 7. Order of work (ADR-0076 items 4, 17 and 18)
- The signed **capability matrix** (module by market: commit, proof pending, excluded in writing) is the single source of truth. A build row starts only when its cell is signed as commit or proof pending and, for rows that write to the engine, M1's exit is recorded (runtime proven: BPL-027, 032, 033, 046, ERP-028). Until then the row stays `blocked` (item 18).
- Egypt and Qatar finish first. Saudi Arabia and the UAE are phase-one rows one notch behind, market-release criteria (GOV-088, ADR-0076 items 2 and 3) that do not block G1 to G3 for Egypt and Qatar. Two different conditions: a signed cell is the check that **starts a build** for that market; selling in it needs that market's recorded **release criteria** to pass (ADR-0076 item 2). Until those pass, the written exclusion of Saudi Arabia and the UAE from the sold scope stands, whatever the state of the cell.
- Rigid-zone tracks (payroll, tax) are built last; their outside validation starts in M0.

## 8. Not decided here
- The business-operations contract (PLAN GOV-086) and the record-owner table with its reconciliation job (GOV-087) are todo until ADR-0076 is accepted.
- Egypt signing route, ETA e-receipt treatment for online stores and SaaS issuing, and the PDPC licence route are open questions with outside answers (Q-740 to Q-742 in [../open-questions.md](../open-questions.md)).
- Q-720 (risk class for message sends) and Q-722 (built-in entity list and adapter check order) stay with the partner; neither is in [open-questions.md](../open-questions.md). Q-720 appears in the partner's [2026-11-26 G1 sprint log](../log/2026-11-26-partner-claude-code-partner-g1-sprint.md); no file in this tree names Q-722, so its text is UNVERIFIED here (ask the partner to add both to open-questions).
- **Decided, wording follow-up open (Q-743).** The payroll service reads HRMS employee records through a read operation in the business-operations contract (option (a); ADR-0076 item 6 already allows batch reads where profiling shows a need). Rejected: widening the adapter, and a direct engine read. ADR-0076 item 8 and ADR-0080 still say "through the adapter"; GOV-091 corrects both (they are Proposed and merged, so an edit or a superseding ADR once Accepted). The contract's read operation is designed in GOV-086.
- If ADR-0076 changes in review, this file follows it.
