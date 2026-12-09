# Marketing website: information architecture

Status: draft
Owner: eldon
Date: 2026-11-29

The page map, mega menu, footer, URL scheme, page templates and content rules for the marketing site in `web/marketing` (Next.js, WEB-001). It extends the sitemap in [website.md](website.md). The evidence is in [the competitor benchmark](../research/marketing-site-internal-pages-benchmark.md) and [the keyword and AI-search research](../research/marketing-site-keywords-and-ai-search.md).

## Ground rules
- **It describes the finished product.** The site goes public only when all modules are built, so pages carry no "coming soon" labels. Until then the site stays private: Vercel previews only, `noindex` on every page, and `robots.txt` disallowing all crawlers on previews. The public seshna.com stays the coming-soon page.
- **Indexing rule (Eldon, 2026-11-29, a must).** The marketing site is never indexable before launch. Every page carries `noindex,nofollow` and `robots.txt` disallows all crawlers (`SITE_PUBLIC = false` in `web/marketing/src/site/config.ts`), on previews and on the `seshna-marketing.vercel.app` address alike. Indexing is reviewed and switched on only as a step of connecting the main domain (seshna.com) to this site (WEB-044): flip `SITE_PUBLIC`, allow the search crawlers in `robots.txt`, submit the sitemaps, and confirm canonical URLs point at seshna.com. Nobody turns indexing on outside that step.
- **One site, one stack.** The design comes from the partner's interactive site (PR #416, `Website/`), ported into `web/marketing`: tokens only (ADR-0014), Cairo headings and Readex Pro body (ADR-0066), every string through next-intl, static export (ADR-0022). The home page is ported last, once the partner's version settles.
- **Every claim is vetted.**
  - Regulatory facts carry an official source link and a "verified on" date. Facts marked UNVERIFIED in research never reach a page.
  - Never "certified", "approved", "compliant" or "guaranteed" (product book section 9.8).
  - The open-source core underneath is never named or hinted at (ADR-0016). Customer copy calls the platform Seshat and the assistant Sesh (ADR-0082), only after LEG-008 reports on both names; "Seshat" is never applied to the core, its apps or its errors.
  - The name is Seshna, in Latin letters on every page and in every language, with no Arabic-script form (ADR-0066).
- **Numbers come from code.** Sample figures, calculators and worked examples are computed, never typed by hand. Calculators that compute tax, zakat or end of service get accountant sign-off before launch.
- **Authentic, not a template.** Every page shows the product working: Sesh drafts, code computes, a person approves. These are always three labelled steps, the one thing no competitor shows (benchmark section 4).

## URL scheme
- `/en/...` and `/ar/...` with the same English slugs in both languages, so the pages are easy to link and share. hreflang pairs for `en` and `ar`, plus `x-default` pointing to `/en/`.
- Country targeting comes from the country pages, not from `ar-SA`-style duplicates of every page. Country variants are added only where the content truly differs (keyword research 3.4).
- Trailing slashes, as the static export sets them.
- Sitemaps: one index, with a sitemap per language. Breadcrumbs on every page below the top level.

## Page map
### Product
| Page | URL | Template |
|---|---|---|
| Platform overview | `/platform` | Hub |
| How it works (discover, Blueprint, build, simulate a month, go live, run) | `/how-it-works` | Story |
| Sesh, the AI assistant | `/sesh` | Story |
| Security and trust centre | `/trust` | Trust |
| Pricing | `/pricing` | Pricing (model TBD) |

### Modules (`/modules/{slug}`, 19 pages)
| Group | Modules (slug) |
|---|---|
| Finance | accounting · banking (bank reconciliation) · payments (collection) · tax (VAT, zakat, corporate tax) · e-invoicing · reports (dashboards) |
| Operations | sales · purchasing · inventory · manufacturing · pos (POS connector) · storefront |
| People | hr (with expenses) · payroll · projects |
| Customers | crm · inbox (WhatsApp and omnichannel) · email-campaigns · marketing-automation |

