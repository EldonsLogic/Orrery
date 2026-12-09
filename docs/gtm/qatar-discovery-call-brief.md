# Qatar discovery calls: generic brief, questions and capture template

Status: draft
Owner: eldon
Plan ID: GTM-019. The calls are Eldon's; this page is the preparation. It holds no lead names, company names or contact details. The filled lead-specific brief and the filled notes live outside the repo (vault, see section 8).

Rules that apply: [interview-protocol-v0](../product/interview-protocol-v0.md) section 2 (consent, no recording by default, no promises) and section 3 (past behaviour, no pitching). Qatar is a phase-1 market, confirmed by readiness only ([ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md), [ADR-0026](../decisions/ADR-0026-phased-delivery-and-market-pack-track.md)). Qatar module coverage is not claimed unless a source exists.

## 1. Goal of the two calls
Learn four things per lead, from what they do and have paid, not from opinions:
1. Niche fit: do they look like the trading and distribution ICP (10-100 staff, owner-led, spreadsheets or a limiting system)?
2. Template: which Blueprint template would they need first?
3. Price signal: what do they pay today and what range feels fair?
4. What a first Qatar pilot would require: decision maker, accountant role, data they can share, hosting and language worries.

Not a goal: selling, demoing, promising a pilot, quoting a price or date.

## 2. Who the leads are
Per [ADR-0024](../decisions/ADR-0024-four-phase-1-markets.md) the founder's first leads are in Qatar; the plan row says two. This repo records no details about them (by rule). Names, sector, size and history are in the lead-specific brief outside the repo.

## 3. Niche-fit hypotheses (all UNVERIFIED until a call says otherwise)
| # | Hypothesis | Confirmed if the lead says | Weakens if |
|---|---|---|---|
| H1 | Owner-led firm with 10-100 staff | Headcount in that band; owner approves purchases | Group of companies, or under 10 staff |
| H2 | Trading or distribution: buys, stocks, sells, invoices on credit | Describes stock, price lists, customer credit, supplier payments | Services, contracting, manufacturing or retail-only |
| H3 | Pain with current tools (spreadsheets, WhatsApp, basic accounting, or a limiting ERP) | A concrete last incident with time or cost | "It works fine" |
| H4 | Would pay to fix it, as a paid pilot | Names what they pay now, or a range | Expects free forever |
| H5 | Accountant is an ally, not a veto | Accountant helps choose or approve | Accountant owns the system and resists |
| H6 | Arabic or English both acceptable | States language needs for staff and documents | Needs another language |

Kill criteria stay as in [README.md](README.md); two calls are an anecdote, not a test. Record, do not conclude.

## 4. Which Blueprint template may fit
Only what the repo names. Do not promise any of it.
| Template | Source in repo | Likely fit | Ask to confirm |
|---|---|---|---|
| Trading and distribution (first template) | [niche and launch country](../strategy/02-niche-and-launch-country.md), `components/sales/trading`, `components/core/trading_ar` | Default hypothesis for a trading or distribution lead | Stock locations, price lists, credit terms, delivery |
| Odoo migration pattern | [pilots.md](../product/pilots.md) | A lead already on Odoo that finds it limiting | Edition, hosting, custom modules, who maintains them |
| Anything else (services, other sectors) | Rejected as segments for now, [module-map.md](../product/module-map.md) | Log as a gap | What they do that the first template does not |

## 5. Qatar compliance: what to confirm on the call
The call confirms what the lead does today. Never verify law on the call and never tell the lead what the law says. Anything not marked VERIFIED is UNVERIFIED and goes to the accountant or counsel (LEG-022).

