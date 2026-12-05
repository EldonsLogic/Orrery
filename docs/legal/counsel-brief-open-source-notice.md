# Counsel brief: is any customer-visible open-source notice required? (LEG-018)

Status: draft for counsel. Owner: eldon. Plan row: LEG-018 ([PLAN.md](../PLAN.md)). Gate: G1.
Not legal advice. We are not lawyers. **Every legal conclusion below is UNVERIFIED and counsel-owned**; nothing here is a finding. Internal document: it names the engine (ADR-0016 allows this in internal docs). It extends [counsel-scope-of-work.md](counsel-scope-of-work.md) Q8 and Q10 and is meant to be sent with LEG-006's questions, not instead of them.
Builds on [gpl-saas-boundary.md](../research/gpl-saas-boundary.md) (the "note"), [ADR-0016](../decisions/ADR-0016-engine-invisibility.md), [ADR-0074](../decisions/ADR-0074-gpl-boundary-research-and-narrow-counsel.md) and the [licence register](licence-register.md).

## 1. Why we ask
ADR-0016 says no customer-visible surface names the engine (Frappe, ERPNext). It allows exactly one exception: "A legally required open-source notices page is allowed only if counsel confirms it is required (LEG item); it would be the single customer-visible exception." This row is that LEG item. Our working position, which counsel should test and not rely on: in SaaS-only delivery no copy of engine code reaches a customer, so no notice is required. The note reaches that reading from the licence text (INFERENCE for our case). It is not confirmed under any of the four markets' laws.

