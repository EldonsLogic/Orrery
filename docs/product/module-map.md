# Module map

Status: draft
Owner: eldon

MVP = trading and distribution firms, 10-100 staff ([../strategy/02-niche-and-launch-country.md](../strategy/02-niche-and-launch-country.md)). Modules are delivered as engine core plus certified components; none are written per client. Phase 1 is one launch of the full suite: the core plus the modules below ([ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md), Proposed). Egypt and Qatar are finished first; Saudi Arabia and the UAE follow one notch behind and are excluded from the sold scope until each market's release criteria pass. Each module is a Blueprint component behind our own UI, with the engine invisible (ADR-0016). The signed capability matrix (M0) is the source of truth per module and market; this table is its starting proposal.

Status key for the phase-1 additions: **contracts now** (contract and ADR may start); **build** rows start only when their matrix cell is signed and, for engine writes, M1's exit is recorded (ADR-0076 item 18); **after GPL** (no HRMS function is used until ADR-0074 is accepted by both founders in writing, counsel's narrow check is done and ERP-038 passes, ADR-0076 item 8); **rigid zone** (deterministic code, Tier 3, accountant sign-off before real data, ADR-0031; ADR-0076 item 21); **excluded in writing** (out of the launch).

| Module | Release | Engine basis | Notes |
|---|---|---|---|
| Accounting (GL, AR, AP, bank, multi-currency, period close) | MVP | ERPNext core | Rigid zone: AI never edits posting logic |
| VAT and e-invoicing KSA (ZATCA Phase 1 and 2) | MVP | ERPGulf MIT app (spike gated) | See [../compliance/e-invoicing.md](../compliance/e-invoicing.md) |
| UAE e-invoicing (via accredited provider) | MVP design, build before UAE go-live | Partner integration | UNVERIFIED dates; see compliance docs |
| Sales (quotes, orders, delivery, invoices, credit limits) | MVP | ERPNext core | |
| Purchasing (requests, orders, receipts, supplier invoices) | MVP | ERPNext core | |
| Inventory (items, warehouses, batches optional, stock counts, valuation) | MVP | ERPNext core | Multi-branch |
| Role views and approval inbox | MVP | Platform + Operate | Generated from Blueprint |
| Reports library and basic builder | MVP | Operate | Numbers from code via semantic layer |
| Tenant branding, light/dark themes | MVP | Platform | [theming-and-tenant-branding.md](theming-and-tenant-branding.md) |
| Document intake (Arabic OCR) for supplier invoices and receipts | MVP (basic), later (depth) | Discovery/Operate | Content is untrusted input |
| CRM (leads, opportunities, contacts, pipeline, web-to-lead forms) | Phase 1: contracts now | ERPNext core CRM doctypes | Never the AGPL CRM, Helpdesk, Insights or Gameplan apps. Gmail sync deferred. BPL-052, BPL-056, WEB-031 |
| Projects (board, calendar and timeline views, billable timesheets) | Phase 1: contracts now | ERPNext core Task and Timesheet | Timesheets can't be invoiced twice. BPL-053, BPL-057, WEB-032 |
| Manufacturing (BOM, work orders, job cards, stock entries) | Phase 1: contracts now | ERPNext core | Stock and valuation postings rigid zone (Tier 3), computed by the engine. BPL-054, BPL-058, WEB-033 |
| Marketing (email through the tenant's own provider, simple triggers, segments with consent) | Phase 1: contracts now | Email and messaging connectors | Sends and tracking need consent. BPL-055, BPL-066, BPL-059, WEB-034, WEB-037 |
| Omnichannel inbox (WhatsApp, Instagram, Messenger, SMS) | Phase 1: contracts now | Messaging connector (Meta's business platform), local SMS | Inbound text is untrusted; the tenant's own Meta account pays. DSC-022, DSC-024, WEB-035 |
| Payments (hosted pay links, bring your own gateway) | Phase 1: contracts now | Payments connector, one adapter per gateway | No card data, no Seshna merchant account; Tier 3. Pausing money uses a kill (ADR-0076 item 12). DSC-021, DSC-023 |
| HR and expenses (employee master, documents and expiry dates, leave, attendance, claims) | Phase 1: after GPL | HRMS | Salary and ID fields hidden by field-level permissions. ERP-038, ERP-043 |
| Payroll (Egypt social insurance and salary tax; Qatar WPS file, gratuity; Saudi Mudad and GOSI and UAE WPS one notch behind) | Phase 1: rigid zone, built last | Our own service per market outside the engine (ADR-0080), reading HRMS | The one writer for salary amounts. Pilot bank must accept the WPS file. CMP-015, CMP-048 |
| Corporate tax and withholding worksheets | Phase 1: rigid zone | Our own deterministic worksheets per market | We prepare, the company files |
| E-commerce (our own storefront, paid add-on) | Phase 1: contracts now | Separate service on its own instance | Catalogue, cart, hosted checkout, cash on delivery, couriers through one shipping contract; only real orders touch the books; Egypt needs a named e-receipt issuer. Not the Webshop engine app |
| Point of sale (connector to an existing POS vendor) | Phase 1: connector | POS vendor per market | Vendor-issued receipts imported as already reported; in Egypt the vendor must be on ETA's approved list. CMP-050, CMP-051 |
| Click-to-accept for low-risk documents | Phase 1 | Our own audited flow | Regulated e-signature excluded in writing |
| Zakat worksheet | Saudi market-release criterion | Reports plus country pack | Excluded in writing for Egypt and Qatar. CMP-049 (CMP-013 is its report slice) |
| Multi-entity, consolidation | Later (Scale plan) | | |
| Direct integrations (Mudad, GOSI, Qiwa APIs, banks) | Later | Connectors | May need partner status (UNVERIFIED) |
| Financing | Later (revenue line idea) | | Investor story, not scope |

## Explicit not-doing list (v1)
- No custom ledger, tax engine or payroll maths written or altered by AI.
- No per-client code or forks; a need no component covers becomes a candidate component.
- No POS-first retail or F&B, clinics, manufacturers or e-commerce platforms as customer segments (rejected for now, [../strategy/02-niche-and-launch-country.md](../strategy/02-niche-and-launch-country.md)). ADR-0076 adds a point-of-sale connector, manufacturing and e-commerce as modules for the trading niche; it does not change the segment.
- No on-premise or hybrid delivery; no VPS per client.
- No tax or zakat filing on the customer's behalf; we provide data and worksheets only.
- No native mobile apps; responsive web only.
- No browser-session connector in v1 (late fallback only).
- No selling model tokens; customers see AI actions.
- No custom domains per tenant in v1.
- No third-party marketplace for components in v1.
- No AGPL engine apps (CRM, Helpdesk, Insights, Gameplan and others), ever (ADR-0076).
- No card data and no Seshna merchant account; payments go through the customer's own gateway.

## Country packs and per-company calendars (added)
- Markets: KSA, UAE, Egypt and Qatar (all phase 1, no fixed launch order, ADR-0024). Compliance, tax codes, document templates, payroll files, currency and calendar defaults are delivered as country packs, specified in [../architecture/country-packs.md](../architecture/country-packs.md) (written by another agent). Egypt and Qatar pack contents: research needed.
- Calendars, week, holidays, fiscal year and time zone are per-company settings with country defaults: [../architecture/calendars-and-locale.md](../architecture/calendars-and-locale.md). UI: Settings > Company calendar and week ([app-screens.md](app-screens.md)).