| Topic | What we know | Status | Ask the lead |
|---|---|---|---|
| VAT | "Qatar has not applied the Value Added Tax (VAT)." General Tax Authority Investors Guide, https://www.gta.gov.qa/en/investors-guide, accessed 2026-11-18 | VERIFIED (re-check before each use) | Do they charge any consumption tax on invoices today? |
| Income tax | 10% on taxable profit; wholly Qatari- or GCC-owned companies exempt (GTA, https://www.gta.gov.qa/en/investors-guide, accessed 2026-11-18; [figure-sources.md](figure-sources.md) Q-1) | VERIFIED with scope limits | Ownership structure (bands only), who files |
| E-invoicing | Cabinet approved a draft law on 2026-05-06; dates, scope and format not published (QNA, https://qna.org.qa/en/news/news-details?id=cabinet-holds-regular-meeting&date=6/05/2026, accessed 2026-11-18; [figure-sources.md](figure-sources.md) Q-3) | VERIFIED for the draft approval only; scope and phasing UNVERIFIED | Any notice received? Does a customer or the government ask for e-invoices? |
| Wage protection (WPS) and the bank salary file | Bank formats differ; see [country-matrix.md](../compliance/country-matrix.md) and CMP-015 | UNVERIFIED for the lead's bank | Which bank, who prepares the salary file, how many staff |
| Data protection and hosting | Law No. 13 of 2016 reported; regulator reported as NCSA; no general localisation duty found for private SMEs | UNVERIFIED (secondary sources) | Worries about data held abroad or AI use; any bank, group or customer rule |
| Record retention | A retention period is reported by secondary sources | UNVERIFIED | Who keeps books, and where |
| Work week, holidays, Ramadan hours, fiscal year | Placeholders in the country pack | UNVERIFIED | Their working calendar and fiscal year end |
| Accounting standard and audit | Not confirmed | UNVERIFIED | Audited accounts? Which chart of accounts? |
| Entity and licence | Not confirmed | UNVERIFIED | Entity type (band only), commercial registration status |

## 6. Question list (plain words)
Order follows the protocol: consent, context, how they work, pain, compliance, buying, price, close. Skip any that do not fit. Use English unless a native Arabic speaker has reviewed the Arabic strings (ADR-0033).

Context
1. What does your company do, and how many people work in it (a band is fine)?
2. Who runs the day-to-day, and who decides when the company buys software?

How you work today
3. Walk me through your last month-end. Who did what, and how long did it take?
4. What do you use today for invoices, stock and payments? What do you pay for it?
5. Who looks after your accounts: staff, an outside accountant, or you?

Pain
6. Tell me about the last time something went wrong with stock, money or invoices. What did it cost you?
7. If you use an ERP, what annoys you most, and who fixes it?

Compliance and payroll
8. Have you heard anything about e-invoicing in Qatar? What did you hear, and from whom?
9. How do you pay salaries, and who prepares the bank file?
10. Where is your company data kept, and is anyone worried about that?

Buying and price
11. Tell me about the last software or service you bought. Who decided, how long did it take, what did it cost?
12. Would your accountant be part of the decision? What would they worry about?
13. What do you pay today for the tools and help you use? What would feel too expensive, and what would feel too cheap to trust?

Trust and language
14. Would you be comfortable with an AI preparing the books if a person approves each step?
15. Which language should staff and documents use?

Close
16. What did I not ask that I should have? Who else should we talk to?

Do not say: a price, a date, "we will build X", or anything about the engine underneath. Do not ask them to send documents on the call; data requests belong to pilot discovery ([pilots.md](../product/pilots.md)).

## 7. Capture template (copy per call; fill outside the repo)
| Field | Answer (verbatim quote where possible) | Stated / observed / hypothetical |
|---|---|---|
| Call ID and date | | |
| Lead ID (anonymous) | | |
| Consent given, recording yes/no, language | | |
| Niche fit (H1-H6: yes / no / unknown each) | | |
| Size band and sector | | |
| Current tools and spend | | |
| Top pain, with last incident, time or cost | | |
| Template needed (trading, Odoo migration, other, gap) | | |
| Compliance items heard (e-invoicing notice, payroll file, hosting worry), as stated | | |
| Price signal (pays today, too cheap, fair, too expensive; currency as said) | | |
| Decision maker, influencer, veto | | |
| Accountant role | | |
| What a first Qatar pilot would require (data, access, people) | | |
| Objections or worries | | |
| Next step, owner, who agreed it (no promise of pilot, price or date) | | |
| Open questions for LEG-022 or CMP rows | | |

## 8. Where notes live
- This generic page: the repo (`docs/gtm/`).
- Filled brief, notes, names, contact details, consent list and any recording: outside the repo, in the Second Brain project `AI Native ERP` (vault), per the interview rules.
- What may come back into the repo: anonymised findings only (bands, quotes with an anonymous ID), via the GTM-003 synthesis. Never lead or company names.
- If a call surfaces a source for a Qatar fact, add it to [figure-sources.md](figure-sources.md) with URL and access date in its own change.