## 2. Facts counsel can rely on (each checked by us; re-verify before relying)
Access date for every source in this section: 2026-11-27 (the note's access date). **We did not re-fetch any source on 2026-12-04**; the GPL and FSF texts are cited as the note reads them. gnu.org refused connections on 2026-11-27, so the AGPL text was read only from a copy (S4).

| # | Fact | Source | Label |
|---|---|---|---|
| F1 | Frappe Framework is MIT. ERPNext, HRMS and Webshop are GPL-3.0. "Only" or "or later" is not stated. | GitHub licence API, https://api.github.com/repos/frappe/frappe/license and `/erpnext/license`, `/hrms/license`, `/webshop/license` (note S5, S26) | CONFIRMED / UNVERIFIED for "only or later" |
| F2 | GPL-3.0 s.0: "Mere interaction with a user through a computer network, with no transfer of a copy, is not conveying." | https://www.gnu.org/licenses/gpl-3.0.en.html (note S1) | CONFIRMED (licence text) |
| F3 | GPL-3.0 s.2 allows making, running and propagating covered works we do not convey "without conditions". Per the note, s.5 (notices, including Appropriate Legal Notices in interactive user interfaces) and s.6 (Corresponding Source) apply only on conveying. | same (note row 1b) | CONFIRMED (text) / INFERENCE (how it applies to us) |
| F4 | The FSF treats JavaScript sent to a visitor's browser as distribution, so source and notices follow for GPL JavaScript. Frappe Framework JS is MIT, which needs only its notice kept. ERPNext, HRMS and Webshop JS and CSS are GPL. | FSF GPL FAQ #UnreleasedMods, #v3MakingAvailable, https://www.gnu.org/licenses/gpl-faq.html (note S2, row 4) | WIDELY HELD (FSF view; no court has adopted it) |
| F5 | Frappe's trademark policy: "Frappe" and "ERPNext" are registered marks; no use in product, service, domain or company names or in advertising; descriptive reference allowed; the software licence grants no trademark permission. | https://raw.githubusercontent.com/frappe/erpnext/develop/TRADEMARK_POLICY.md ; https://docs.frappe.io/legal/others/license-and-trademark ; https://frappe.io/blog/legal/protection-of-our-intellectual-property (note S6, S7, S25) | CONFIRMED (their text); effect on a notice page is INFERENCE |
| F6 | Frappe staff on the forum: network delivery is not "distribution", so you can depend on ERPNext without making your app GPL. A personal reading, one post opening "I am not a lawyer". No published Frappe policy. | https://discuss.frappe.io/t/frappe-licensing-software-architecture/120722 (note S8) | CONFIRMED as quotes; not a Frappe policy |
| F7 | No court anywhere has ruled on GPL and SaaS. We found no GCC or Egyptian case applying an open-source licence. | note rows 6a to 6c (S12 to S17) | UNVERIFIED (absence in searches) |
| F8 | Our architecture: the engine runs headless on an internal network; the gateway and our own web app are the only surfaces; no engine Desk, assets, headers, cookies or default templates reach customers (ADR-0016). Our own web bundle carries third-party notices for libraries we ship (for example Lucide ISC and MIT text; [licence register](licence-register.md)); those are not engine notices. | ADR-0016; licence register | Internal fact; the crawl test (QA-023) is not yet proof it holds |

## 3. Questions for counsel
Ask per market (KSA, UAE, Egypt, Qatar) where the answer can differ. For each: the text it rests on, our working reading (UNVERIFIED), and what each answer changes. "Page" means a customer-visible open-source notices page or footer line.

### Q1. Is any notice required in pure SaaS delivery?
Does any provision of GPL-3.0 (ss.0, 2, 5, 7), the MIT licence for Frappe Framework, or the market's law oblige us to show customers any open-source notice, licence text or attribution for the engine when no copy of engine code leaves our servers?
- Rests on: F2, F3; the MIT text (notice kept "in all copies or substantial portions"; not yet re-read by us for this brief, UNVERIFIED); UAE Federal Decree-Law 38/2021 Arts 9 and 12, KSA Art. 11, Egypt Art. 149, Qatar Art. 8 (note S18 to S21, unofficial English, Arabic governs).
- Our reading (UNVERIFIED): no, because nothing is conveyed (F2, F3).
- If counsel says **no**: ADR-0016 stands with no exception; no page; the crawl test stays strict (zero engine markers). If **yes**: we need the exact text, placement and wording counsel requires, and ADR-0016 is amended by a new ADR (not edited).

### Q2. Does serving any engine-origin asset to a browser change the answer?
Today ADR-0016 says no engine JS, CSS, fonts or templates reach customers. If one ever does (a stock print format, an email template, a bundled library from the engine, MIT or GPL), is that conveying, and what notice follows, for MIT code and for GPL code separately?
- Rests on: F4; FSF #GPLOutput and #WhatCaseIsOutputGPL (output that copies substantial text or art from the program, note row 4).
- Our reading (UNVERIFIED): serving GPL JS to browsers is conveying on the FSF view, so we must not do it; MIT JS needs only its notice.
- Changes: whether the page is the **fix** for an accidental leak (answer: no, the fix is removing the asset) or a lawful alternative for MIT-only assets; sets the rule QA-023 enforces.

### Q3. Do our contract or legal pages need to name the engine?
Do customer contracts, privacy notices or sub-processor lists have to name the engine or its licence (for example under consumer-protection, e-commerce or data-processing law) even though the product UI does not? ADR-0029's disclosure wording is Q8 sub-point 8 of the scope; confirm it also covers this.
- Rests on: each market's consumer and e-commerce rules (counsel to cite; we cite none and claim none).
- Changes: the contract set (LEG-010, G2) and whether "internal only" in ADR-0016 holds for legal documents. Descriptive mention in contracts is already allowed by the note's rule 11.

### Q4. If a notice is required, how do we give it without breaching Frappe's trademark policy?
Can a notices page say "Frappe" or "ERPNext" descriptively without breaching F5? Is a licence text with the project's name in it a nominative use? Is a generic line ("built on open-source software, licences available on request") enough where the law only needs notice?
- Rests on: F5 (their policy text); counsel's reading of trademark law per market (ties to LEG-009 and Q10 of the scope).
- Changes: the wording and URL of the page (for example a path under our own domain, no engine logos, no "powered by"); the brand lint (rule 11 in the note) exemption list.

### Q5. Does a copy ever reach someone in the current plan, so a notice or source offer would then apply?
Confirm ADR-0074's list of events that convey a copy (hosting providers and contractors, intra-group copies, database dumps, uncertainties 3 to 6; Q8 of the scope) and say, for each, whether a **notice or source offer** is owed, not just whether conveying occurs.
- Rests on: GPL-3.0 s.2 ("provided that you comply with the terms of this License in conveying all material for which you do not control copyright"); FSF #InternalDistribution (note S2).
- Changes: whether a notices page or a contract clause must exist before G2 even though customers get no copy; the content of the infra and contractor register in checklist row 4.

### Q6. If a customer later asks for the licence text or source, what is our duty?
In SaaS-only delivery, may we decline a customer's or regulator's request for engine source or licence text? Is there a duty to give the licence text on request under local law?
- Rests on: F3; note Q6 of the scope (regulator or procurement rules that require a copy or escrow).
- Changes: a support answer script and whether we publish a short "open source" page voluntarily (a founders' call, not a legal duty, ADR-0016 still needs counsel's yes).

### Q7. AGPL and engine changes in the future
If ERPNext or HRMS moves to AGPL-3.0 at a later version (uncertainty 9 in ADR-0074), does AGPL s.13 (network use) require us to offer source to remote users, and what would that notice look like? We read s.13 only from a copy (S4); counsel to read the official text.
- Our reading (UNVERIFIED): s.13 applies to a modified version only; an unmodified engine may still raise a duty; counsel to confirm.
- Changes: the engine-bump check (rule 10), the pin policy, and whether this single exception would become mandatory. Today the register forbids AGPL apps.

## 4. What each answer would change, in one table
| Counsel's answer | Product change | Document change |
|---|---|---|
| Q1 no, Q3 no | None. Zero engine markers on every customer path. | Record the answer in a log; ADR-0016 exception stays unused. |
| Q1 or Q3 yes (text only) | One notices page or footer link on our domain, own brand, wording per Q4. Crawl test allows that one path and string. | New ADR amending ADR-0016; gateway route; i18n strings in Arabic and English; test that planted engine markers elsewhere still fail. |
| Q2 yes for MIT assets | Possible Frappe Framework MIT notice with any such asset. | Register entry; QA-023 rule update. |
| Q5 notice or source offer owed | Contract clauses and contractor terms before G2; no product page. | Checklist row 4 evidence; LEG-010 contract set. |
| Q7 AGPL duty | Pin to GPL versions, or add source link for remote users. | Engine-bump rule and register update. |

## 5. What we are not asking
- Whether GPL-3.0 is enforceable or valid in each market without signature: that is ADR-0074 uncertainty 3, Q8 of the scope (LEG-006).
- Whether hybrid or on-premises delivery is allowed: LEG-017, G5.
- Trademark clearance of our own name: LEG-008.

## 6. Open items for us (not counsel)
- Re-read the MIT text, GPL-3.0 ss.5 and 7, and the Frappe policy pages on the day this goes to counsel (access dates above are 2026-11-27).
- Counsel's answer must be written, per market, and cite official Arabic texts where it relies on a statute (ADR-0074 decision 2).
- This brief makes no decision. The answer is recorded by a founders' log and, if yes, a new ADR.
