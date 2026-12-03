# Module expansion: architecture

Status: proposed
Owner: eldon
Approved by: pending. Follows [ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md) (Proposed, PR #392) and [ADR-0080](../decisions/ADR-0080-ip-boundary-business-logic-outside-the-engine.md) (Proposed, PR #400). Nothing here is binding until those are accepted; each item names the ADR item it comes from, so this file adds no decision of its own.

How the full phase-1 module suite fits the architecture: what stays the same, the few things that are new, who writes which fact, and what has to be proven first. The scope, markets and gates are in ADR-0076; the module list is in [module-map.md](../product/module-map.md).

## 1. What does not change
- Each module is a Blueprint component behind our own UI. Same path as the trading core: Blueprint entities, workflows, roles and reports; compiler; certified component; flag per tenant (ADR-0076 item 19).
- The engine stays invisible (ADR-0016) and no per-client code is written (ADR-0008). Statutory parts come from country packs.
- Rigid zone, human floor and review tiers stay as in ADR-0031 and ADR-0027 (ADR-0076 item 21). The product's own AI never drafts components that touch ledger, tax, stock or permissions at runtime.
- The engine adapter is not widened to carry module logic (section 2).

## 2. New: business-operations contract (ADR-0076 item 6)
The engine adapter ([engine-adapter.md](engine-adapter.md)) changes configuration only. Business transactions go through a **separate contract of narrow, permission-checked operations**, for example reserve stock, import a bank statement, submit an approved invoice, post a payroll journal.
- Each operation is atomic, or records a result per item. There is **no generic batch-write call**. Batch reads are allowed where profiling shows a need.
- It runs with the caller's permissions, like `execute` in the adapter, and every call is logged (principle 8).
- It is a new contract to design, version and test (a contracts row, not yet in the plan; see section 8).

## 3. New: one writer per fact (ADR-0076 items 7 and 8)
| Fact | Single writer |
|---|---|
| Customers, items, stock, invoices, receivables, journals; ledger, stock and valuation calculation | The engine (ADR-0031). Our services supply policy inputs only (the ADR-0080 valuation fix, PR #400) |
| Payment capture, payouts, deliveries, receipts a POS vendor issued | The provider that produced them |
| Consent, approvals, workflow state, provider mappings | Seshna |
| Employee records, documents, expiry, leave, attendance, expenses | One employee master per tenant: HRMS, **only after** ADR-0074 option C is accepted in writing, counsel's narrow check is done and ERP-038 passes |
| Salary amounts and components, statutory payroll calculation | The payroll service, one calculator per market (ADR-0080). HRMS salary structure and slip records are not used and are covered by field-level permission tests |

Rules that follow:
- Events are written through an **outbox in the same transaction as the record**.
- A timeout after submitting to a provider is an **unknown outcome**: reconcile before any retry. Reconciliation (provider fact against engine record) is a scheduled job per provider.
- A record-owner table (fact, writer, reader, reconciliation job) is the working form of this section. It is a plan row (section 8), kept in the architecture folder once written.

## 4. Services and connectors
```
 web/app screens ──> services (Blueprint, Operate, storefront, payroll) ──> business-operations contract ──> adapter ──> engine (+ HRMS)
                                  │
                                  └──> connectors/  (payments, messaging, SMS, email, shipping, UAE e-invoice provider, Egypt signing bridge, POS import)
```
- **Connectors** are one contract plus a small adapter per provider, with credentials per tenant; inbound content is untrusted (principle 7). Contracts exist or are in flight: payments (DSC-021, ADR-0077), messaging and SMS (DSC-022, ADR-0078), email (DSC-025, ADR-0081).
- **Storefront** (ADR-0076 item 24): our own service on its own instance. Store traffic never reaches the tenant's engine; only real orders touch the books. Invoices and VAT come from the engine and the e-invoicing path, never from shop code.
- **POS** (item 25): a connector to an existing vendor; receipts the vendor issued are imported as already reported. For Egypt the vendor must be on ETA's approved list (not located, UNVERIFIED) and be the named e-receipt issuer.
- **Payroll service** (item 8): reads HRMS records through the adapter, writes the payroll journal through the business-operations contract. Statutory rates, bands and file formats are effective-dated configuration in the country packs.
- **Import boundary** (item 9, ADR-0080): `services/` and anything outside the engine process never imports `frappe`, `erpnext` or `hrms`. `apps/engine/` is thin (hooks, fixtures, wiring, guards, no business logic). A CI licence check (QA-031, PR #435) enforces the licence list.

## 5. Egypt e-invoice signing bridge (ADR-0076 item 10)
The only part we ship to a customer's machine, so it is an **architecture item with Tier 3 review**, not configuration.
- Pattern: the customer's own eSeal token from an ITIDA-licensed provider, signed locally by the bridge.
- Needs: code signing, auto-update, no engine names anywhere, and a defined behaviour when the machine is off (invoices queue, the owner sees an alert, ETA's same-day rule is tracked, UNVERIFIED).
- First step in M0: ask the four ITIDA providers whether a remote signing API exists, which would remove the bridge. Seshna-held keys in an HSM or KMS only if that proof shows we must.
- Each Egyptian B2C channel names its e-receipt issuer before its build starts.

## 6. Safety and operations
- **Per-market AI readiness** (item 11): on Egyptian tenant data the model gateway blocks foreign model calls until a PDPC transfer licence or an in-region route is approved. The core works with agents off.
- **Kills, never a global OFF** (item 12): a tenant rule outranks a global OFF in PLT-016, so a pause is a kill. A pause on a `money` flag stops new charges, pay links and payouts only; callbacks, refunds and reconciliation keep running. Releasing it needs a proposer and a different approver. Each module has a kill that leaves the core untouched, drilled before launch.
- **Customers' own accounts** (item 23): gateway account, Meta verification, SMS sender approval, email domain, eSeal, ETA registration and bank WPS setup are the customer's go-live items. Seshna holds no merchant account and no card data.
- **Capacity**: a G2 mixed-load benchmark including HRMS is the partner's row; INF-010 stays at G5.

## 7. Order of work (ADR-0076 items 4, 17 and 18)
- The signed **capability matrix** (module by market: commit, proof pending, excluded in writing) is the single source of truth. A build row starts only when its cell is signed and, for rows that write to the engine, M1's exit is recorded (runtime proven: BPL-027, 032, 033, 046, ERP-028).
- Egypt and Qatar finish first. Saudi Arabia and the UAE are phase-one rows one notch behind, market-release criteria that do not block G1 to G3 for Egypt and Qatar.
- Rigid-zone tracks (payroll, tax) are built last; their outside validation starts in M0.

## 8. Not decided here
- The business-operations contract has no plan row yet; the record-owner table and reconciliation job have none either (queued in Eldon's lane: see PLAN GOV-085).
- Egypt signing route, ETA e-receipt treatment for online stores and SaaS issuing, and the PDPC licence route are open questions with outside answers (Q-740 to Q-742 in [../open-questions.md](../open-questions.md)).
- Q-720 (risk class for message sends) and Q-722 (built-in entity list and adapter check order) stay with the partner.
- If ADR-0076 changes in review, this file follows it.
