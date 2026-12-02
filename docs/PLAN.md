# Master plan

Status: accepted
Owner: eldon

This table is the single list of work. Order is by dependency and gates, not by date. Gates are defined in [GATES.md](GATES.md). Rules:
- One row per task. IDs are permanent; never reuse one. Add new rows at the end of their prefix block.
- Status is one of `todo`, `doing`, `done`, `blocked`. Owner is `eldon`, `partner` or `unassigned`.
- Pick a `todo` row whose `Depends` are all `done`. Set it to `doing` with an owner in the same PR that starts the work.
- A row is `done` only when its output is merged and linked from the session log.
- `scripts/check_docs.py` parses this table; keep the 7 columns and the ID format `PREFIX-NNN`.

Prefixes: GOV governance and workflow, LEG legal and company, SEC security, DAT data, CMP compliance, BPL Blueprint and library (Part 2), DSC discovery (Part 1), ERP runtime (Part 3), OPR operate (Part 4), PLT platform (Part 5), INF infrastructure, BRD brand and design system, WEB marketing site and app screens, QA quality, GTM go-to-market, FND fundraising. CE-SEC is the change-engine security series.

| ID | Item | Part | Gate | Depends | Owner | Status |
|---|---|---|---|---|---|---|
| GOV-001 | Private GitHub repo exists (EldonsLogic/Orrery) | Governance | G0 | - | eldon | done |
| GOV-002 | Create GitHub organisation, transfer repo, decide final repo name | Governance | G0 | GOV-001 | eldon | todo |
| GOV-003 | Rewrite AGENTS.md, CLAUDE.md, GEMINI.md as canonical agent rules | Governance | G0 | GOV-001 | eldon | done |
| GOV-004 | Docs skeleton: START-HERE, PLAN, GATES, STATUS, logs, ADR folder | Governance | G0 | GOV-003 | eldon | done |
| GOV-005 | Docs scripts: check_docs, build_status, new_log, session_start, scan_secrets | Governance | G0 | GOV-004 | eldon | done |
| GOV-006 | CI workflow: docs gate, secret scan, PR log gate | Governance | G0 | GOV-005 | eldon | done |
| GOV-007 | First green CI run on GitHub after bootstrap push | Governance | G0 | GOV-006 | eldon | done |
| GOV-008 | Branch protection on main: PRs only, required checks, no force push, admins included (done via public repo, ADR-0021) | Governance | G0 | GOV-007 | eldon | done |
| GOV-009 | Add partner (sayegh9) as admin; confirm CODEOWNERS review works | Governance | G0 | GOV-002 | eldon | done |
| GOV-010 | Install pre-commit hooks on both founders' machines | Governance | G0 | GOV-005 | eldon | done |
| GOV-011 | Agent role specs, routing rules, model registry | Governance | G0 | GOV-003 | eldon | done |
| GOV-012 | Fill model registry rows for Codex and Antigravity | Governance | G0 | GOV-011 | partner | done |
| GOV-013 | Partner reviews ADR-0001..0014 and strategy decisions D-P2-1..11 | Governance | G0 | GOV-009 | partner | done |
| GOV-014 | Trial the cross-model PR review routine on the first real PR | Governance | G0 | GOV-008 | eldon | done |
| GOV-015 | Draft ADR-0001..0014 | Governance | G0 | GOV-004 | eldon | done |
| GOV-016 | Autonomy metrics file and monthly reporting template (strategy/08) | Governance | G1 | GOV-004 | eldon | done |
| GOV-017 | Exceptions register process (every manual step logged with reason) | Governance | G2 | GOV-016 | eldon | done |
| GOV-018 | Retire docs/HANDOFF.md in favour of docs/log and STATUS | Governance | G0 | GOV-004 | eldon | done |
| GOV-019 | Pick issue/PR labels and project board mapping to PLAN IDs | Governance | G0 | GOV-008 | eldon | done |
| GOV-020 | Periodic plan review: re-rank, close stale rows, check gate criteria | Governance | G1 | GOV-016 | eldon | done |
| GOV-021 | Repo hygiene checker and strict two-person and file-placement rules (AGENTS.md, scripts/check_repo_hygiene.py, CI) | Governance | G0 | GOV-004 | eldon | done |
| GOV-022 | Onboarding guide with one-time setup, founder lanes, first tasks and pending decisions (docs/ONBOARDING.md) | Governance | G0 | GOV-004 | eldon | done |
| GOV-023 | Task-trail gate in CI (log has valid plan IDs, rows not left todo when code changes) and per-founder queues in STATUS | Governance | G0 | GOV-006 | eldon | done |
| GOV-024 | Enforcement layers: commit-msg and pre-push hooks, finish_session gate, main-guard audit workflow, ADR-0019 | Governance | G0 | GOV-023 | eldon | done |
| GOV-025 | Lane guard: scripts/lanes.json and check_lanes.py in CI, pre-push and finish_session; cross-lane waiver in the session log (ADR-0020) | Governance | G0 | GOV-024 | eldon | done |
| GOV-026 | Public repo with branch protection, secret scanning, outsider limits (ADR-0021) | Governance | G0 | GOV-008 | eldon | done |
| GOV-027 | Repo is public only for a while (founder, 2026-11-07): before switching back to private, decide the GitHub plan, because branch protection needs a paid plan on a private repo; forks and caches of anything published stay public | Governance | G2 | GOV-008 | eldon | done |
| GOV-028 | Cloud-session support: gh-optional finish gate, founder detection fallbacks, CI check that every commit names a plan ID, cloud guidance in onboarding | Governance | G0 | GOV-024 | eldon | done |
| GOV-029 | One personal GitHub account per founder in lanes, owners and docs; recover unmerged work (ADR-0023) | Governance | G0 | GOV-028 | eldon | done |
| LEG-001 | Founders' agreement: roles, equity, decision rights, IP assignment incl. partner prototype | Legal | G0 | - | eldon | done |
| LEG-002 | Add LICENSE file policy (proprietary, all rights reserved) and per-folder licence notes (interim LICENSE added; counsel to finalise) | Legal | G0 | GOV-004 | eldon | doing |
| LEG-003 | Engage counsel in KSA, UAE, Egypt and Qatar; scope of work | Legal | G0 | - | eldon | doing |
| LEG-004 | Third-party licence register (every adopted OSS component, version, licence; partner first lists every Frappe or ERPNext app and add-on used locally) | Legal | G0 | GOV-004 | partner | done |
| LEG-005 | Register seshna.com and the social handles (ADR-0066): seshna.com bought by Eldon 2026-11-27; social handles registered as @getseshna, since @seshna was not available or not chosen | Legal | G0 | - | eldon | done |
| LEG-006 | GPL licence-boundary answer for SaaS-only delivery (ADR-0074, option C): research note (docs/research/gpl-saas-boundary.md, #388) plus counsel's written answer on ADR-0074 uncertainties 3 to 6 and the cited statute texts (counsel-scope Q8); counsel before anything that conveys a copy (LEG-017) | Legal | G1 | LEG-003 | eldon | doing |
| LEG-007 | Counsel opinion: vendor certification needed to sell ZATCA-compliant software | Legal | G1 | LEG-003 | eldon | todo |
| LEG-008 | Name clearance: trademark search and counsel opinion (KSA, UAE, Egypt, Qatar, international) | Legal | G1 | LEG-003 | eldon | todo |
| LEG-009 | Trademark policy check: no ERPNext or Frappe in product name or ads | Legal | G1 | LEG-006 | eldon | todo |
| LEG-010 | Company entity decision (KSA, UAE, Egypt, Qatar, or several) and incorporation | Legal | G2 | LEG-003,LEG-001 | eldon | todo |
| LEG-011 | UAE entity serving KSA clients: counsel review | Legal | G2 | LEG-010 | eldon | todo |
| LEG-012 | Counsel opinion: PDPL cross-border processing by LLM providers | Legal | G2 | LEG-003 | eldon | todo |
| LEG-013 | Customer contract template: fixed setup, anonymised-reuse clause, IP clause, no free pilots | Legal | G2 | LEG-010 | eldon | todo |
| LEG-014 | Contractor and employee agreements; AI-tool confidentiality policy | Legal | G2 | LEG-010 | eldon | todo |
| LEG-015 | Terms of service, privacy policy, data processing agreement | Legal | G3 | LEG-012,LEG-013 | eldon | todo |
| LEG-016 | Insurance: professional indemnity and cyber | Legal | G3 | LEG-010 | eldon | todo |
| LEG-017 | Hybrid or on-prem distribution legal review (GPL) | Legal | G5 | LEG-006 | eldon | todo |
| LEG-018 | Counsel: is any customer-visible open-source notice required for the engine in a SaaS (single allowed exception to ADR-0016)? | Legal | G1 | LEG-006 | eldon | todo |
| CE-SEC-001 | Change engine: stop accepting caller-supplied roles from request kwargs on whitelisted endpoints | Security | G0 | BPL-001 | partner | done |
| CE-SEC-002 | Change engine: role lookup must fail closed, never fall back to System Manager on error | Security | G0 | BPL-001 | partner | done |
| CE-SEC-003 | Change engine: permission check on runtime-policy registration; persist policies per site, not in process memory | Security | G0 | BPL-001 | partner | done |
| CE-SEC-004 | Change engine: LLM test-connection endpoint must not accept client-supplied API key or base URL | Security | G0 | BPL-001 | partner | done |
| CE-SEC-005 | Change engine: CI against a real Frappe bench instead of mocks | Security | G1 | BPL-001,ERP-001 | partner | done |
| CE-SEC-006 | Change engine: policy conditions fail closed (an unevaluable comparison on a missing or wrongly typed field denies instead of allowing; is/is not compare against their literal) | Security | G0 | CE-SEC-003 | partner | done |
| CE-SEC-007 | Change engine: live MariaDB Suite B runs only on explicit opt-in with credentials from the environment (no root/admin defaults, no silent writes to a local database) | Security | G0 | CE-SEC-003 | partner | done |
| SEC-001 | Threat model for the five parts and four contracts | Security | G1 | GOV-015 | eldon | done |
| SEC-002 | Secrets management design (store, rotate, never in repo) | Security | G1 | SEC-001 | partner | done |
| SEC-003 | Prompt-injection defence design: untrusted-content tagging, tool allowlists, no instruction following from data | Security | G1 | SEC-001 | eldon | done |
| SEC-004 | Cross-tenant isolation test suite | Security | G1 | ERP-003 | partner | doing |
| SEC-005 | MFA for owners, staff and support access | Security | G2 | PLT-005 | eldon | done |
| SEC-006 | Brand asset upload enforcement in storage: PNG/JPG/SVG only, size limits, SVG sanitiser, malware scan, per-tenant storage (rules from SEC-018) | Security | G2 | PLT-017,SEC-018 | partner | todo |
| SEC-007 | Dependency and SBOM scanning for Python and Node (beyond dependabot actions) | Security | G2 | GOV-006 | eldon | done |
| SEC-008 | Audit log integrity: append-only, hash-chained, exported off-box | Security | G2 | PLT-015 | eldon | todo |
| SEC-009 | Rate limits and abuse controls on chat and gateway | Security | G2 | PLT-026 | eldon | doing |
| SEC-010 | Sandbox and static analysis for factory-built components | Security | G2 | BPL-015 | eldon | done |
| SEC-011 | Encryption at rest and in transit; per-tenant key management | Security | G3 | INF-005 | partner | todo |
| SEC-012 | Security baseline checklist for paying customers | Security | G3 | SEC-004,SEC-008 | eldon | todo |
| SEC-013 | Incident response plan and PDPL breach notification process | Security | G3 | LEG-012 | eldon | todo |
| SEC-014 | Red-team of agents: injection via uploaded documents and connectors | Security | G3 | QA-006 | eldon | done |
| SEC-015 | Egress and credential controls for the isolated browser runner | Security | G3 | INF-009 | partner | todo |
| SEC-016 | Independent penetration test | Security | G3 | SEC-012 | eldon | todo |
| SEC-017 | Security certification readiness (ISO 27001 or SOC 2; pick one with counsel) | Security | G5 | SEC-016 | eldon | todo |
| DAT-001 | Data classification and retention policy | Data | G1 | SEC-001 | eldon | done |
| DAT-002 | Anonymised sample datasets for dev, demos and evals (no real customer data) | Data | G1 | - | eldon | done |
| DAT-003 | Data residency map: what is stored where, which model region sees what | Data | G2 | DAT-001,INF-001 | eldon | todo |
| DAT-004 | Per-tenant backups and point-in-time restore | Data | G3 | INF-005 | partner | todo |
| DAT-005 | Restore drills with timed results | Data | G3 | DAT-004 | partner | todo |
| DAT-006 | Tenant export in an open format | Data | G3 | PLT-004 | partner | todo |
| DAT-007 | Tenant deletion with verification and certificate | Data | G3 | PLT-004 | partner | todo |
| DAT-008 | Anonymisation pipeline for promoting generalised patterns across tenants | Data | G4 | DAT-001,LEG-013 | eldon | todo |
| DAT-009 | Synthetic data generator for dev, demos and previews (no real data; ADR-0018) | Data | G1 | DAT-002 | eldon | done |
| CMP-001 | Re-verify UNVERIFIED regulation rows in research/03 against official sources | Compliance | G0 | LEG-003 | eldon | todo |
| CMP-002 | Evaluate ERPGulf ZATCA app: licence, Phase 2 coverage, maintenance | Compliance | G1 | ERP-001 | partner | done |
| CMP-003 | ZATCA Phase 1 invoice generation (QR, mandatory fields) | Compliance | G1 | CMP-002 | partner | done |
| CMP-004 | ZATCA Phase 2 invoice passes ZATCA sandbox (signing, hash chain, clearance and reporting) | Compliance | G1 | CMP-003,CMP-033,SEC-002 | partner | todo |
| CMP-005 | Hijri date support in fields, display and print | Compliance | G1 | ERP-001 | partner | todo |
| CMP-006 | KSA chart of accounts template and tax codes | Compliance | G1 | ERP-001 | partner | done |
| CMP-007 | ZATCA onboarding automation per tenant (CSID, certificates, environments) | Compliance | G2 | CMP-004,PLT-003 | partner | todo |
| CMP-008 | ZATCA regression suite run on every engine or component change | Compliance | G2 | CMP-004,QA-001 | partner | todo |
| CMP-009 | UAE e-invoicing: choose accredited service provider | Compliance | G2 | CMP-001 | eldon | done |
| CMP-010 | KSA VAT return report | Compliance | G2 | CMP-006 | partner | doing |
| CMP-011 | UAE e-invoicing integration via the chosen provider | Compliance | G3 | CMP-009 | partner | todo |
| CMP-012 | UAE VAT return report | Compliance | G3 | CMP-011 | partner | todo |
| CMP-013 | Zakat report | Compliance | G3 | CMP-010 | partner | todo |
| CMP-014 | UAE corporate tax report | Compliance | G3 | CMP-012 | partner | todo |
| CMP-015 | Payroll with WPS file output (KSA, then UAE) | Compliance | G3 | ERP-038 | partner | todo |
| CMP-016 | GOSI contribution calculation and reporting | Compliance | G3 | CMP-015 | partner | todo |
| CMP-017 | PDPL programme: records of processing, consent, subject requests, DPO decision | Compliance | G3 | LEG-012 | eldon | todo |
| CMP-018 | NCA controls applicability review | Compliance | G3 | CMP-001 | eldon | todo |
| CMP-019 | Review of Saudi AI and data-hosting rules that affect the gateway and hosting | Compliance | G0 | CMP-001 | eldon | todo |
| CMP-020 | Regulation change watcher feeding versioned compliance components | Compliance | G4 | CMP-008 | partner | todo |
| BPL-001 | Import the prototype change engine into apps/engine as the change-engine module (renamed) | Blueprint | G0 | LEG-001 | partner | done |
| BPL-002 | Blueprint schema v0 in contracts/ | Blueprint | G1 | GOV-015 | eldon | done |
| BPL-003 | Blueprint validator | Blueprint | G1 | BPL-002 | eldon | done |
| BPL-004 | Compiler: Blueprint to engine configuration | Blueprint | G1 | BPL-003,BPL-025 | eldon | done |
| BPL-005 | Hand-written trading and distribution Blueprint fixture | Blueprint | G1 | BPL-002 | eldon | done |
| BPL-006 | Blueprint diff | Blueprint | G1 | BPL-003 | eldon | done |
| BPL-007 | Apply with preview and DDL plan gate (change engine) | Blueprint | G1 | BPL-026,BPL-001,BPL-012 | partner | done |
| BPL-008 | Rollback to a previous Blueprint version | Blueprint | G1 | BPL-007 | partner | done |
| BPL-009 | Component manifest schema v0 in contracts/ | Blueprint | G1 | GOV-015 | eldon | done |
| BPL-010 | Component registry (list, version, compatibility) | Blueprint | G1 | BPL-009 | eldon | done |
| BPL-011 | Event stream contract implementation | Blueprint | G1 | BPL-002 | eldon | done |
| BPL-012 | Engine adapter implementation in apps/engine that passes the BPL-025 conformance tests | Blueprint | G1 | BPL-025 | partner | done |
| BPL-013 | Branding section in the Blueprint schema (ADR-0014) | Blueprint | G1 | BPL-002 | eldon | done |
| BPL-014 | Component certification levels and test harness | Blueprint | G1 | BPL-010 | eldon | done |
| BPL-015 | Component factory sandbox: build and test components in isolation | Blueprint | G2 | BPL-014 | eldon | done |
| BPL-016 | Component request pipeline: gap to AI-drafted request with spec and tests | Blueprint | G2 | BPL-014,DSC-006 | eldon | done |
| BPL-017 | Factory: AI drafts component code and tests from a request | Blueprint | G2 | BPL-015,PLT-026 | eldon | todo |
| BPL-018 | Simulator: replay a month of the owner's data on the compiled tenant | Blueprint | G2 | BPL-007,DSC-010 | eldon | done |
| BPL-019 | Simulation report: expected versus actual, anomalies, owner sign-off view | Blueprint | G2 | BPL-018 | eldon | done |
| BPL-020 | Build state machine draft to live, with the human gate | Blueprint | G2 | BPL-007,PLT-013 | eldon | done |
| BPL-021 | Blueprint versioning and schema migration | Blueprint | G2 | BPL-006 | eldon | done |
| BPL-022 | Reuse metrics and Platform Autonomy Rate computation | Blueprint | G2 | BPL-010,GOV-016 | eldon | done |
| BPL-023 | Exceptions register tooling | Blueprint | G2 | GOV-017 | eldon | done |
| BPL-024 | Promotion of generalised patterns into the library | Blueprint | G4 | DAT-008,BPL-016 | eldon | todo |
| DSC-001 | Interview protocol v0, Arabic and English | Discovery | G1 | GTM-002 | eldon | done |
| DSC-002 | Template Blueprint: trading and distribution | Discovery | G1 | BPL-005 | eldon | done |
| DSC-003 | Connector interface spec and tier definitions | Discovery | G1 | GOV-015 | eldon | done |
| DSC-004 | Template-first discovery flow: show draft, owner corrects | Discovery | G2 | DSC-002,OPR-010 | eldon | done |
| DSC-005 | Interview agent in Arabic and English | Discovery | G2 | DSC-001,OPR-010 | eldon | done |
| DSC-006 | Gap analysis: Blueprint versus library | Discovery | G2 | BPL-010,DSC-004 | eldon | done |
| DSC-007 | Owner-readable visual Blueprint viewer | Discovery | G2 | BPL-003,WEB-003 | eldon | done |
| DSC-008 | Quote generator from Blueprint and gap analysis | Discovery | G2 | DSC-006 | eldon | done |
| DSC-009 | Owner approval flow (draft to owner_approved) | Discovery | G2 | DSC-007,BPL-020 | eldon | done |
| DSC-010 | Connector framework: tiers, sandboxing, audit, untrusted-content handling | Discovery | G2 | DSC-003,SEC-003 | eldon | done |
| DSC-011 | Excel and CSV import connector | Discovery | G2 | DSC-010 | eldon | done |
| DSC-012 | Odoo extractor: read-only API access, export mapping | Discovery | G2 | DSC-010 | eldon | done |
| DSC-013 | Odoo to Blueprint field-mapping library | Discovery | G2 | DSC-012 | eldon | done |
| DSC-014 | Document intake with Arabic OCR (invoices, receipts, photos) | Discovery | G2 | DSC-010,QA-002 | eldon | done |
| DSC-015 | Email and WhatsApp forwarding intake | Discovery | G3 | DSC-014 | eldon | done |
| DSC-016 | Accountant review view in discovery | Discovery | G3 | DSC-007 | eldon | done |
| DSC-017 | Owner-driven isolated read-only browser session (no stored credentials) | Discovery | G4 | DSC-010,SEC-015,INF-009 | eldon | todo |
| DSC-018 | Second vertical template chosen from pilot evidence | Discovery | G3 | GTM-005 | eldon | todo |
| DSC-019 | Messy-data pre-validation and quarantine before any replay or import: Arabic name normalisation and duplicate grouping for owner confirmation (display spelling kept), date and stock-order checks, line and total reconciliation (flag, never correct), quarantine report; feeds BPL-018 and the opening-balance importer | Discovery | G2 | DSC-011,DSC-014 | eldon | done |
| ERP-001 | G1 spike: pin Frappe, ERPNext, HRMS versions (likely v15) and stand up a bench | Runtime | G1 | LEG-004 | partner | done |
| ERP-002 | Spike: 50-tenant load test on one bench pool | Runtime | G1 | ERP-003 | partner | done |
| ERP-003 | Scripted site-per-tenant creation | Runtime | G1 | ERP-001 | partner | done |
| ERP-004 | Version pin and upgrade policy document | Runtime | G1 | ERP-001 | partner | done |
| ERP-005 | Core module scope for trading and distribution (selling, buying, stock, accounts) | Runtime | G1 | ERP-001 | partner | done |
| ERP-006 | Arabic and RTL translation completion for in-scope modules | Runtime | G1 | ERP-005 | partner | done |
| ERP-007 | Bilingual tax invoice PDF print format | Runtime | G1 | CMP-003,ERP-006 | partner | done |
| ERP-008 | Blueprint roles to engine roles and user permissions mapping | Runtime | G1 | BPL-002 | partner | todo |
| ERP-009 | Engine event emitter feeding the event stream | Runtime | G1 | BPL-011 | partner | done |
| ERP-010 | HRMS skeleton: employees, leave, payroll structure, only what v1 needs | Runtime | G2 | ERP-005 | partner | done |
| ERP-011 | Component pack v1 for trading and distribution (price lists, credit limits, rep commission) | Runtime | G2 | BPL-014,ERP-005 | partner | done |
| ERP-012 | Frappe implementation of the engine adapter | Runtime | G1 | BPL-012,ERP-001 | partner | done |
| ERP-013 | Opening balances and master data importer; deterministic offline backend ready for Tier 3 review, live posting pending Q-303 | Runtime | G2 | DSC-011 | partner | doing |
| ERP-014 | Accounting correctness property tests (ledger balances, tax, rounding) | Runtime | G1 | ERP-005,QA-001 | partner | done |
| ERP-015 | Inventory valuation correctness tests | Runtime | G2 | ERP-014 | partner | done |
| ERP-016 | Tenant-branded document templates: tax invoice, quote, PO, with compliance layout locked | Runtime | G2 | BRD-006,CMP-003,ERP-007 | partner | done |
| ERP-030 | ERP-007 renderer cleanup: platform footer label instead of the product name, token-based styles, ERP-007's own line rows show the line discount and the document discount allocation, and the ERP-007 and ERP-016 document labels move from Python dicts to the i18n catalogue (document discounts are done in ERP-016) | Runtime | G2 | ERP-016 | partner | todo |
| ERP-017 | Branded email templates | Runtime | G3 | ERP-016 | partner | todo |
| ERP-018 | Component pack for a second vertical | Runtime | G4 | DSC-018 | partner | todo |
| OPR-001 | Agent runtime: loop, tool calls, traces, budgets | Operate | G2 | PLT-025 | eldon | done |
| OPR-002 | Intent router: discover, ask, act, change | Operate | G2 | OPR-001 | eldon | done |
| OPR-003 | Tool API generator: typed actions per tenant from the Blueprint | Operate | G2 | BPL-003 | eldon | done |
| OPR-004 | Tool permission enforcement with the caller's own role and scope | Operate | G2 | OPR-003,ERP-008 | eldon | todo |
| OPR-005 | Confirm-before-write previews for chat actions | Operate | G2 | OPR-004 | eldon | todo |
| OPR-006 | Semantic layer for metrics | Operate | G2 | BPL-003,ERP-009 | eldon | doing |
| OPR-007 | Approval inbox backend | Operate | G2 | OPR-004 | eldon | todo |
| OPR-008 | Report builder | Operate | G2 | OPR-006 | eldon | todo |
| OPR-009 | Change-by-chat through the Blueprint path | Operate | G2 | OPR-002,BPL-007 | eldon | done |
| OPR-010 | Chat service: sessions, streaming, Arabic and English | Operate | G2 | OPR-001 | eldon | done |
| OPR-011 | Role-based view generation (screens and tools per role) | Operate | G2 | OPR-003,WEB-011 | eldon | todo |
| OPR-012 | Chat transcript audit and retention | Operate | G2 | SEC-008,DAT-001 | eldon | todo |
| OPR-013 | Scheduled agents with budgets | Operate | G3 | OPR-001,PLT-026 | eldon | todo |
| OPR-014 | Per-tenant memory | Operate | G3 | OPR-001,DAT-001 | eldon | done |
| OPR-015 | WhatsApp or push channel for the chat | Operate | G4 | OPR-010,DSC-015 | eldon | doing |
| PLT-001 | Tenancy ADR-0006: site per tenant on shared in-country infrastructure | Platform | G0 | GOV-015 | eldon | done |
| PLT-002 | Identity ADR-0007: decide central identity with per-tenant roles | Platform | G0 | GOV-015 | eldon | done |
| PLT-003 | Tenant provisioning service | Platform | G1 | ERP-003,PLT-001 | partner | todo |
| PLT-004 | Tenant lifecycle states: trial, active, suspended, exported, deleted | Platform | G1 | PLT-003 | partner | todo |
| PLT-005 | Identity service (users, sessions, per-tenant roles) | Platform | G2 | PLT-002 | eldon | done |
| PLT-006 | Plans and entitlements model, everything unlocked at first | Platform | G2 | PLT-004 | eldon | todo |
| PLT-007 | Usage metering for AI actions, storage, users | Platform | G2 | PLT-006,BPL-011 | eldon | todo |
| PLT-008 | Billing and payments for our subscriptions | Platform | G3 | PLT-007,LEG-010 | eldon | todo |
| PLT-009 | AI model gateway: routing, budgets, caching, logs | Platform | G2 | QA-003 | partner | done |
| PLT-010 | Gateway regional routing and provider fallback | Platform | G3 | PLT-009,CMP-019 | partner | todo |
| PLT-011 | Per-tenant AI cost attribution and caps: regional durable BudgetStore behind the PLT-009 port, per agent and per grant attribution | Platform | G2 | PLT-009,PLT-025 | partner | todo |
| PLT-012 | Internal team console | Platform | G2 | PLT-005 | eldon | done |
| PLT-013 | Human review queue (team_reviewed gate) | Platform | G2 | PLT-012 | eldon | done |
| PLT-014 | Component factory review screens | Platform | G2 | PLT-012,BPL-016 | eldon | done |
| PLT-015 | Observability: logs, metrics, traces, alerts | Platform | G1 | INF-004 | partner | todo |
| PLT-016 | Feature flags | Platform | G2 | PLT-012 | eldon | done |
| PLT-017 | Per-tenant brand asset storage | Platform | G2 | PLT-003,INF-011 | partner | todo |
| PLT-018 | Entitlement to remove the Powered-by mark | Platform | G2 | PLT-006,BRD-007 | eldon | todo |
| PLT-019 | Audited just-in-time support access | Platform | G3 | PLT-012,SEC-008 | eldon | todo |
| PLT-020 | Status page and tenant notifications | Platform | G3 | PLT-015 | eldon | todo |
| PLT-021 | Per-tenant AI budget and quota enforcement from plan entitlements into the PLT-009 budget layers | Platform | G2 | PLT-011 | partner | todo |
| PLT-022 | Custom domains per tenant | Platform | G5 | PLT-017,INF-010 | partner | todo |
| PLT-023 | Self-serve signup and plan gating switched on | Platform | G5 | PLT-008,GTM-008 | eldon | todo |
| PLT-024 | Gateway: own API paths, block or rewrite engine paths, strip engine headers, rename cookies, map engine errors to our error model (ADR-0016); review fixes on PR #123, live binding awaits durable audit spool and identity-bound audit records | Platform | G1 | PLT-001 | partner | todo |
| INF-001 | Hosting decision: in-country provider shortlist and choice | Infrastructure | G1 | LEG-003,CMP-019 | partner | todo |
| INF-002 | Infrastructure as code baseline | Infrastructure | G1 | INF-001 | partner | todo |
| INF-003 | CI/CD for services (build, test, deploy to staging) | Infrastructure | G1 | GOV-007 | partner | done |
| INF-004 | Staging environment | Infrastructure | G1 | INF-002 | partner | todo |
| INF-005 | Production environment | Infrastructure | G3 | INF-004,SEC-002 | partner | todo |
| INF-006 | Container build and image scanning | Infrastructure | G2 | INF-003 | partner | todo |
| INF-007 | Cost monitoring per tenant and per service | Infrastructure | G3 | PLT-007 | partner | todo |
| INF-008 | Disaster recovery plan and failover test | Infrastructure | G4 | DAT-005 | partner | todo |
| INF-009 | Decide where the isolated browser runner lives (open question) | Infrastructure | G3 | SEC-003 | partner | done |
| INF-010 | Capacity plan and hosting at volume | Infrastructure | G5 | ERP-002,INF-007 | partner | todo |
| INF-011 | Asset delivery (CDN) for tenant brand assets | Infrastructure | G2 | INF-004 | partner | todo |
| INF-012 | Dev server and access: one small shared dev host for the engine and our services using infra/dev/docker, behind a login; founders create the account, project and access (ADR-0018) | Infrastructure | G1 | GOV-009 | eldon | todo |
| INF-013 | Vercel project connected to the repo with per-PR preview links; founders create the project (ADR-0018) | Infrastructure | G0 | GOV-009 | eldon | doing |
| INF-014 | OS-level sandbox for untrusted uploads (container or VM with no network, read-only mount, CPU, memory and time limits, seccomp) that runs the intake parsers; required before any real customer upload (Q-133 to Q-140 follow-ups, connector runtime is only logically sandboxed today) | Infrastructure | G2 | INF-004,DSC-010 | partner | todo |
| BRD-001 | Brand guidelines v1 (Quadrant) and placeholder logo | Brand | G0 | - | eldon | done |
| BRD-002 | Design tokens: light and dark, CSS and JSON | Brand | G0 | BRD-001 | eldon | done |
| BRD-003 | Identity decision: final name, logo direction, Arabic spelling. Decided 2026-11-23 (ADR-0066): Seshna, Latin letters only, Nuqta S mark, Cairo headings; the name was adopted before clearance, which is tracked under LEG-008 as a rollout risk (ADR-0066, R-034) | Brand | G1 | - | eldon | done |
| BRD-004 | Token layering: base, product theme, tenant overrides, user preference | Brand | G1 | BRD-002 | eldon | done |
| BRD-005 | Theme engine: light, dark, system, per-user persistence | Brand | G2 | BRD-004 | eldon | done |
| BRD-006 | Tenant colour guardrails: WCAG AA check in both themes, auto-adjust or reject | Brand | G1 | BRD-004 | eldon | done |
| BRD-007 | Brand asset pipeline: logo variants, auto-derived dark variant, size generation | Brand | G2 | BRD-004,SEC-018 | eldon | doing |
| BRD-008 | Favicon generation from the tenant logo | Brand | G2 | BRD-007 | eldon | todo |
| BRD-009 | Design system rollout: generate all logo files, sizes, favicons, social sizes, the product design system and brand guidelines from the Nuqta S kit, with Cairo headings and Readex Pro body (ADR-0066) | Brand | G2 | BRD-003,LEG-008 | eldon | todo |
| BRD-010 | UI component library built from tokens | Brand | G2 | BRD-005 | eldon | done |
| BRD-011 | Font licence and Arabic typography verification | Brand | G1 | BRD-001 | eldon | doing |
| BRD-012 | Icon set licence check | Brand | G1 | BRD-001 | eldon | done |
| BRD-013 | Pre-counsel name screening for candidate names (Seshna, Sesh): trademark, company, connotation and domain signals; input to LEG-008 and BRD-003 | Brand | G1 | - | eldon | done |
| BRD-014 | Integrate the Seshna brand kit (Nuqta S mark, Cairo Bold wordmark, Cairo for headings with Readex Pro body): rewrite docs/brand guidelines, logo build tool and generated assets, heading-font tokens, web icons, manifest and self-hosted fonts | Brand | G1 | - | eldon | done |
| BRD-016 | One Arabic standard for all Seshna copy: clear neutral Modern Standard Arabic readable across KSA, UAE, Egypt and Qatar (docs/brand/13-arabic-style.md: dialect table, glossary), and the marketing site's Arabic rewritten to it; native review before launch | Brand | G2 | - | eldon | doing |
| WEB-001 | Marketing website v1, bilingual | Web | G2 | BRD-009 | eldon | todo |
| WEB-002 | Contact and waitlist form with PDPL consent | Web | G2 | WEB-001,LEG-012 | eldon | todo |
| WEB-003 | App shell: sign-in, workspace switcher, navigation | Web | G2 | PLT-005,BRD-010 | eldon | done |
| WEB-004 | Chat screen with modes | Web | G2 | WEB-003,OPR-010 | eldon | done |
| WEB-005 | Approval inbox screen | Web | G2 | WEB-003,OPR-007 | eldon | todo |
| WEB-006 | Reports and dashboard screens | Web | G2 | WEB-003,OPR-008 | eldon | todo |
| WEB-007 | Settings: Branding screen with live preview and contrast feedback | Web | G2 | WEB-003,BRD-006,BRD-007 | eldon | done |
| WEB-008 | Login page with tenant branding | Web | G2 | WEB-003,BRD-007 | eldon | todo |
| WEB-009 | Settings: document templates for tenant-branded invoices | Web | G3 | WEB-007,ERP-016 | eldon | todo |
| WEB-010 | Settings: users, roles and scopes | Web | G2 | WEB-003,ERP-008 | eldon | todo |
| WEB-011 | Role-based navigation and views | Web | G2 | WEB-003,ERP-008 | eldon | todo |
| WEB-012 | First-run onboarding screens | Web | G2 | WEB-004 | eldon | done |
| WEB-013 | Mobile responsive layout and installable web app | Web | G3 | WEB-004 | eldon | done |
| WEB-014 | Pricing page | Web | G3 | GTM-008,WEB-001 | eldon | todo |
| WEB-015 | Bilingual help centre | Web | G3 | WEB-001 | eldon | todo |
| QA-001 | Eval framework and CI hook | Quality | G1 | GOV-006 | eldon | done |
| QA-002 | Arabic eval set v0 (100 prompts: accounting terms, dialects, numbers) | Quality | G1 | QA-001 | eldon | done |
| QA-003 | Model bake-off on the Arabic eval set | Quality | G1 | QA-002 | eldon | done |
| QA-004 | Compiler snapshot tests on Blueprint fixtures | Quality | G1 | BPL-004 | eldon | done |
| QA-005 | Agent behaviour evals (tool choice, refusal, confirm-before-write) | Quality | G2 | OPR-002,QA-001 | eldon | done |
| QA-006 | Prompt-injection eval suite | Quality | G2 | SEC-003,QA-001 | eldon | done |
| QA-007 | Contrast tests for tenant themes in light and dark | Quality | G2 | BRD-006 | eldon | done |
| QA-008 | RTL visual regression tests, including tenant-branded screens and documents | Quality | G2 | BRD-010 | eldon | done |
| QA-009 | End-to-end rehearsal: discovery to simulated Blueprint to live on synthetic data | Quality | G2 | BPL-020,DSC-009,OPR-010 | eldon | doing |
| QA-010 | Eval thresholds enforced in CI as release gate | Quality | G2 | QA-005,QA-002 | eldon | done |
| QA-011 | Simulator accuracy test against known outcomes | Quality | G2 | BPL-018 | eldon | done |
| QA-012 | Release checklist | Quality | G2 | QA-010 | eldon | done |
| QA-013 | Load and soak tests | Quality | G3 | ERP-002,INF-005 | partner | todo |
| QA-014 | Accessibility audit (WCAG AA) | Quality | G3 | WEB-013 | eldon | doing |
| GTM-001 | Niche decision: trading and distribution first | GTM | G0 | - | eldon | done |
| GTM-002 | 20-30 buyer and accountant interviews in the niche | GTM | G1 | - | eldon | todo |
| GTM-003 | Interview synthesis: ICP, pains, who vetoes, willingness to pay | GTM | G1 | GTM-002 | eldon | todo |
| GTM-004 | Dubai Create AI Agents Championship: choose the narrow agent and plan (dates UNVERIFIED) | GTM | G1 | - | eldon | done |
| GTM-005 | Pilot A: sign a paid pilot with the anonymised-reuse clause | GTM | G2 | LEG-013,GTM-003 | eldon | todo |
| GTM-006 | Pilot A: run discovery to live | GTM | G2 | GTM-005,QA-009 | eldon | todo |
| GTM-007 | Pricing tests (Van Westendorp and anchor tests) | GTM | G2 | GTM-003 | eldon | todo |
| GTM-008 | Pricing and packaging v1 | GTM | G3 | GTM-007,PLT-006 | eldon | todo |
| GTM-009 | Sales deck and demo script | GTM | G2 | GTM-003 | eldon | todo |
| GTM-010 | Pilot B: Odoo migration pilot | GTM | G3 | GTM-006,DSC-013 | eldon | todo |
| GTM-011 | Support process: channels, hours, severity, escalation | GTM | G3 | PLT-019 | eldon | todo |
| GTM-012 | Accountant channel programme | GTM | G3 | GTM-003 | eldon | todo |
| GTM-013 | Case study from Pilot A | GTM | G3 | GTM-006 | eldon | todo |
| GTM-014 | Customer success playbook | GTM | G4 | GTM-011 | eldon | todo |
| GTM-015 | Second market (UAE) launch plan | GTM | G5 | CMP-011 | eldon | todo |
| GTM-016 | Partner and reseller programme | GTM | G5 | GTM-014 | eldon | todo |
| FND-001 | Investor shortlist from research/05, re-verified | Fundraising | G1 | - | eldon | done |
| FND-002 | Accelerator evaluation (Hub71+, Antler) after the spike | Fundraising | G2 | ERP-001 | eldon | done |
| FND-003 | Financial model | Fundraising | G2 | GTM-007 | eldon | todo |
| FND-004 | Pitch deck | Fundraising | G2 | GTM-006 | eldon | todo |
| FND-005 | Data room | Fundraising | G2 | LEG-010 | eldon | todo |
| FND-006 | Autonomy and reuse chart for investors | Fundraising | G3 | BPL-022,GTM-006 | eldon | todo |
| FND-007 | Cap table and funding terms with counsel | Fundraising | G3 | LEG-010 | eldon | todo |
| FND-009 | Remove the investor shortlist from the public repo (AGENTS.md: no investor documents; ADR-0021): delete `docs/fundraising/investor-shortlist.md` and keep it in the founders' private notes. Git history still holds the earlier versions | Fundraising | G1 | - | eldon | done |
| CMP-021 | Country pack framework: pack contents, selection by company profile, allowed overrides (ADR-0015) | Compliance | G1 | BPL-002,BPL-009 | partner | done |
| CMP-022 | Calendar and Hijri (Umm al-Qura) conversion library choice, licence and tests | Compliance | G1 | CMP-005 | partner | done |
| CMP-023 | Per-company calendar and week settings (week start, weekend, working days and hours, Ramadan hours, number system) | Compliance | G2 | CMP-021,CMP-022 | partner | doing |
| CMP-024 | Holiday calendars per country with admin-editable moon-sighting overrides | Compliance | G2 | CMP-023 | partner | todo |
| CMP-025 | Fiscal-year type and start handling; zakat period handling | Compliance | G2 | CMP-023,CMP-013 | partner | todo |
| CMP-026 | Timezone handling and Egypt daylight-saving rules (UNVERIFIED) | Compliance | G2 | CMP-023 | partner | todo |
| CMP-027 | Egypt market research: e-invoicing, VAT, data protection, payroll (all UNVERIFIED) | Compliance | G1 | CMP-001 | eldon | done |
| CMP-028 | Egypt country pack | Compliance | G2 | CMP-027,CMP-021 | partner | done |
| CMP-029 | UAE country pack and KSA country pack built on the framework | Compliance | G2 | CMP-021,CMP-006 | partner | done |
| ERP-019 | Dual-date display (Gregorian plus Hijri) on documents, locked regions respected | Runtime | G2 | CMP-022,ERP-016 | partner | todo |
| ERP-020 | Engine headless and internal-only: disable Desk and default web routes for tenants; no direct internet exposure (ADR-0016) | ERP runtime | G1 | ERP-001 | partner | done |
| WEB-016 | Date pickers and entry in both Gregorian and Hijri calendars, RTL | Web | G2 | CMP-022,BRD-010 | eldon | done |
| WEB-017 | Own login, password-reset, error pages, emails and print formats; no engine templates reach customers (ADR-0016) | Web | G1 | BRD-001 | eldon | done |
| WEB-018 | Decide the web stack (short ADR) before building screens; then host the design-system preview pages first, then clickable chat screens (ADR-0018) | Web | G0 | BRD-002 | eldon | done |
| WEB-019 | Host the static design-system preview pages from docs/brand on the preview project | Web | G1 | INF-013 | eldon | todo |
| WEB-020 | Studio: a local live app on the merged code (edit a Blueprint, compile, apply to the in-memory engine, check brand colour, read a synthetic bilingual invoice); the real adapter plugs in with STUDIO_ENGINE | Web | G1 | BPL-004,BRD-004,DAT-002 | eldon | done |
| WEB-021 | Scaffold web/ per ADR-0022: pnpm workspace, Next.js app and marketing, token import, i18n with Arabic default, token-only lint rule, one design-system preview page, CI web job | Web | G1 | WEB-018,BRD-005 | eldon | done |
| WEB-022 | AG-UI paper spike: map the chat-to-screen needs to AG-UI events and set security rules (docs/research/web-022-ag-ui-spike.md); the code spike and the adoption ADR belong to WEB-004 | Web | G1 | WEB-018 | eldon | done |
| WEB-023 | Generic record list and form screens driven by the Blueprint and the Tool API: filters, search, create, edit, amend, submit, cancel, linked records, per document type and master data; role scope, risk class, confirm-before-write and audit (docs/product/app-screens.md) | Web | G2 | WEB-003,OPR-003,OPR-004 | eldon | done |
| WEB-024 | Bulk import and export per document type in the UI: CSV and Excel, mapping, validation preview, error report, nothing written until confirmed; reuses the DSC-011 tabular connector | Web | G2 | WEB-023,DSC-011 | eldon | done |
| WEB-025 | Department home screens: sales, purchasing, inventory and warehouse, accounting and finance (HR later), built from the record screens and the metrics layer | Web | G2 | WEB-023,WEB-006 | eldon | todo |
| WEB-026 | Chat stream client in web/app per ADR-0044: pinned @ag-ui/client, SSE only, allow-listed events rendered by our token-themed RTL components, model text as plain text, unknown events dropped, approvals decided through the approval endpoint not the resume, Arabic streaming checks | Web | G2 | WEB-004,OPR-020 | eldon | done |
| WEB-027 | Owner approval screen over the DSC-009 view model (summary, price, gaps, test month, approve, ask for changes, reject), following the DSC-007 viewer pattern: tenant realm, tokens only, RTL, untrusted text rendered as plain text, port-based with fixtures; not wired to the live host until Q-544 (non-consuming step-up proof) and the Q-505 adapters are settled | Web | G2 | DSC-009,WEB-003 | eldon | todo |
| OPR-017 | Department-scoped assistants: per-department instructions, allowed tools, limits and memory scope configured in the Blueprint (contract change recorded as a short ADR per AGENTS.md), acting only with the user's own role and scope | Operate | G2 | OPR-004,OPR-011 | eldon | done |
| OPR-018 | Domain error codes in the Tool API contract (insufficient stock, closed period, duplicate tax id, missing field, stale approval) with parameter slots and bilingual messages, replacing the single engine_error; the gateway mapping is PLT-024 | Operate | G2 | OPR-003 | eldon | done |
| OPR-019 | Manifest-declared entity risk class, Blueprint transition kind and Tool API field amendments (ADR-0037, contracts 0.2.0 / 0.3.0); Tier 3 | Operate | G2 | OPR-003 | eldon | done |
| OPR-020 | Agent stream endpoint in services/operate per ADR-0044: POST RunAgentInput plus SSE with a pinned ag-ui-protocol, per-tenant session auth (ADR-0007), allow-listed events and Custom names, client state untrusted, interrupts display Tool API pending approvals only, error firewall to bilingual codes before RunError, audit and metering to the Event stream, engine-marker test | Operate | G2 | OPR-010,OPR-004,PLT-005 | eldon | done |
| ERP-025 | Print and PDF output beyond tax invoices: delivery notes, statements, purchase orders, receipts and others, bilingual and tenant-branded, compliance layout locked where required | Runtime | G2 | ERP-016 | partner | todo |
| ERP-026 | Durable adapter state on the tenant database: a short ADR on where idempotency keys, plans, journal and audit records live, then a MariaDB-backed store beside the tenant data; production refuses an in-memory store; restart and restore tests | Runtime | G1 | ERP-012 | partner | done |
| ERP-027 | Fix false MODIFY COLUMN drift on decimal(21,9) columns in the DDL plan gate (Phase 0 finding) so customer-added fields on Customer, Sales Order, Sales Invoice and Item can apply | Runtime | G1 | ERP-021,BPL-007 | partner | done |
| ERP-028 | Wire component enable/configure/disable into the real runtime with fail-closed unsupported operations, permission-preserving trading pack calls, fixture ID migration, CI coverage, tenant-scoped keyed upserts for create_* operations, durable operation identities and journal/reconciliation with interruption/retry/recovery tests (ADR-0028), plus native activation tests; ERP-011 alone does not activate tenants | Runtime | G2 | ERP-011,ERP-012 | partner | todo |
| ERP-029 | Reconciliation of engine action outcomes (applied, failed, unknown) before OPR-004/OPR-007 enable a live handler | Runtime | G2 | ERP-023 | partner | todo |
| ERP-031 | Run the ERP-014 and ERP-015 live valuation layers in real-bench CI (runner sets tenant_id on its site; REQUIRE flag so they cannot skip); add a live back-dated issue and transfer, and fail when a repost reports `Skipped` | Runtime | G2 | ERP-015 | partner | done |
| ERP-032 | Audited closing entry for stuck or conflicting action outcomes (Q-558 (d), agreed by both founders on PR #266): an authorised person closes one with a reason in a tamper-evident, HMAC-chained entry; nothing closes automatically | Runtime | G2 | ERP-029 | partner | todo |
| ERP-033 | Align the action-policy enforcer with Q-563 (GOV-064): `action_policy_enforcer.py` still excludes the submitter and agent owner unconditionally; allow a sole owner to approve their own agent's R1 to R3 drafts only when flagged, with step-up and a periodic review report, never R4 and never when a second eligible person exists; regression tests for allowed and denied cases (TC-22, TC-23); until then the stricter deny stays | Runtime | G2 | ERP-023,GOV-064 | partner | todo |
| QA-015 | Evals and property tests for date handling (conversion, week and fiscal rules, overrides, timezones) | Quality | G2 | CMP-022,QA-001 | eldon | done |
| QA-016 | Engine-invisibility crawl test on staging: pages, API responses, headers, cookies, bundles contain no engine markers (ADR-0016) | Quality | G1 | PLT-001 | partner | doing |
| QA-017 | Smoke check that a preview URL loads and shows no engine markers (ADR-0016, ADR-0018) | Quality | G1 | INF-013 | eldon | todo |
| GTM-017 | Egypt go-to-market assessment (phase-1 market; depends on verified regulations) | GTM | G2 | CMP-027 | eldon | done |
| GTM-018 | Attach primary sources to co-founder research figures (ERP failure rate, go-live timelines, 90 pct and 75 pct targets, Egypt/KSA/UAE/Qatar compliance leads) before any external use | Go-to-market | G1 | GTM-001 | partner | done |
| CMP-030 | Qatar market research: tax, e-invoicing, data protection and hosting, payroll, accounting standard, calendars, entity (all UNVERIFIED; docs/compliance/country-matrix.md section Qatar) | Compliance | G1 | CMP-001 | eldon | done |
| CMP-031 | Qatar country pack | Compliance | G2 | CMP-030,CMP-021 | partner | done |
| GTM-019 | Qatar leads: discovery calls with the two leads, niche fit, which template they need, what a first Qatar pilot requires | GTM | G1 | GTM-001 | eldon | todo |
| GOV-031 | Four phase-1 markets, no fixed launch order: ADR-0024, rules, docs, code defaults for QA, partner notified | Governance | G0 | GOV-029 | eldon | done |

| BPL-025 | Engine adapter contract (contracts/engine-adapter.md), in-memory fake adapter and conformance tests, so the compiler and the real engine are built independently | Blueprint | G0 | BPL-002 | eldon | done |
| BPL-026 | Compiled-artifact contract (contracts/compiled-artifact.schema.json) with sample artifacts, so apply and rollback are built against fixtures | Blueprint | G0 | BPL-002 | eldon | done |
| BPL-027 | Integration: compile the trading fixture and apply it through the real engine adapter | Blueprint | G1 | BPL-004,BPL-007,ERP-012 | partner | doing |
| SEC-018 | Brand asset upload security rules (spec): allowed types, size limits, SVG sanitiser requirements, scan policy, storage isolation; enforced by SEC-006 | Security | G1 | SEC-001 | eldon | done |
| GOV-032 | Independent founder lanes: every open row owned, no cross-founder dependency inside a gate, interface rows, plan check in CI (ADR-0025) | Governance | G0 | GOV-031 | eldon | done |
| GOV-033 | Adopt agent working principles (think before coding, simplicity, surgical changes, goal-driven execution) from the Karpathy guidelines as reference, restated in our own words (agents/working-principles.md) and linked from AGENTS.md, CLAUDE.md, GEMINI.md and RULES.md | Governance | G0 | GOV-003 | eldon | done |
| GOV-034 | Agent team protocol and 30 role contracts from the founder-supplied prompt guide (agents/team-protocol.md, agents/roles.md): start small, task graph, execution loop, evaluation, self-improvement through measured PRs, safety | Governance | G0 | GOV-011 | eldon | done |
| GOV-035 | Phase exit rule and tool: every phase or gate closes only after a recorded exit run (RULES 48, GATES.md, scripts/phase_exit_check.py, docs/specs/phase-exit-criteria.json, CI script tests) | Governance | G0 | GOV-024 | eldon | done |
| GOV-036 | Phased delivery document with lanes (docs/architecture/phased-delivery-and-lanes.md), proposed ADR-0026 to ADR-0029, new plan rows and the phase exit criteria rows | Governance | G0 | GOV-035 | eldon | done |
| GOV-037 | After both founders approve ADR-0026, edit GATES.md: Saudi sandbox as a Saudi release criterion, market-conditional compliance, G1 apply wording per ADR-0028, optional simulation, per-market G3 line, and split the Arabic invoice print (ERP-007) from the ZATCA Phase 1 dependency | Governance | G0 | GOV-036 | eldon | done |
| GOV-038 | Agent-team benchmark: baseline tasks, cost, latency and regression log used to judge prompt and role improvements | Governance | G1 | GOV-034 | eldon | done |
| GOV-039 | Market-pack track plan: owner and capacity per active pack, what "right away" means per market, country release checklist adopted | Governance | G1 | GOV-036 | eldon | done |
| GOV-040 | Record the founders' answers to Q-17 to Q-19: rigid-zone authorship (ADR-0031) and approval as a recorded review (ADR-0032) | Governance | G0 | GOV-008 | partner | done |
| GOV-043 | Risk-tiered review and fewer rounds (ADR-0035, Proposed): docs-only, ordinary and rigid-zone tiers, block only on defects, two rounds, larger PRs, no logs for docs-only PRs, generated STATUS; needs both founders' agreement | Governance | G0 | GOV-034 | eldon | done |
| GOV-044 | Standing permission for coding agents to commit, push their feature branch and open PRs (founders' agreement, AGENTS.md and CLAUDE.md); main, force-push and merges stay restricted | Governance | G0 | GOV-034 | eldon | done |
| GOV-045 | Both founders' agents work and merge on their own under ADR-0035 tiers: next ready row, fix real defects, merge Tier 1 on green CI and Tier 2 after the other side has reviewed | Governance | G0 | GOV-034 | eldon | done |
| GOV-046 | Plan hygiene after the review revamp: close rows whose PRs merged | Governance | G0 | GOV-045 | eldon | done |
| GOV-047 | Stop committing docs/STATUS.md (it conflicted on almost every merge): print it with scripts/build_status.py, show it in the CI run summary, drop the freshness checks (ADR-0035 follow-up) | Governance | G0 | GOV-046 | eldon | done |
| GOV-048 | Accept ADR-0035 (risk-tiered review) | Governance | G0 | GOV-047 | eldon | done |
| GOV-049 | CI cost control for a private repo on a free plan: four cheap required checks, one Python test job, web and audit workflows that run only when relevant, cancel superseded runs | Governance | G0 | GOV-006 | eldon | done |
| GOV-050 | Clarify AGENTS.md: application code is allowed for any plan row at any gate; the current gate decides only what counts as passed | Governance | G0 | GOV-006 | eldon | done |
| GOV-042 | Efficient review workflow for authors, the partner and agents: detailed in agents/team-protocol.md section 14, linked from AGENTS.md and CLAUDE.md; no change to gates, lanes, security or rigid-zone review or the phase exit check | Governance | G0 | GOV-034 | eldon | done |
| GOV-051 | AG-UI as the agent-to-screen transport, not an authority (ADR-0044, Proposed): transport only, interrupts never approve, static typed payloads to certified components, Event stream stays the durable log, error firewall, pinned SDKs with a fallback, SSE first, tenant session auth | Governance | G0 | WEB-022 | eldon | done |
| BPL-028 | Golden path specification (docs/specs/golden-path-trading-sale.md): one company, one item, one warehouse, one sale and invoice; roles, opening state, expected postings, stock effect, permissions, failure and duplicate cases; checked independently by the other founder with a different model; accountant review before Phase 2 | Blueprint | G0 | GOV-036 | eldon | doing |
| BPL-029 | Blueprint-to-engine mapping spec for customer, item price, sales order and invoice (versioned contract plus fixtures); interface row for ERP-021 and ERP-022 | Blueprint | G0 | BPL-028,BPL-026 | eldon | done |
| BPL-030 | Phase 1B builder reproduction: the builder reproduces the golden Blueprint over repeated runs; one guarded change with a diff and tested recovery; setup time, corrections and AI cost measured | Blueprint | G2 | BPL-029,ERP-022 | eldon | todo |
| SEC-022 | Namespace adapter roles and workflow states and refuse any case-insensitive collision with built-in or existing ones in role.upsert and sync_members (Blueprint role `auditor` resolves to the built-in Auditor, `approved` to Approved, `administrator` and `all` would map to built-ins: privilege escalation against the mapping-contract rule); tighten test_04b to assert namespaced mappings, not raw IDs, and to fail only on the collision; needs an ADR and a security review by a different model; the test_04b expectedFailure tripwire flips when fixed; BPL-027 stays doing until this is done | Security | G1 | BPL-004,BPL-007,ERP-012 | partner | done |
| BPL-031 | Fix entity.add on an existing doctype, which applies no fields, and the fixture producing 12 duplicate doctypes; test_05 must derive expected doctypes independently of the adapter's mapper so it can catch duplicates, and fail only on the gap; the test_05 expectedFailure tripwire flips when fixed; BPL-027 stays doing until this is done | Blueprint | G1 | BPL-004,BPL-007,ERP-012 | partner | done |
| BPL-032 | Fix role.upsert on the real engine: of 161 mapped action grants, 160 are missing, one matches only through a built-in role, and role.upsert wrote 0, so Blueprint permissions are not enforced; hidden and read-only field permissions are also not applied; tighten test_06 so it fails only on this gap; the test_06 expectedFailure tripwire flips when fixed; BPL-027 stays doing until this is done | Blueprint | G1 | BPL-004,BPL-007,ERP-012 | partner | todo |
| BPL-033 | Real-adapter hardening follow-ups from the PR #150 cross-model reviews: state-persistence errors swallowed and journal written before a step takes effect (`adapter/engine.py`); kind-aware branch and department handling, readiness check before execute, warehouse retry and disable coverage (`adapter/frappe_backend.py`); broader live read-back and caller-permission checks on the bench; `stock_on_hand` binding and `attachment` support; re-run the live bench on the current head (the last run predates the `~` path edits); BPL-027 stays doing until this is done; also, from the BPL-046 bench runs (#381): the rollback after a refused step ends `recovery_required` at stage `compensate` although nothing was written, and a Link field whose target document type does not exist yet must refuse with a stable code before any write (Q-691); BPL-046 was dropped from Depends on the partner's decision (2026-11-27) because BPL-046 now needs these fixes to pass; and (#391 review) the real adapter creates nothing for relations declared inline on `entity.add` (`adapter/frappe_backend.py` reads only `fields`; only `relation.add` makes a Link): materialise them or refuse them, agreed with BPL-051's edge rule | Blueprint | G1 | BPL-004,BPL-007,ERP-012 | partner | doing |
| BPL-036 | Record compiler, token-resolver and Studio design confirmations from open questions in one ADR (ADR-0057) | Blueprint | G1 | - | eldon | done |
| BPL-037 | Contract patch: compiled-artifact step uniqueness exempts settings.set keyed on params.property (Q-51); engine-adapter.md 9.3 lists labelOverrides (Q-52) | Blueprint | G1 | BPL-036 | eldon | done |
| BPL-038 | Validator rule 10 (BP-BRAND-001/002) calls the token resolver's OKLCH derive (Q-64) | Blueprint | G1 | BPL-036 | eldon | done |
| BPL-035 | Golden-path engine mapping gaps: complete unmapped list, engine authority for computed fields (outstanding amount), bench checks for discount handling; closes only after the completeness and computed-authority tests run over every example and engine-mapping.md states both rules | Blueprint | G1 | BPL-029 | eldon | doing |
| BPL-034 | Purchasing and price-list engine mapping (Supplier, Price List, Purchase Order, Purchase Receipt, Purchase Invoice) in contracts/engine-mapping, with fixtures and tests; unblocks the SEC-022 allowlist and BPL-027 test_03 | Blueprint | G1 | BPL-029 | eldon | done |
| ERP-021 | Phase 0 engine proof suite on a pinned bench: two-tenant isolation, one reconciled transaction, denied operation on failure, interrupted guarded change with recovery, duplicate-effect prevention, one minimal real adapter integration | Runtime | G1 | ERP-001,BPL-029 | partner | done |
| ERP-022 | Phase 1A manual golden system on the real bench: hand-timed, ledger and stock independently checked, Arabic document output and role views reviewed | Runtime | G1 | ERP-021,BPL-028 | partner | todo |
| ERP-023 | Action-policy enforcement in the engine: approval binding and policy evaluation fail closed, tested against the SEC-019 table | Runtime | G2 | ERP-021,SEC-019 | partner | done |
| ERP-024 | Move the bench database off end-of-life MariaDB 10.6: pick the target version (Q-25), build the bench on it, run the bench tests and the ERP-021 suite if it exists by then, record the result | Runtime | G1 | ERP-001 | partner | done |
| QA-018 | Automatic acceptance test per configured tenant: scripted transactions in, expected ledger postings out | Quality | G1 | BPL-028 | eldon | todo |
| QA-019 | Scoped-chat leak canaries: planted values in out-of-scope records and adversarial prompts per role, including reports and aggregates | Quality | G2 | OPR-004,SEC-019 | eldon | todo |
| QA-020 | Optional experiment: bounded-decision model for intent routing compared with a small general model and rules on synthetic Arabic and English cases; not a dependency, synthetic data only | Quality | G2 | QA-001 | eldon | done |
| SEC-019 | Action-policy table spec (ADR-0027): roles, separation of duties, approval binding, behaviour on cancellation, failure and emergency access, enforcement when the model or gateway fails | Security | G1 | SEC-001 | eldon | done |
| SEC-020 | Agent least-privilege role spec: grant, scope, tools, expiry, revocation, owner change, audit identity, cost cap, kill switch | Security | G1 | SEC-019 | eldon | done |
| LEG-019 | Real-data entry checklist and live-posting checklist per market, and the manual accountant sign-off route for the pilot | Legal | G2 | CMP-001 | eldon | todo |
| LEG-020 | Legal checklist rows, each with an owner and the evidence the G1 exit log must link, for the ADR-0074 rules that cannot be automated: 3 (no copy leaves our control), 4 (provider and contractor terms), 6 (own templates), 10 (licence re-check at each engine bump), 11 (trademark), 12 (patent non-aggression), 13 (one operating entity) | Legal | G1 | - | eldon | todo |
| LEG-021 | Decide the licence of our in-process engine apps (ADR-0074 rule 8; recommendation GPL-3.0-compatible and thin, rule 9) and add the approved values to the licence register | Legal | G1 | - | eldon | todo |
| QA-026 | CI check (ADR-0074 rule 2): every shipped web bundle and our mobile or desktop bundles contain no `frappe`, `erpnext`, `hrms` or `webshop` package or file and no GPL or AGPL licence; enforced means a required check with a planted-violation test (ADR-0074 decision 3) | Quality | G1 | - | eldon | todo |
| QA-027 | Licence scanner in `scripts/` (ADR-0074 rule 7): the blocklist (AGPL, unknown or NOASSERTION) plus the licence-register allowlist over the pip and npm lockfiles of our services and web apps, run in CI on every PR with a planted-violation test; QA-031 (PR #435) delivers the allow-list part (declared Python dependencies, the npm inventory reconciled against the lockfile, register-backed exceptions); this row stays open until the rest of rule 7 is also checked: a register row per package and a resolved Python inventory (transitive dependencies and image installs) | Quality | G1 | - | eldon | todo |
| QA-028 | Engine image build licence gate (ADR-0074 rule 7): fail on an installed app (`bench list-apps` or `apps.txt`), pip package or image layer with a blocklisted licence or no licence-register row; GPL allowed only where the register says (ERPNext, HRMS, Webshop; MariaDB GPL-2.0 as a separate program) | Quality | G1 | - | partner | todo |
| QA-029 | CI check (ADR-0074 rule 8): every `hooks.py` under `apps/engine/` and `components/` has an `app_license` from the licence register's approved list, never "TBD", with the current values set accordingly | Quality | G1 | - | partner | todo |
| QA-030 | Export allowlist (ADR-0074 rule 5): customer exports only in our formats (CSV, JSON, XLSX, PDF of our templates); site backups, engine database dumps, bench folders and app code are refused for customer requests. Until an export service exists, a check asserts that no customer route serves them (ADR-0074 decision 3c) | Quality | G1 | - | eldon | todo |
| CMP-032 | Market-pack release checklist template: legal and accounting scope, e-invoicing, data processing, evidence, accountant review, operational controls | Compliance | G1 | CMP-001 | partner | todo |
| CMP-033 | Decision and ADR: wrap, fork (with PROVENANCE) or rebuild the ERPGulf ZATCA app for Phase 2, using docs/compliance/zatca-erpgulf-evaluation.md (stub tests, non-transactional hash-chain writes, desk coupling); sets the constraints for CMP-004: one chain per invoicing unit, rejected invoices stay in the chain, outbox for clearance and the 24-hour reporting window, rigid-zone Tier 3 review | Compliance | G1 | CMP-002 | partner | done |
| CMP-034 | Country pack loader go-live gate: outside sandbox, refuse packs below certified or with unverified evidence (review of PR #255) | Compliance | G2 | CMP-021 | partner | done |
| CMP-035 | Country pack certification rule (Q-560, agreed by both founders on PR #264): secondary evidence counts only with an accountant sign-off, certification needs a named accountant plus one founder, and pack status must match the manifest level and name a reviewer | Compliance | G2 | CMP-034 | partner | done |
| CMP-036 | Country pack production loader follow-up to CMP-035 (Eldon's answers on #282, 2026-11-23, given for both founders): a PLATFORM-DEFAULT fact may back a locked path only if the path is on a named per-market list of product-choice paths (component ids, e-invoicing mode, rounding where the law is silent; never through an ancestor such as `tax`); production refuses a pack with any open `goLiveBlockers` or `pendingRefs` or an UNVERIFIED `factsOutsideSchema` entry on a locked path; record blocker resolution (status, who, when); plus the Lows from Eldon's review of #282. Must be done before any pack is certified for a customer | Compliance | G2 | CMP-035 | partner | done |
| CMP-037 | Official sources and machine-readable rule inventory per market, plus a law-change watch proposal (input to CMP-020, CMP-036, Q-601) | Compliance | G2 | - | eldon | done |
| CMP-038 | Staff pack publishing workflow (control-plane plus a staff web screen): turn a law change into a draft country pack version with its evidence, show the diff, require two people to sign off (a named accountant plus a founder, never the same person, MFA), publish the version, and schedule tenant upgrades; an urgent-change path keeps the same two-person rule but allows a short-notice publish with a mandatory follow-up review; every step audited; no per-tenant edits of locked values. Consumes the CMP-037 research and the CMP-020 watcher's flags when they exist | Compliance | G3 | - | eldon | doing |
| CMP-039 | Country pack loader reads published pack versions from the versioned pack store, not only the repo: verify the publish record and both sign-offs, pin versions per tenant, run the go-live gate, refuse unsigned or altered versions (fail closed); interface agreed with CMP-038 by contract or ADR | Compliance | G3 | - | partner | done |
| OPR-016 | First pilot agent (optional, draft-only), chosen with the lead; role, tools, caps and kill switch per SEC-020 | Operate | G2 | SEC-020,OPR-001 | eldon | todo |
| PLT-025 | Gateway token metering from the start: count tokens and cost per tenant and per call in services/gateway, so builder session cost is measured | Platform | G1 | - | partner | done |
| PLT-026 | Model-call interface contract in contracts/ (tier and purpose, budget reservation, refusal codes, metering event) plus a fake port, so Eldon rows build against it while the partner builds the gateway (Q-127, option A) | Platform | G2 | - | eldon | done |
| GOV-041 | Contracts check script: every contract schema valid, examples validate, refs resolve; CI job | Governance | G0 | GOV-032 | eldon | done |
| GOV-052 | Plan status hygiene: mark rows done whose work has merged (PLT-005, QA-008, WEB-017, OPR-019) | Governance | G0 | GOV-006 | eldon | done |
| GOV-053 | Runbook: shipping plan rows with parallel subagents (worktrees, tiers, reviews, collisions) | Governance | G0 | GOV-006 | eldon | done |
| GOV-054 | Partner sign-off batch on Proposed ADRs (accept ADR-0026 INDEX sync, 0028, 0034, 0036, 0037 with follow-ups; hold ADR-0027, 0029, 0030, 0043, 0044 with Q-293 to Q-301; deduplicate ADR-0043 in INDEX.md) | Governance | G0 | GOV-036 | partner | done |
| GOV-055 | ADR-0034 enforcement: CI check that component owner.github is not in reviewedBy, and engine/apply eligibility check or compiled-artifact certification binding (Q-297) | Governance | G1 | GOV-054 | partner | todo |
| GOV-056 | Live session log for account and provider handover: create the log at session start, record every delegated task and result as it happens, push after each task (RULES 51) | Governance | G0 | GOV-024 | eldon | done |
| GOV-057 | Wording follow-ups from the GOV-054 review: ADR-0028 shown Accepted in the adapter README, contracts list only ERP-026 as open | Governance | G0 | GOV-054 | eldon | done |
| GOV-058 | Gateway lane decision (Q-127): PLT-009, PLT-010, PLT-011, PLT-021 move to the partner; Eldon rows depend on the PLT-026 contract instead | Governance | G0 | - | eldon | done |
| GOV-059 | Triage docs/open-questions.md: close questions answered by merged ADRs, contracts or code (with evidence), flag partner-owned ones, list the founder decisions per gate | Governance | G0 | - | eldon | done |
| GOV-060 | Design-confirmation batch 2: settle open questions answered by code (ADR-0058) | Governance | G1 | - | eldon | done |
| BPL-039 | Incremental compile: base-to-target artifact with an embedded inverse; Studio uses it to show a real rollback (Q-61, Q-76, ADR-0058); split when picked | Blueprint | G1 | BPL-004 | eldon | doing |
| SEC-023 | Name contact-detail changes (email, phone, notify-to, webhook) in the R4 row of docs/security/action-policy-table.md and in prompt-injection-defence.md 5.1, matching the Tool API (Q-139, ADR-0058) | Security | G2 | GOV-060 | eldon | doing |
| WEB-028 | Self-host Cairo and Readex Pro (subset WOFF2 with OFL text and PROVENANCE.md, @font-face, font-display swap) in web/app, and remove the Studio's runtime Google Fonts link and CSP allowance (Q-119, ADR-0058) | Web | G1 | BRD-011 | eldon | todo |
| WEB-038 | Marketing site information architecture: page map, mega menu, footer, URL scheme, templates and content rules (docs/product/website-information-architecture.md), with the competitor benchmark and keyword and AI-search research in docs/research/ | Web | G2 | - | eldon | done |
| WEB-039 | Port the partner's site design (PR #416) into web/marketing: tokens only, Cairo and Readex Pro, section and motion primitives with reduced motion, header with mega menu, footer, message namespaces with an en/ar parity test, SEO plumbing (metadata, hreflang, sitemaps, noindex until launch, breadcrumbs, Organization data); Vercel preview only | Web | G2 | WEB-038 | eldon | doing |
| WEB-040 | Marketing product pages (platform, how it works, Sesh) and the module template, then the 19 module pages in EN and AR, per website-information-architecture.md | Web | G2 | WEB-039 | eldon | doing |
| WEB-041 | Marketing solution pages (industries, roles), the accountants page and the four country pages, with sourced and dated regulatory facts only | Web | G2 | WEB-039 | eldon | doing |
| WEB-042 | Marketing compare pages, guides hub and first guides, glossary seed, /facts, trust centre, company and legal pages (legal drafts need counsel) | Web | G2 | WEB-039 | eldon | todo |
| WEB-043 | Marketing tools (VAT, end of service, zakat estimate, e-invoicing readiness; computed by code, accountant sign-off) and the integrations directory | Web | G2 | WEB-039 | eldon | todo |
| WEB-044 | Marketing site indexing at launch: when seshna.com is connected to web/marketing, review and switch on indexing (SITE_PUBLIC true, robots.txt allows search crawlers, sitemaps submitted, canonicals on seshna.com, hreflang checked); until then every page stays noindex (Eldon's rule, website-information-architecture.md) | Web | G2 | WEB-039 | eldon | todo |
| GOV-061 | Record founder answers given in chat (16 questions: Q-560, Q-70, Q-312, Q-23, Q-25, Q-29, Q-123, Q-43, Q-42, Q-41, Q-128, Q-294, Q-296, Q-291, Q-292, Q-293) and accept ADR-0027 with the three Q-294 checks | Governance | G1 | - | eldon | done |
| GOV-062 | Supersede ADR-0034's sandbox rule so draft country packs may run in sandbox (Eldon's Q-560 answer) | Governance | G1 | GOV-061 | eldon | done |
| GOV-063 | Apply Eldon's Q-292 and Q-293 answers: ADR superseding ADR-0007 item 9 (regional role store), align the phase table, GOV-039 wording and `phase-exit-criteria.json` with readiness order | Governance | G1 | GOV-061 | eldon | done |
| GOV-064 | Apply Eldon's Q-41, Q-42, Q-43 answers to `docs/security/action-policy-table.md` (drop "until Q-41 is decided", "proposal", "Proposed defaults"; record that R4 rows have no self-approval, so onboarding needs a second eligible person to cancel posted invoices or change roles); update RULES 21 to 23 wording to ADR-0027 (ADR-0027 Consequences); make `tokens.proposed.*` the active token set (Q-70) | Governance | G1 | GOV-061 | eldon | done |
| GOV-066 | Security review of Proposed ADR-0060 (who writes the store, syncVersion integrity, per-tenant keying, deny on outage) with a different model, then mark it Accepted (RULES 42, ADR-0035 Tier 3) | Governance | G1 | GOV-063 | eldon | done |
| SEC-024 | Regional role-assignment store: design ADR (schema, writers, per-tenant keying, syncVersion binding, revocation, audit, deletion) and its security review before any implementation (ADR-0060 item 15; ERP-008 and PLT-003 consume it) | Security | G1 | GOV-066 | eldon | todo |
| GOV-067 | Rule 52: candidate names and their screening stay out of the public repo until domains and handles are reserved and counsel clears the name (Eldon's answer on #292, given for both founders) | Governance | G1 | - | eldon | done |
| GOV-068 | Set up the shared private place for name and brand screening (rule 52): pick it (for example a private repo in the new organisation after GOV-002), confirm both founders can read it, and record its name (not its contents) in ONBOARDING | Governance | G1 | - | eldon | todo |
| GOV-069 | Adopt the final product name Seshna (domain seshna.com) and the Nuqta S mark with Cairo headings, decided by both founders 2026-11-23: ADR-0066 supersedes ADR-0001's working-name rule; update AGENTS.md, CLAUDE.md, GEMINI.md, RULES, START-HERE, README and ONBOARDING; record the open trademark and domain risks | Governance | G0 | - | eldon | done |
| GOV-070 | Rename Orrery to Seshna across Eldon-lane and shared code and docs (not session logs or accepted ADRs, which stay as written); list partner-lane files for GOV-071 | Governance | G0 | - | eldon | done |
| GOV-071 | Rename Orrery to Seshna in partner-lane files (apps/engine, infra, components, services/gateway, services/provisioning) | Governance | G0 | - | partner | done |
| GOV-065 | Tool API ADR: change `contracts/tool-api.md` section 4 step 2 to load the caller's roles from the regional assignment store (ADR-0060, ADR-0007 item 9), after ADR-0060 is Accepted | Governance | G1 | GOV-066 | eldon | todo |
| GOV-072 | Plan status hygiene: close Eldon rows whose PRs merged | Governance | G1 | - | eldon | done |
| GOV-073 | Agent routing trial: advisor checkpoints (before a plan, on a repeated error, before done), a default tier per subagent role in `agents/routing.md`, and the partner's Claude Code models in `agents/model-registry.md`; measured against a baseline (GOV-038) before it becomes a rule | Governance | G0 | - | partner | doing |
| GOV-074 | Open-question triage: mark settled Eldon questions resolved with evidence; engineering answers and founder decisions follow (Eldon, 2026-11-26) | Governance | G0 | - | eldon | doing |
| GOV-082 | Record founder acceptance of ADR-0038 (secrets), ADR-0039 (roles and permissions), ADR-0040 (tenant provisioning) and ADR-0042 (ZATCA Phase 2): Eldon accepted 2026-12-02; partner acceptance on the PR | Governance | G0 | - | eldon | doing |
| INF-015 | Redis authentication (requirepass or per-bench ACLs) for redis-cache and redis-queue/redis_socketio plus network isolation from discovery/connector workloads (T18); addresses SEC-004 confirmed leak R-033 (stops unauthenticated network pivots; shared-process residual risk remains) | Infrastructure | G1 | ERP-001 | partner | done |
| SEC-021 | Remediate SEC-004 confirmed RQ Job prefix-matching leak (job_id.startswith(site) without :: separator, R-032) via exact site:: filter override/upstream report, gateway route blocking (PLT-024), canonical hostname validation (PLT-003: lowercase, Punycode/IDN, no trailing dot, no prefix-collision rule as defence in depth only), and combined live isolation run with headless guard (ERP-020); remove expectedFailure markers once green | Security | G1 | SEC-004,ERP-020 | partner | todo |
| ERP-034 | ERP-033 follow-up: deliver the read-only `self_approved_report` to the owner on a schedule (the periodic review Q-563 requires), and give the report indexed tenant and time columns so it stops decoding the whole journal before filtering (3.05 s for 100,000 rows in the #306 re-review) | Runtime | G2 | ERP-033 | partner | todo |
| SEC-025 | Server-side `tenant_role_holders` resolver for the ERP-033 sole-owner exception (production refuses self-approval until it exists): ADR and a security review by a different model or founder before any build; resolves the eligible approvers per tenant from the regional role-assignment store with a per-request read and no cache (ADR-0060 items 9 and 10), takes the tenant from the verified token, counts suspended or away members and pending invitations that carry an approving role as holders, fails closed on any error | Security | G2 | ERP-033,SEC-024 | partner | todo |
| BPL-040 | ADR and security review (Q-603, partner's answer): pass the DDL-gate approval (tenant, change, approver, expiry) through to the engine backend so the guarded field path adds a unique or index constraint on a built-in engine type on one audited code path; no build before the ADR is Accepted and reviewed, and until then such fields stay refused | Blueprint | G1 | BPL-031 | partner | doing |
| BPL-041 | BPL-031 follow-ups: move the execute-time refusals (`subject_missing`, `protected_subject`, `unique_or_index`) into `check_ready` so a plan is refused before any step runs, and run the bench `test_05` in real-bench CI with a REQUIRE flag so it cannot skip | Blueprint | G1 | BPL-031 | partner | done |
| BPL-042 | BPL-033 review Lows from Eldon's #301 review: pass through only backend error codes (`engine.py` execute path), fail closed when a backend has no `check_ready`, runbook note on the journal crash window, a locked-site test, no DDL on the read path (`frappe_backend.py`), and a real-bench run of the BPL-033 changes | Blueprint | G1 | BPL-033 | partner | todo |
| CMP-040 | CMP-023 optional review follow-ups from Eldon's #283 and #303 reviews: the `hijridate` pin check also covers the other two pins, a label-sort test (N1), and one shared planted-constant test helper (N2) | Compliance | G2 | CMP-023 | partner | done |
| CMP-047 | Own the pin-side fields of the country pack store contract in the control-plane: `minIndexSeq`, the repo pin, the tenant cohort on the registry row and the `check_upgrade` caller, under the tenant version pin row (Q-677); the loader reads them, never writes them (contract assumption 13, #344 re-review L3) | Compliance | G3 | CMP-038 | eldon | todo |
| BPL-043 | Refuse `unique` and `indexed` fields on an unmapped `entity.add` and in `_ensure_doctype_exists`, with or without a gate approval, at execute and in `check_ready`: today a gated unmapped `entity.add` inserts a custom type whose fields carry `unique` and `search_index` outside the DDL gate (found in the #309 reviews; Q-603 keeps such fields refused until ADR-0068 is Accepted) | Blueprint | G1 | BPL-031 | partner | done |
| CE-SEC-008 | Change engine: durability defects in today's guarded deploy path, found in the #309 reviews: deployment ids from a per-process counter that restarts at 1, a Stage 3 intent upsert that can overwrite an older row, idempotency and recovery lookups that return none on a database error, a lock-timeout setter that swallows errors, and the baseline and statements held only in instance memory; fail closed and keep evidence durable | Security | G1 | - | partner | done |
| BPL-044 | Execute snapshots read only Custom Field metadata, so a field of an adapter-made type (stored as DocField) returns `recovery_required` on a later step that touches it (#310 re-review N2); read both, with a regression test | Blueprint | G1 | BPL-041 | partner | done |
| BPL-045 | Contract patch and compiler: a derived reorder step (sourceOps empty, `derivedFrom` lists the add or remove ops it reconciles) so prepend, mid-list rename and multi-removal compile and roll back (Q-627, Eldon 2026-11-25) | Blueprint | G1 | - | eldon | doing |
| PLT-027 | Design the gateway live binding: durable audit spool, identity-bound audit records, request and response size caps; Proposed ADR and threat-to-test mapping, with separately owned implementation follow-ups | Platform | G2 | PLT-024 | partner | done |
| PLT-028 | Gateway local audit spool durability and recovery (ADR-0069 sections 2.1 to 2.5, 2.10, 2.11, 5.5, 7): `tenant`, `preauth` and late spools, route classes (ordinary buffered, write-through), 4 KiB record ceiling, records and `open_intents` with authenticated recovery metadata, chained writes with versioned keys, persisted reservations, tenant share including the buffer, recovery, missing-row check and failed-closed exit, against a fake `AuditStore`; tests per docs/specs/gateway-audit-spool.md §8 | Platform | G2 | PLT-027 | partner | doing |
| PLT-029 | Gateway HTTP binding skeleton with caps and time limits (ADR-0069 sections 1, 3.3, 4, 6): production listener choice with licence record, listener and app rules and listener events tested against the real listener and proxy configuration, declared methods and effects, capped upstream client and memory reservation, no live route; tests GLB-T17 to T24, T27, T36, T37, T42, T49 | Platform | G2 | PLT-027,PLT-028,PLT-032 | partner | todo |
| PLT-030 | Gateway identity-bound audit and tenant binding (ADR-0069 sections 3, 5): signature pre-check then membership verification, check order, fake `RoleResolver` with the authoritative-read rules, step-up mandatory for admin permissions, identity-owned session cookie, Origin check, subject-bound deduplication keys, redacted fields and keyed digests; tests GLB-T10 to T16, T25, T26, T28, T38, T39, T41, T43, T47 (GLB-T10 joins SEC-004) | Platform | G2 | PLT-027,PLT-028 | partner | todo |
| PLT-031 | Gateway first live route (ADR-0069 section 8): `AuditStore` connected to SEC-008 after Q-614 is agreed and its conformance suite passes, real role reads, SEC-009 limits, a deduplication provider per write route, both pre-public suites (ADR-0069 6.3), stable session id and GLB-T40, security review by a different model; gated on Q-302, Q-609, Q-613 and Q-614 | Platform | G3 | PLT-028,PLT-032,PLT-029,PLT-030,SEC-008,SEC-009,SEC-024,GOV-065,QA-016 | partner | todo |
| PLT-032 | Gateway audit forwarding and integrity conformance (ADR-0069 sections 2.6 to 2.9, 2.12, 2.13, 2.15): forwarder, checkpoint and acknowledgement protocols (no quarantine; rejected receipts deleted locally with a page; receipts required for write-through rows only; no forwarding before the start comparison passes; stop_write_through(stream, store_mismatch) called when the 4.7 check before an acknowledgement fails, before anything is acknowledged; routing by audit_class, security rows to the platform security stream only), per-instance store credential, a conformance suite that any `AuditStore` (the fake now, SEC-008 later) must pass, including that a delivered reconcile record closes its store open intent so it leaves list_open_intents (Q-676, part of the Q-614 suite), metrics and alerts; tests GLB-T04 to T07, T29, T32 to T34, T48 | Platform | G2 | PLT-028 | partner | todo |
| PLT-033 | Model gateway design follow-up: fold the 2026-11-26 founder answers into model-gateway.md and ADR-0053 (Q-671 to Q-674, Q-679, Q-680): pilot consent as an auditable tenant setting (who, when, scope) that the gateway checks, failing closed when absent; durable per-request writes for caller_mismatch, tenant_in_payload, cross-tenant and region refusals, routed to the platform security stream only; a late-reply overrun refuses only layers over their cap and never blocks the platform layer for other tenants; PD cleared only by a deterministic, Tier 3 reviewed `redact` step; design only, Tier 3 | Platform | G2 | PLT-009 | partner | todo |
| PLT-037 | Gateway usage metering for model-call contract 0.3.0 (#368 re-review): `build_ai_usage_event` (`services/gateway/metering.py`) emits `data.cache_hit` for response-cache hits with zero usage, as contract section 8 relies on, and keeps `trace` to the Contract 4 envelope fields; tests validate every emitted event with `evstream.validate_event`; after #368 merges | Platform | G2 | PLT-009 | partner | todo |
| CE-SEC-009 | Change engine: a locked recovery entry point that reads the durable baseline, plan and dispatch journal for a PREPARED or RECOVERY_REQUIRED deployment, classifies it from a fresh complete schema read, and finalizes or holds it (never re-runs DDL); needs an ADR (new API surface); found in the #322 review | Security | G1 | CE-SEC-008 | partner | done |
| CE-SEC-010 | Change engine: a dedicated deployment journal table with unique (site_id, idempotency_key) on main rows, replacing the evidence rows in the audit table, with a migration that rekeys legacy rows written under a host name, a bare site slug or any caller-chosen site id to the one canonical tenant identity (only the host name is read as an alias today); needs an ADR; found in the #322 reviews | Security | G1 | CE-SEC-008 | partner | done |
| CE-SEC-011 | Change engine adapter: slice 1 (property-setter, workflow and report engines on the single-field path's lock discipline: site-scoped idempotency lock then target lock, begin_fresh_read_view after the locks, verified release with session discard, lock timeout set before the intent; stable reason codes instead of raw exception text; the revert hold check under the target lock in the rollback engine; custom `site_map` tenants resolved by the backend's resolver) delivered by the slice 1 PR; remaining: a dedicated deployment connection for the locked reads and the deployment's own writes (Frappe's write counter misses writes such as REPLACE); the keyed MAC for the evidence digest moves to ADR-0070's follow-ups; found in the #322 reviews; slice 2: the RPC path takes the tenant identity from durable config (needs an ADR) instead of the slice 1 evidence refusal, which still lets a mapped site with no state row and no tenant-id audit row run under its host name; the slice 2 build also applies ADR-0073 3.7 steps 2 to 5 to the revert paths (`execute_rollback` workflow branch, `delete_property_setter`, `set_report_disabled`: `_require_locks_held`, then the engine-session COMMIT through `_commit_durable`, errors never swallowed) (#380 Gemini re-check, Low 2) | Security | G1 | CE-SEC-008,BPL-043 | partner | doing |
| CE-SEC-016 | Change engine revert and remaining non-DDL writes (found in the #338 review): `execute_rollback` returns stable reason codes, never raw exception text (including the SessionDiscardedError a lost lock raises mid-revert); a partial revert is held; a FAILED_CLEAN deployment cannot be reverted (today that deletes the live property setter); `delete_property_setter`, `set_report_disabled` and `set_document` get the guarded-write lock check | Security | G1 | CE-SEC-011 | partner | todo |
| ERP-035 | Move the bilingual tax invoice print format (`print_formats/bilingual_tax_invoice.py`, ERP-007) onto the document tokens: its 36 hard-coded colours and its font stacks come from `docs/brand/tokens` through `document_tokens.py` (ADR-0014), and the file joins the colour and font literal guard in `test_erp_016`; found in Eldon's #328 review | Runtime | G1 | ERP-007 | partner | done |
| CE-SEC-012 | Change engine: deployment journal tables, journal head (per-table gap-free site_seq with unique (site_id, site_seq), counts with 0 as empty, open_deployments, head_mac), triggers and keyed MAC per ADR-0070 sections 1 and 3; the head, site and deployment checks of item 1.6 in one REPEATABLE READ snapshot, LONGTEXT hashes verified on every read, and the site check on revert; store field_def, dispatch_connection_id and dispatch_db_user at prepare and refuse in _admit_ddl unless CONNECTION_ID() and CURRENT_USER() match them; journal commits on the dedicated connection; JournalKeyProvider with dev and test providers, and every journal reader and writer fails closed without a key under the production guard; switch every FrappeDeploymentAdapter writer and reader (prepare, finalize, hold, replay, revert record, evidence, inspect_step_plan, health check, phase-0 proof); refuse while the site's migration is not complete, and mark an absent or empty old table complete; add the key and the rotation drain step to the secrets inventory; per ADR-0070 revision 5: audit_id and correlation_id checked before any effect and stored under the MAC, a SecurityEventSink with the interim change_engine.security logger, dev and test key providers refused under the production guard, kid loading; the #331 Lows: verified defaults to false where evidence is read (endpoints.py:1236) and tests that kill the four mutants that survived the #331 review; an absent or empty old table is marked complete only after the CE-SEC-013 freeze step (#336 re-review); correlation_id stores the gateway audit_id, the adapter per-call id is a separate field (Q-649) | Security | G1 | CE-SEC-010,CE-SEC-011 | partner | todo |
| CE-SEC-013 | Change engine: legacy audit rows to journal migration per ADR-0070 section 2 (rekey to the canonical identity, verify CE-SEC-008 digests and stored outcomes first, intent-before-completion event order, legacy origin, duplicates by the journal collation, whole-site block on ambiguity, one transaction, source hash, re-run from blocked, dry-run report), with the section 5 migration tests on real MariaDB; old-table freeze triggers installed before the source read (table created if absent, blocked if missing), the status check against evidence (status equal to the outcome status, completed intents against the approved plan) (ADR-0070 2.3, 2.5); every migrated deployment that ran DDL is held for human review, never auto-accepted (Q-648); the copy transaction re-checks that all three freeze triggers exist (information_schema.TRIGGERS) after its snapshot opens and blocks if one is gone; old-code revert residual stated (#336 re-review) | Security | G1 | CE-SEC-012 | partner | todo |
| CE-SEC-014 | Change engine: locked recovery entry point per ADR-0070 section 4 (classification R1 to R19 in the item 4.3 order, the site check before not_found, liveness by dispatch_db_user and own-connection visibility or a dispatcher_dead attestation, the rotation drain probe attest_dispatchers of item 1.9, never DDL, attempt and outcome events, System Manager only, no route in the gateway), with the section 5 recovery tests; security events for R1, R4, R6a, R7 and R9 (ADR-0070 1.11) | Security | G1 | CE-SEC-012,CE-SEC-013 | partner | todo |
| CE-SEC-015 | Change engine: reviewed re-attestation runbook for a denied journal kid per ADR-0070 item 3.3 (verify each row under the denied kid against independent evidence, never rewrite a row; any new event kind or site-check rule it needs is designed and reviewed in that row), with tests; the runbook has a pre-flight check that the production database user can create the freeze triggers, and the site stays blocked until the grant is fixed (Eldon, #336) | Security | G1 | CE-SEC-012 | partner | todo |
| CE-SEC-018 | Change engine: non-DDL durable baselines for property-setter, workflow and report holds (Q-686, ADR-0070 Q-639) | Security | G1 | CE-SEC-011 | partner | todo |
| CE-SEC-019 | Change engine: keyed MAC on the adapter_site_binding row under ADR-0070's per-tenant key (Q-685, Q-635) | Security | G2 | CE-SEC-011,CE-SEC-012 | partner | todo |
| CE-SEC-020 | Change engine: remove the remaining runtime CREATE TABLE on the engine session and move table creation to provisioning (ADR-0073 3.8): `FrappeRuntimeBackend._ensure_state_table` (`adapter/frappe_backend.py:327`), `_ensure_audit_table` (`:351-352`, called at `:358` and `:550`) and `_record_entity_fields` (`:1094`); `check_health` (`:549-558`) fails closed when the store is missing instead of `except Exception: pass`; a static check that no CREATE TABLE runs on the engine session under `apps/engine/` outside provisioning and the CE-SEC-013 freeze step. `action_policy_store.py` and `action_outcome_reconciler.py` use their own sqlite file, not the engine session, and are out of scope (#380 Gemini re-check, Low 1) | Security | G1 | CE-SEC-011 | partner | todo |
| BPL-046 | Real-bench CI runs the BPL-027 bench class (BPL-041 slice 2): a phase in `run_real_bench_ci.py` with a fresh `BPL027_BENCH_SITE`, `jsonschema`, the `docker-compose.bpl027-test.yml` mounts and `REQUIRE_BPL027_LIVE=1`, so any skip fails; update the phase budget, job timeout and runner tests; done when every test in the class, including `test_05`, passes on the pinned bench | Blueprint | G1 | BPL-041 | partner | doing |
| BPL-048 | RPC path DocField snapshot (#379 Gemini review, Low 1): `FrappeDeploymentAdapter.take_snapshot` in `api/endpoints.py` (reached from `apply_configuration_change` through `schema_reconciler.py`) reads only Custom Field, so for a field that exists only as a DocField it returns `RECOVERY_REQUIRED` instead of `REJECTED`; read DocField the same way as BPL-044 (fail closed on ambiguity), teach `SimulatedFrappeDB` to answer `tabDocField`, with regression tests | Blueprint | G1 | BPL-044 | partner | todo |
| BPL-050 | Engine adapter support for ordered-list changes (#348 review, ADR-0072): accept `compiled-artifact` 0.2.0 derived reorder steps with the active-key check; key options by `value`, not `id` or `order` (`adapter/engine.py:325`, `:1492`, `:1536`); add `*.reorder` and `option.*` branches to `frappe_backend.py` with a final `else` that refuses an unknown step instead of reporting success; check `inverse.artifactSchema` in `_prechecks`; an ADP-C conformance case for the active-key MUST; real-bench proof of a reorder and its rollback; per the #348 re-review: add contract 0.2.0 and artifact 0.2.0 (keeping 0.1.x) only once the rest works; `_prechecks` refuses mixed contract and artifact minors and a differing `inverse.artifactSchema`; a plan-time check on every field and option reorder (apply and rollback) that `order` is exactly the active keys, each once, else `blocked`/`definition_conflict`; each forward derived reorder has an inverse one at the same pointer; key options by `value` in `_walk`, reorder, quarantine, add or restore and `order_equals` (restore keeps the former index); pass ADP-C-072 and new option cases; bench proof of reorder, re-add after quarantine and rollback | Blueprint | G1 | - | partner | todo |
| ERP-037 | ERP-016 follow-ups: a bench smoke render of the branded tax invoice, quote and purchase order, and the Lows from Eldon's #204 re-review, fixed before any hook or caller uses the branded renderers | Runtime | G2 | ERP-016 | partner | todo |
| ERP-038 | Pinned-bench run of the ERP-010 HRMS skeleton (Q-475 to Q-477); the skeleton stays sandbox-only until it passes | Runtime | G2 | ERP-010 | partner | todo |
| ERP-039 | Resolve Q-311 so provisioning and the ERP-009 event emitter accept the same tenant ids; lands before the app is installed on any tenant | Runtime | G1 | ERP-009 | partner | todo |
| INF-016 | Enable the `deploy-staging` job from INF-003 (now `if: false`): a protected `staging` environment, its secrets outside the repo, and a deploy to a synthetic-data host | Infrastructure | G1 | INF-003,INF-004 | partner | todo |
| CMP-041 | Country pack go-live gate on an in-memory bundle (ADR-0071 1.1, 1.2, 1.10), behaviour-neutral: the directory loader reads the closed file set once into a bundle of exact bytes (strict parse of every file, no symlinks or non-regular files) and the gate, certification and evidence checks run on that bundle, with no second file read and every existing message unchanged; tests CMP39-T24, T25, T45 and every existing country pack test unchanged | Compliance | G3 | CMP-036 | partner | todo |
| CMP-042 | Signed pack record verifier (ADR-0071 1.3 to 1.9, item 2 step 3 key and signature checks and steps 6 to 10), a pure function over the envelope, bundle bytes, trust files and the expected pin and index entry as inputs: strict envelope parse, JCS and digest formats, `trusted_publish_keys.<keyEnv>.json` (active, retired, revoked, deny-list, only entries of the deployment key environment, `store_path_not_live` with no production key or no `AssertionVerifier`, a fake verifier port for tests) and `trusted_signers.json` beside the loader (founders and the per-market accountant roster), fail closed on unreadable trust data, exact-bytes content digest, predecessor and `supersedes` checks, sign-off and MFA checks against `evidence.json` and the signer file, stable reason codes in a new `PackStoreRefusal` class; shared test vectors with a throwaway dev key for CMP-038 to build against; tests CMP39-T02 to T12, T18 to T23, T26, T38 to T40, T42, T43, T47 | Compliance | G3 | CMP-041 | partner | todo |
| CMP-043 | Pack store read path (ADR-0071 1.6, item 2 steps 2, 3 index content rules and chain walk, 4 and 5, item 6), in the index format of contracts/country-pack-store.md (0.3.0, PR #362): `PackStore` (with `index(country, seq)`) and `VerifiedState` ports with in-memory fakes, signed country index with unique versions, the `predecessorDigest` chain walk from the high-water index to the latest (`index_chain_broken`, active key for every walked index), freshness floor max(high-water mark, `indexSeqAtPin`, `minIndexSeq`) with the high-water index digest (`index_equivocation`), floor and withdrawals, compare-and-set state, production seed (no trust on first use, staff operator with step-up only, `seed_refused`, never automatic in production), verified cache of the pinned version on transport failure only, aged from `lastVerifiedAt`, at most 7 days (configuration may only shorten it) then refuse and alert, key rotation order (`key_retired`), state failure refusals; tests CMP39-T13, T14, T27, T28, T33 to T35, T37, T41, T46, T51; until CMP-045 verifies change records, the store path is refused outside sandbox (fail closed; Eldon's #344 re-review Low) | Compliance | G3 | CMP-042 | partner | todo |
| CMP-044 | Tenant entry and pin-change check (ADR-0071 1.10, item 2 steps 1 and 11, items 3 to 5): `resolve_tenant_country_pack` with site class, store or repo pin (contract pin format), `minIndexSeq` and the registry row's cohort through a `PinSource` port (fake), site class guard against a non-production deployment, deployment guard on the directory functions with `dev` set in the test packages, `resolve_tenant_calendar_settings` in `company_calendar/settings.py` with an import allowlist, `check_upgrade` for upgrade and republish (with `accountant_boundary` approval), rollback (`founder_rollback`: one founder, step-up, written reason, audit first, no accountant-approved point), live store only, urgent and follow-up flags and `follow_up_open` beyond the canary cohort, tenant audit events through SEC-008's `AuditStore` port (fake until SEC-008) with the caller's `auditId`, `memberRef` and `token_id` and no staff ids, staff ids and security codes on the platform security stream only, write-through refusal; tests CMP39-T01, T15 to T17, T29 to T32, T36, T44, T49, T50 | Compliance | G3 | CMP-043 | partner | todo |
| CMP-045 | Per-signer sign-off and change-record verification (ADR-0071 1.8, item 2 steps 3 and 9; Q-652), in the formats of contracts/country-pack-store.md (0.3.0, PR #362) and `country-pack-change-record.schema.json`: the real `AssertionVerifier`: in a production deployment every record sign-off and both sign-offs of every change record carry the signer's own passkey (WebAuthn) assertion in `signerSignature` (`webauthn.get.v1`, the domain-separated challenge), verified against that signer's credential in `trusted_signers.json`, `webauthn` only; on each step of the chain walk the one listed change record fetched, bound by its canonical-JSON `sha256`, its base index, statement and roster-only sign-offs checked, the index change matching its kind and target (a withdrawal also clears that version's open follow-up), and every withdrawal, floor raise and follow-up removal backed by one (`change_record_invalid`); a conformance test against the `contracts/` schemas and shared vectors (no Depends on Eldon's rows, ADR-0025); production go-live of the store path waits for this row; tests CMP39-T48, T52, T53 | Compliance | G3 | CMP-043 | partner | todo |
