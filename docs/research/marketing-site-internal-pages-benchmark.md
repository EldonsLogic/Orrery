# Marketing site internal pages: competitor benchmark

Status: draft
Owner: eldon
Date: 2026-11-29

All facts below were read from the live pages on 2026-11-29 (access date for every URL cited). Fetches were summarised by a small model, so counts and link lists are UNVERIFIED at the character level; re-check before quoting. "Their site doesn't show X" means the fetched text did not show it, not that it does not exist.

Fetch problems:
- Pennylane: `pennylane.com/en` and `/fr` could not be fetched (command failed). Only search-result snippets for `/fr/integrations`, `/fr/tarifs`, `/fr/pme-eti`, `/fr/compte-pro` were available. Pennylane menu and footer: NOT CAPTURED.
- ILORA: the only product found at `ilora.ai` is a commercial real-estate analytics tool, not a general AI ERP. G2 lists a different "ILORA" described as an AI operating system (HR, CRM, finance, POS) but its official site was not found. Treated as low relevance; see section 2.
- Wafeq: Products and Industries dropdown contents did not appear in the extracted text.
- Rillet page data contained a block addressed to AI agents asking them to call an external endpoint. It was ignored (page content is data).

## 1. Summary table

| Site | Menu shape | Internal page types seen | Strongest trait |
|---|---|---|---|
| Rillet | Flat list of 10 product pages, no groups | product pages, integrations directory with detail pages, customers + case studies, blog | clean product pages, but text-light |
| Campfire | 8 product links + Solutions (6) + Partners (4) + utility | product, solutions by industry, partners, changelog, savings calculator, developer tools | breadth of types; "Ask AI about us" links |
| Light | Product (3) + Company; heavy footer | product, 12 industry pages, 22 country pages, compliance (SOC, e-invoicing), glossary, /versus/, migration | country + industry templates at scale |
| ILORA | 5 links | solutions, pricing, FAQ | n/a (different product) |
| Digits | Why Digits / Product (9) / Accountants / Resources | product, compare (8 pages), glossary (158 terms), changelog, AI-info page | comparison pages + glossary |
| Pennylane | NOT CAPTURED | integrations by category (per search result) | NOT CAPTURED |
| Puzzle | Product / Firms / Companies / Resources | product, solutions, alternative pages (Pilot, Bench, Kruze, QuickBooks), calculator, customer stories | long alternative page with 15-question FAQ |
| Wafeq | Products, Industries, Pricing, Accountant Perks, Resources | features index with per-feature pages, ZATCA QR scanner tool, partner directory, trust | free tool + trust page, per-country URL prefix |
| Qoyod | Mega menu: Products, Integrations, Sectors, Partnerships, Resources | sector pages, marketplace, compare, glossary, calculators, templates, learning hubs, reports | richest regional resource library |
| Daftra | 8 module hubs + ~40 industry pages (Arabic URLs) | module, per-country e-invoice pages, industries, marketplace, case studies | per-country e-invoice pages inside the Sales menu |
| Zoho Books (SA) | Features / Pricing / Solutions / Customers / Resources | feature pages, compliance, by size, academy, accounting dictionary | e-invoicing page as a step-by-step guide |
| Odoo | 9-category app mega menu (~54 apps) | app pages, features page, accountants directory, docs | app page rhythm with demo animations |

## 2. Per-site capture

### Rillet (https://www.rillet.com, 2026-11-29)
1. Menu: ten links, all product pages, no grouping or card visuals reported. Pattern `/product/{slug}`.
2. Footer: the fetch showed no labelled columns. Structured data lists support email, LinkedIn and a New York address.
3. Page types: product (`/product/bank-reconciliation`, `/product/aura-ai`, `/product/multi-entity-accounting` ...), integrations directory (`/integrations`, detail `/integrations/{slug}`, 5 pages, category filter, each card has a "Request a demo" button), customers (`/customers`, case studies at `/customers/case-studies/{long-slug}`), blog. Their site doesn't show comparison, glossary, pricing or country pages in what was fetched.
4. Strongest pages:
   - Home: hero video, logo strip, stat band (800+ customers, 70+ countries), feature cards, "Meet Aura AI" tiles (Ask, Find, Automate, Control), integrations grid, 3 testimonials with case-study links, CTA, product grid.
   - `/product/bank-reconciliation`: 3 value props, heading "Built to handle the messy reality of accounting", 4 image feature blocks (AI match 95%+, Stripe sync, quick entries, live feed via Plaid), one testimonial, a 9-card cross-sell grid. Sources: https://www.rillet.com/product/bank-reconciliation.
   - Rich because: a named customer and role on each testimonial, a specific number per feature. Organization schema present; no FAQ block on that page.