### Solutions (`/solutions/{slug}`)
- **By industry:** trading-and-distribution (first segment, P1) · wholesale · retail · ecommerce · contracting · manufacturing · professional-services. Food and beverage is out of scope (ADR-0076).
- **By role:** owners · finance-teams · operations · hr-teams · sales-teams.
- **For accountants:** `/accountants`, the accountant partner programme and what an accountant sees in Seshna.

### Countries (`/countries/{slug}`)
saudi-arabia · united-arab-emirates · egypt · qatar. The template covers the obligations timeline with sources and dates, what Seshna covers, what you still do yourself, the setup walkthrough, the go-live checklist and local integrations.

### Integrations
`/integrations` is the directory, with one page per family and per provider: payment gateways, couriers and shipping aggregators, online stores (Salla, Zid, Shopify), WhatsApp and Meta channels, email providers, bank statements, POS systems and government files. A provider is named only where its adapter is in a contract or plan row. The use of provider names and marks is checked before launch.

### Compare (`/compare/{slug}`)
- **Vendors:** qoyod · wafeq · zoho-books · odoo · daftra.
- **Methods:** spreadsheets · traditional-erp (a months-long implementation project).
- Every row has a source link and a date, plus "fit if / look elsewhere if" for both sides. Counsel reviews comparison pages before launch.

### Resources
| Section | URL | First set |
|---|---|---|
| Guides | `/guides/{slug}` | ZATCA phase 2, UAE e-invoicing, Egypt e-invoice and e-receipt, VAT returns per country, zakat for companies, WPS and payroll files, end of service, moving from spreadsheets |
| Glossary | `/glossary/{slug}` | Seeded with about 40 Gulf and Egypt terms, in Arabic and English, each with a definition, rule, worked example and source |
| Tools | `/tools/{slug}` | VAT calculator · end-of-service calculator · zakat estimate · e-invoicing readiness check. These are computed by code, carry accountant sign-off and come last. |
| Seshna at a glance | `/facts` | One factual page for people and AI answer engines: what Seshna is, who it's for, markets, modules, how the AI is controlled, with dated facts |
| Changelog | `/changelog` | Product updates (after launch) |

### Company and legal
about · contact (book a demo) · partners · press and brand assets · careers (when real) · legal (terms, privacy, cookies, DPA summary, sub-processors, acceptable use: drafts need counsel) · status (separate host) · help centre (separate).

## Mega menu
Top bar: **Product · Solutions · Countries · Resources · Pricing**, the language switch, then **Book a demo** (primary) and **Sign in**.

| Menu | Columns | Feature card |
|---|---|---|
| Product | Platform: overview, how it works, Sesh, trust. Modules in four groups (finance, operations, people, customers), each with an icon and a one-line answer. | "Watch Sesh build a company": a live, looping mini demo |
| Solutions | By industry · By role · For accountants | A typical Blueprint for a trading company |
| Countries | The four markets, each with its tax and e-invoicing headline | "What changes per country" table teaser |
| Resources | Guides · Glossary · Tools · Compare · Seshna at a glance · Changelog | The newest guide |

On phones the menu becomes a full-screen accordion. Every link is real HTML (no content that exists only after a click), so crawlers see the whole map.

## Footer
Six columns:
1. **Product:** platform, how it works, Sesh, pricing, trust.
2. **Modules:** all 19.
3. **Solutions:** industries, roles, accountants.
4. **Countries:** the four.
5. **Resources:** guides, glossary, tools, compare, facts, changelog.
6. **Company:** about, contact, partners, press, legal, status.

Below the columns: the language switch, hello@seshna.com, @getseshna and the copyright. The footer is the second complete internal-link map.

## Templates
These follow the benchmark's section 5, with Seshna's own blocks. Every template shares:
- breadcrumb;
- a hero whose H1 is the owner's task or question, a one-sentence answer and a primary call to action;
- a "last reviewed" date and reviewer role;
- related pages;
- a visible FAQ (3 to 8 real questions);
- a closing call to action.

| Template | Sections |
|---|---|
| **Module** | Answer line · Sesh in action (the chat turn, the draft, the approval, animated from the partner's module renderer) · AI drafts, code computes, a person approves (three columns) · what changes per country · works with (modules and integrations) · a sample month's output (live component, synthetic data) · controls (audit trail, roles, approvals) · FAQ |
| **Solution** | The owner's problem as H1 · a typical Blueprint for this business and why · a month in the life (4 to 5 steps with approvals) · rules specific to the sector · what to check before going live · a clearly labelled synthetic example until real customers exist · FAQ · previous and next sector |
| **Country** | Taxes named as the market names them, in both languages · an obligations timeline (date, authority, source, verified on) · what Seshna covers · what you still do · setup walkthrough · go-live checklist · local integrations · FAQ |
| **Compare** | Who this is for · a summary table, 8 to 12 rows, each with a source and date · pricing as of a date · fit if / look elsewhere if · how moving over works · FAQ |
| **Guide** | An answer box of 40 to 60 words · contents · steps or checklist · a worked example with computed numbers · country notes · sources with access dates · FAQ · related modules |
| **Glossary entry** | Term in Arabic and English · one-sentence definition · why it matters · rule and worked example · country variants · where it appears in Seshna · source and verified-on date |
| **Integration** | What it connects and in which direction · what gets drafted vs posted · setup steps · country availability · data handled and permissions · limits · FAQ |

## SEO and AI-search plumbing
- Pre-built HTML for every page, with title, description and canonical from `generateMetadata`, in both languages.
- Structured data: Organization (site-wide), BreadcrumbList, SoftwareApplication (platform and module pages), Article (guides), and DefinedTerm (glossary). FAQs stay visible on the page whether or not FAQ markup is shown in results (keyword research 3.3). No fake ratings.
- Answer-first writing: the definition comes first, H2s are questions, tables carry facts, and every page shows a dated "last reviewed".
- Hub-and-spoke internal links. Countries ↔ modules ↔ guides ↔ glossary, and every spoke links to its hub and two siblings.
- `robots.txt` at launch allows the search crawlers (Googlebot, Bingbot, OAI-SearchBot, PerplexityBot). Whether to allow AI-training crawlers is a separate business decision, made before launch. `llms.txt` is cheap and unproven, so it's optional.
- Core Web Vitals budgets (LCP 2.5 s or less, INP 200 ms or less, CLS 0.1 or less) checked in CI on the module and country templates.

## Motion and immersion
- **The product is the animation.** Each module hero plays Sesh drafting, code computing and a person approving, built from live components rather than video or screenshots. Sections reveal on scroll. One signature canvas moment lives on the home page, from the partner's hero.
- Motion uses CSS and IntersectionObserver first, with no heavy library unless a page needs it. Everything pauses off-screen and respects reduced motion. No layout shift from animation.
- Rendered screenshots are not committed (AGENTS.md). Product screens are live components with fixture data.

## Build waves
| Wave | Row | Scope |
|---|---|---|
| 0 | WEB-038 | This document and the two research notes |
| 1 | WEB-039 | Port the design system: tokens, section and motion primitives, the header with the mega menu, the footer, message namespaces with an en/ar parity test, and the SEO plumbing (metadata, hreflang, sitemaps, `noindex`, breadcrumbs, Organization data) |
| 2 | WEB-040 | Product pages and the module template, then all 19 module pages |
| 3 | WEB-041 | Solution pages, country pages and the accountants page |
| 4 | WEB-042 | Compare pages, the guides hub and first guides, the glossary seed, `/facts`, trust, company and legal pages |
| 5 | WEB-043 | Tools (with accountant sign-off) and the integrations directory |
| Later | WEB-001 | Port the partner's home page once it settles |

Each wave is small PRs of about 400 lines. Arabic copy is drafted alongside the English and needs a native review before launch.

## Open before launch (not blocking the build)
- Pricing model (TBD).
- Counsel review of comparison pages and of provider names and marks.
- Accountant sign-off on calculators.
- A native Arabic review of all copy.
- Whether to allow AI-training crawlers.
- Regulatory dates re-verified on primary sources: ZATCA waves, the UAE e-invoicing phases, Egypt, Qatar, WPS, GOSI, Mudad, end of service.