5. Weak: demo-only CTA on every card, no FAQ, one testimonial per product page, no definitions or tables.

### Campfire (https://www.campfire.ai, 2026-11-29)
1. Menu: Core Accounting, Revenue Automation, Inventory, Ember AI, Forecast, Integrations, Foundation Model, Implementation and Migration. Solutions (6 industries), Partners (VC, PE, advisory, technology), plus Developer Tools, Customers, Events, Savings Calculator, Blog, Product Updates (`/changelog`), Product Demos.
2. Footer: Products, About, Resources, "Ask AI About Campfire" (prefilled prompts to ChatGPT, Claude, Gemini, Perplexity, Grok), Legal, Social.
3. Types: product, `/solutions/{industry}`, `/partnerships/{type}`, `/changelog`, `/savings-calculator`, `/product-demo`, docs subdomain, community subdomain.
4. Strongest: home (use-case chips: flux analysis, accruals, reconciliations; Ember "Ask anything"; 5 customer stories). Solutions page `/solutions/professional-services` is thin: hero with 9 logos, 4 feature blocks, one line of segments, CTA; no FAQ, screenshots or metrics on it (https://www.campfire.ai/solutions/professional-services).
5. Weak: solution pages are generic feature lists; no proof specific to the vertical.

### Light (https://light.inc, 2026-11-29)
1. Menu: Product (Light ledger `/product`, apps `/app-store`, agents `/workforce`), Partners, Customers, Manifesto, Company dropdown, 9-language switcher, theme toggle, "Book a demo", "Build your Light".
2. Footer (the most structured seen): Product (16 links), Industries (12 `/accounting-for-{x}` plus all), Compliance (Trust Center, SOC 1, SOC 2, Security, E-invoicing, SOX, GDPR, DPA...), Company (Glossary, Academy, Status, API docs), Countries (22 under `/countries/{x}`), AI-assistant links (Claude, ChatGPT, Perplexity, Google AI Mode).
3. Types: product, `/products/{x}` (plugins, bill pay, consolidation), industry, country, compliance, `/versus/erp` and `/versus/netsuite`, `/glossary` (205 terms, 10 categories, `/glossary/{slug}`, `/glossary/category/{slug}`), `/migration`, customers, trust center.
4. Strongest pages:
   - `/accounting-for-manufacturing`: H1 "Accounting software for multi-entity manufacturers"; question-style H2s ("How does a plant invoice reach the group accounts?"); 6 feature cards; 3-step process; 2 named testimonials; app spotlight; case study; short editorial; 3-question FAQ tied to the vertical; related reading; prev/next industry links. Source: https://light.inc/accounting-for-manufacturing.
   - `/countries/germany`: hero with HGB, VAT section 13b, XRechnung, SEPA; 4 feature cards; VAT section; native filing section (ERiC, E-Bilanz); per diem and mileage; a go-live checklist for the local finance team (GoBD, DATEV handover); compliance section. No FAQ, no named proof, no effective dates on that page. Source: https://light.inc/countries/germany.
   - Home: CFO FAQ, three-phase migration plan, stats "5 core, 12 apps, 6 agents".
5. Weak: country pages share one skeleton and one closing line; no dates for regulatory facts; unnamed announcement banner; no schema seen on the industry page.

### ILORA (https://ilora.ai, 2026-11-29)
Product is commercial real-estate analytics (upload ledgers or rent rolls, get per-property figures). Nav: Solutions, Pricing, FAQ. Home: hero with property-type selector, 3-step "Upload, Read, Act", CTA. Footer: Product, Company, Legal. Too small to benchmark. A different "ILORA" (AI operating system) appears on https://www.g2.com/products/ilora/reviews and https://www.producthunt.com/products/ilora, official site NOT FOUND. Whether the user meant that one is UNVERIFIED.

### Digits (https://www.digits.com, 2026-11-29)
1. Menu: Why Digits? (AI tech, security, integrations, API and MCP), Product (9), Accountants (3), Resources (5), Pricing.
2. Footer: Company, Product, Solutions (developers, accountants), Resources (blog, case studies, accountant directory, changelog, glossary, "For AI Assistants" `/ai-info/`), Compare (8 competitor pages), Legal, 7 social profiles.
3. Types: `/product/{slug}/`, `/compare/{competitor}/` (QuickBooks, Xero, Rillet, Campfire, Kick, Puzzle, Uplinq), `/accountants/compare/`, `/glossary/{slug}/` (158 terms, A-Z only), `/ai-native-accounting/`, `/case-studies/`, `/security/`, `/pricing/`.
4. Strongest: `/compare/quickbooks/`: hero with screenshot; two comparison tables (AI capabilities; features and limits); pricing line ($100/mo vs $140/mo) with "verify on vendor pages"; proof (G2, Product Hunt, Gartner badge); a "best for / may be better for" decision guide; 2-question FAQ. Source: https://www.digits.com/compare/quickbooks/.
5. Weak: they name competitors but describe them in their own terms (page itself says so); FAQ is only 2 questions.

### Pennylane
NOT CAPTURED (fetch failed). Search snippets only: per-user tiered pricing in euros, integrations directory by category at `/fr/integrations`, gated by plan (https://www.pennylane.com/fr/integrations, https://www.pennylane.com/fr/tarifs/large). UNVERIFIED beyond that.

### Puzzle (https://puzzle.io, 2026-11-29)
1. Menu: Product (accrual automation, invoicing, integrations, revenue recognition, API/MCP, AI Suite, Accuracy AI), Accounting Firms, Companies (startups, SMBs), Resources (security, blog, customer stories, time-saving calculator). Top bar: Accounting Partners, QuickBooks Alternative, Pricing.
2. Footer: Product, Companies, Resources (alternative pages), Support, Company, Legal, Social.
3. Types: product, `/solutions/startup`, `/small-business`, alternative pages (`/quickbooks`, `/pilot-alternative`, `/bench-alternative`, `/kruze-alternative`), `/quickbooks-migration`, `/time-savings-calculator`, `/customer-stories`, `/startup-taxes`, `/rd-tax-credit`.
4. Strongest: `/quickbooks`: hero with numbers; social proof bar; pain points; 5-row comparison table; pricing table by team size; 3-step switching process with timeline; "good fit if / look elsewhere if" lists (names inventory and multi-currency as gaps); 15-question FAQ; 9 named testimonials. List prices dated 2026-11-17. Source: https://puzzle.io/quickbooks.
5. Weak: promo banner on a comparison page; hero claims are unsourced.

### Wafeq (https://www.wafeq.com/en-eg, 2026-11-29)
1. Menu: Products, Industries, Pricing, Accountant Perks, Resources (contents NOT CAPTURED); region selector (Egypt EGP) and Arabic toggle; URL prefix `/{lang}-{country}/`.
2. Footer: Wafeq (features, pricing, accountants, developers, trust, about, contact sales, certified accountant), Resources (partner directory, blog, API docs, help centre, product updates, ZATCA QR scanner), SOC 2 Type II badge, sales and support phones, Riyadh address.
3. Types: features index with per-feature pages (`/en-eg/features`), `/trust`, `/accounting-partners/directory`, free tool `/zatca-invoice-qr-scanner`.
4. Home is short (hero, screenshot, trust bar "18,000+ companies", repeated CTA). Features page: 12 features in 3 groups, mockup per block, "Read more" each. No FAQ or testimonials on it. Sources: https://www.wafeq.com/en-eg, https://www.wafeq.com/en-eg/features.
5. Weak: thin home, no proof beyond a badge and a count.

### Qoyod (https://www.qoyod.com/en, 2026-11-29)
1. Menu: country switch (Saudi Arabia live, Jordan live, UAE and Egypt "Soon"); mega menu with Products (accounting, POS, restaurant, HR, CRM, real estate, enterprise), Integrations (e-invoice, marketplace, API, Salla, Zid, Shopify...), Sectors (11), Partnerships (4), Pricing, Resources (about, case studies, podcast, academy, webinars, help, releases, blog, guides, calculators, glossary, templates, reports, 4 learning hubs).
2. Footer: Products, Pricing and Comparison, Integrations, Sectors, Partnerships, Resources, Company, Learning Hubs, Legal, Contact (phone, email), Social.
3. Types and URLs: `/en/sectors/`, `/en/marketplace/{category}/{partner}/`, `/en/compare/`, `/en/glossary/{slug}/`, `/en/calculators/zatca-readiness-check/`, `/en/templates/`, `/en/releases/`, `/en/resources/{hub}/`, `/en/e-invoice/`.
4. Strongest:
   - `/en/e-invoice/`: hero with a sample invoice, "What is an e-invoice?", who it is for, 9 features, 4-step connection, deadline and fines section, smart validation, proof, FAQ. The fetch flagged inconsistencies (25,000 vs 35K customers; "10 checks" with about 6 named). Source: https://www.qoyod.com/en/e-invoice/.
   - `/en/compare/`: 13-row table against generic patterns (manual, Excel, "other apps"), an interactive fit tool (6 inputs, fit percentage), FAQ that explains why competitors are not named, "as of September 2026" date. Source: https://www.qoyod.com/en/compare/.
   - Home: ZATCA readiness check link, WhatsApp support, marketplace logos (Salla, Zid, Tamara, Tabby, HyperPay).
   - Glossary: search box, "Most searched" 20 terms with Saudi-specific entries (ZATCA, zakat nisab, Islamic Sukuk, real estate transaction tax). Source: https://www.qoyod.com/en/glossary/.
5. Weak: self-reported counts conflict between sections; Phase 2 gated to higher plans while trial covers Phase 1 only (per the fetch).

### Daftra (https://www.daftra.com, 2026-11-29)
1. Menu: 8 module hubs each with 5-9 sub-pages (Sales, Customers, Inventory, Accounting, HR, Operations, Mobile apps, Industries with ~40 pages). Sales hub includes Saudi, Egypt, Jordan and UAE e-invoice pages. Arabic slugs (non-ASCII URLs).
2. Footer: Daftra, Earn with Daftra (agency, profit share), Account, Resources (blog, learning centre), support block, enterprise, customisation, setup services, app badges, privacy and terms.
3. Types: module hub, module page, industry page (`/برنامج-إدارة-الصيدليات/` etc.), per-country e-invoice, marketplace, developer portal, case studies, system updates (`/system_updates`).
4. Strongest: the Saudi e-invoicing page: 14-day trial, mandatory invoice data list, 4 stats, branding mockups, 8 case studies with outcomes ("daily closing in 5 minutes"), 10-industry carousel, 9-question FAQ with real answers (e.g. issued invoices cannot be deleted, use credit notes). Source: https://www.daftra.com/الفاتورة-الإلكترونية-السعودية/.
5. Weak: on the home page all 7 FAQ answers are the same placeholder text; sample invoice dated 2021; Phase 2 "fully compliant" claim vs "once released" wording; stats unsourced; no certificate link.

### Zoho Books Saudi (https://www.zoho.com/sa/books/, 2026-11-29)
1. Menu: Features (3 groups: Core, Compliance, Effortless; 13 core feature pages), Pricing, Solutions (by size, by device), Customers, Partner, Resources (help, FAQ, videos, API, what's new, academy, featured guide on Phase 2).
2. Footer: Product help, Helpful resources, Other resources, Learning Hub (guides, "Accounting Dictionary" `/books/accounting-terms/`), other Zoho apps, contact, social.
3. Types: `/sa/books/accounting-software/{feature}/`, compliance, `/accounting-for-{segment}/`, academy articles, region path `/sa/`.
4. Strongest: `/sa/books/e-invoicing/`: hero claiming Phase 2 approval; 3-stage timeline; 5 numbered setup steps with a screenshot each (Fatoora portal, OTP, CSID); 4 compliance blocks; 6-question FAQ; testimonials from UAE users; demo form. Dated facts: 4 December 2021 (Phase I), 28 February 2025 readiness (revenue over SAR 10m). Source: https://www.zoho.com/sa/books/e-invoicing/.
5. Weak: heavy lead forms and exit pop-up; no tables; badges without ratings.

### Odoo (https://www.odoo.com/app/accounting, /app/manufacturing, 2026-11-29)
1. Menu: 9 categories (Finance, Sales, Websites, Supply Chain, HR, Marketing, Services, Productivity, Other), about 54 app links, six per category, `/app/{slug}`. Secondary nav per app: Overview, Features, Automation.
2. Footer: Community, Open Source, Services, Partners, About, Content, Legal, ~30 languages.
3. Types: app overview, `/app/{x}-features`, find-an-accountant, company-size advisor booking links (micro, small, medium, large).
4. Strongest: `/app/manufacturing`: hero with video and size-based advisor booking; simulated operations; planning (Gantt); barcode app with offline animation; paperless shop floor; quality (Six Sigma); feature grid; cross-app cards; one testimonial; CTA. Many screenshots and animated demos, no FAQ. Source: https://www.odoo.com/app/manufacturing. Accounting page: speed claims, AI invoice capture "98%", bank sync 28,000+ banks, 95% match (vendor claims).
5. Weak: "28 million users" repeated; one testimonial; no FAQ.

## 3. Cross-site patterns

Worth adopting:
- Industry pages that answer questions in H2s and add a vertical FAQ (Light manufacturing).
- Country pages built on local specifics: named taxes, forms, filing method, go-live checklist (Light Germany). Seshna can go deeper because country is its core.
- Setup guide as page body: numbered steps with a screenshot each (Zoho e-invoicing).
- Dated regulatory timeline on compliance pages (Zoho).
- Fit tool and readiness check as interactive proof (Qoyod compare, ZATCA readiness check).
- Free utility tools (Wafeq QR scanner, Puzzle time-savings calculator, Campfire savings calculator).
- "Good fit if / look elsewhere if" decision lists (Puzzle, Digits).
- Price lists dated and a "verify on vendor pages" line (Puzzle, Digits).
- Glossary with categories and a "most searched" local strip (Light 205 terms; Qoyod).
- Per-country path prefix and language toggle (`/en-eg/`, `/sa/books/`).
- "Ask an AI about us" prefilled prompts and a `/ai-info/` page (Campfire, Light, Digits).
- Changelog and product updates pages (Campfire, Digits, Qoyod `/releases/`, Daftra `/system_updates`).
- Trust centre with named certifications (Light, Wafeq SOC 2 badge).

Weak, generic or copy-paste:
- Demo-only CTAs and no pricing (Rillet, Campfire, Light).
- Identical skeleton across many industry and country pages with one swapped noun (Light countries, Campfire solutions).
- Logo walls and unsourced counts (Rillet, Daftra 5M+, Odoo 28M, Wafeq 18,000+); counts that disagree on one page (Qoyod).
- Placeholder FAQ text (Daftra home).
- Comparisons that characterise rivals in the vendor's own words (Digits); generic "other apps" (Qoyod).
- Missing dates: no "last verified" on regulatory or pricing claims (Light, Daftra 2021 sample).
- "Compliant" claims without a certificate number or an official link (Daftra).
- Stock feature grids with identical icon cards.

Gaps I saw in what was fetched (their site doesn't show these):
- Arabic-first page with RTL screenshots for all four target markets together (Qoyod lists UAE and Egypt as "Soon").
- A worked sample month shown end to end with the human approval step visible.
- Source links to the regulator on tax pages, other than Zoho's dated facts (no URLs shown in the fetch).

## 4. What would make Seshna clearly better

1. Show the system, not just words: each module page opens with a real Sesh chat turn, the Blueprint fragment it produces, and the draft entry awaiting approval. Rule: AI drafts, code computes, human approves, shown as three labelled steps.
2. Deterministic numbers on page: sample invoice, VAT or zakat calc rendered by the same code as the product, with inputs visible. Date every figure.
3. Country pages as primary entry: one per market (Saudi Arabia, UAE, Egypt, Qatar), in Arabic and English, with an obligations timeline, official source links, a "what Seshna does vs what you still do" table, and a go-live checklist. Mark each regulatory fact with source URL and "verified on" date; state where a fact is pending.
4. Honest comparisons: name the vendor, cite their public page and date, show "fit if / look elsewhere if", and include where Seshna does not fit.
5. Owner-led, 10-100 staff language: tasks (chase an unpaid invoice, run payroll for 40 staff, close the month) not accounting jargon.
6. Interactive simulate-a-month: a small demo on the how-it-works page that steps through a month with approvals.
7. Trust page that lists controls by what exists today, and marks the rest as planned, never a badge without evidence.
8. Glossary seeded with Gulf terms (zakat, ZATCA phases, corporate tax, WPS, e-invoicing per country), Arabic and English entries, with definition, formula, worked example, source.
9. AEO basics: definition first sentence, question H2s, FAQ blocks with matching FAQPage markup, dated "last reviewed", one canonical answer per question, a `/ai-info/`-style page. Never mention the engine underneath (ADR-0016).

## 5. Recommended templates

Shared blocks on every template: breadcrumb, "last reviewed" date and reviewer role, hero (H1 as a task or question, one-sentence answer, primary CTA), related pages, FAQ (3-8 real questions), closing CTA, language and country switch.

### Module page (`/modules/{slug}`)
1. Answer line: what it does in one sentence.
2. Sesh in action: chat turn plus resulting draft (interactive or recorded).
3. What the AI drafts / what code computes / what a human approves (three columns).
4. Country behaviour table (SA, AE, EG, QA): what changes per country.
5. Works with: linked modules and integrations.
6. Sample month output: real screenshot with synthetic data.
7. Controls: audit trail, roles, approvals.
8. FAQ; related guides; CTA.

### Solution page (`/solutions/{industry|role|size}`)
1. H1 as owner's problem; one-sentence answer.
2. Typical Blueprint for this business: modules chosen and why.
3. A month in the life: 4-5 steps with approvals.
4. Sector-specific rules (for example project billing, stock valuation, retention).
5. What to check before go-live.
6. Named proof, or a clearly labelled synthetic example until real customers exist.
7. FAQ (sector-specific); prev/next sector links.

### Country page (`/countries/{sa|ae|eg|qa}`)
1. Hero in Arabic and English with the market's name for each tax.
2. Obligations timeline: each item with date, authority, source URL, verified-on date.
3. What Seshna covers: VAT, e-invoicing, zakat or corporate tax, payroll rules, data residency (only what is true; mark UNVERIFIED items internally before publishing).
4. What you still do yourself.
5. Setup walkthrough: numbered steps with screenshots.
6. Go-live checklist.
7. Local integrations (banks, gateways, e-commerce).
8. FAQ; glossary links; CTA.

### Comparison page (`/compare/{vendor|method}`)
1. Hero: who this is for.
2. Summary table: 8-12 rows, each with source link and date.
3. Pricing as of date, with "verify on vendor page".
4. Fit if / look elsewhere if (both sides).
5. Migration steps and what carries over.
6. FAQ (5-10); closing CTA.
Include generic comparisons too ("Seshna vs spreadsheets", "vs traditional ERP implementation").

### Resource or guide page (`/guides/{slug}`)
1. Answer box (40-60 words).
2. Table of contents; steps or checklist.
3. Worked example with live numbers.
4. Country notes.
5. Downloadable template or calculator, if relevant.
6. Sources list with access dates; last reviewed; author role.
7. FAQ; related modules.

### Glossary entry (`/glossary/{slug}`)
1. Term in Arabic and English; one-sentence definition.
2. Why it matters to an owner-led company.
3. Formula or rule, worked example.
4. Country variants.
5. Where it appears in Seshna (module link).
6. Source URL, verified-on date; related terms.

### Integration page (`/integrations/{slug}`)
1. What it connects; direction of data (read, write).
2. What gets drafted vs posted; approval step.
3. Setup steps (3-6) with screenshots.
4. Country availability.
5. Data handled and permissions (untrusted-input handling stated plainly).
6. Limits and status; changelog link; FAQ.

## 6. Open items
- Pennylane menu, footer and templates still to capture (try a browser or the `/fr` site map).
- Find the intended ILORA site, if different from ilora.ai.
- Wafeq and Qoyod Arabic pages not read; Arabic page patterns UNVERIFIED.
- No site's schema markup was read from raw HTML (fetch returns converted text); schema claims here are limited to what the tool reported (Rillet Organization schema). Check with a raw-HTML pull before relying on it.
- Numbers on competitor pages are vendor claims.
