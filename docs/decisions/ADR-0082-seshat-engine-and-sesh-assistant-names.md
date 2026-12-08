# ADR-0082: Seshat for the engine, Sesh for the AI assistant

Status: Proposed
Owner: eldon
Approved by: Eldon, final founder decision of 2026-11-27 (in session); partner to confirm on this PR

## Context
Customers, investors and partners ask what powers Seshna. ADR-0016 keeps the underlying open-source core invisible, so it is never named in customer copy. The product also needs a name for its AI assistant, the chat a person talks to.

## Decision
1. **Seshat** is the public name of Seshna's platform engine: the layer that turns a Blueprint into a running business system, including compilation, components, country packs, the approval floor and the engine adapter. Seshat is what we name when asked "what runs Seshna?".
2. **Sesh** is the name of the AI assistant, in the product (for example "Ask Sesh") and in marketing.
3. Both names follow the Seshna rules (ADR-0066). They are written in Latin letters only, never in Arabic script and never translated. In Arabic text they sit inside a bidi isolate (`<bdi>` in HTML; the equivalent isolate characters or the i18n library's isolation in push, WhatsApp, email and PDF, RULES 37).
4. **Naming convention.** "Engine" means two things in our documents: Seshat (the platform layer, customer-visible by design) and the open-source core in AGENTS.md and `apps/engine/`. Internal documents keep "engine" for the core; customer copy says "Seshat" or "the Seshna platform". "Seshat" is never applied to the core, its apps or its errors. Seshat copy must not suggest the core is our own work; if unsure, it goes on the counsel list.
5. **The underlying open-source core stays unnamed** in anything customer-facing (ADR-0016 is unchanged). Seshat is our layer and our name, not a rename of the core. Whether the core may be named to investors under NDA during due diligence stays a founders' question.
6. Both names join the LEG-008 trademark search (classes 9, 35 and 42) in Saudi Arabia, the UAE, Egypt and Qatar. Before the LEG-008 check reports on all three names there is no public launch and no paid promotion that uses Sesh or Seshat, and they are never used with a registered mark symbol. Pre-launch copy may use them on an unpublished or access-controlled site; `SITE_PUBLIC` stays `false` until LEG-008 reports (WEB-044 is the switch).
   **Existing use (checked 2026-12-06):** on `main` (`5178fa89`) the marketing site under `web/marketing` already uses "Sesh" in about 55 files and 318 lines (pages, message catalogues, the `SeshDemo` component). It came in with WEB-040 (`1401e035`, `78e6274d`), before the waiver. `SITE_PUBLIC` is `false`, so every page is noindex and `robots.txt` disallows all; that is an indexing control, not access control, and it does not show the site is unpublished. `web/marketing/vercel.json` enables Git deployments, and the Vercel bot's comments on pull requests (for example #411, checked 2026-12-07) list preview deployments of the marketing site. **Observed 2026-12-07 (partner, on #411) and rechecked 2026-12-08:** `https://seshna-marketing.vercel.app/en/` returns HTTP 200 without authentication and shows the "Sesh" copy (noindex only); the branch preview deployments are behind Vercel SSO; `https://orrery-marketing.vercel.app/` returns HTTP 404. The partner's allowance (below) holds only while the copy is on an unpublished or access-controlled site, so **the pre-launch condition is currently unmet** until access to that deployment is restricted or the copy is removed. **Founder-accepted risk (partner, sayegh9, 2026-12-08, on #411):** "The \"Sesh\" text on the public website (#411): Accept the exposure until the lawyers clear the name." The publicly reachable "Sesh" copy may therefore stay as it is; the accepted exposure ends when LEG-008 clears the name (the clearing condition), or earlier if the founders restrict access or remove the copy (Q-602). This PR changes none of that copy. BRD-015 (which includes the former WEB-060) includes the planned catalogue entry for the assistant name, not yet built, so that a rename after LEG-008 is one change.
   The BRD-013 screening (`docs/research/brd-013-name-screening.md`) covers Seshna and Sesh only; its findings for Sesh (live US software registrations, crowded field) are for the partner to weigh and are not repeated here. **Seshat has not been screened: no evidence of any search exists (UNVERIFIED).** A Seshat screen is added to LEG-008 and its result is recorded before either name is launched publicly.
   **RULES 52 waiver (partner decision, sayegh9, 2026-12-05, on #411):** RULES 52 is waived for Seshat and Sesh, as it was for Seshna, and the squatting and clearance risk is accepted. **Condition, amended by the partner on 2026-12-06 ("answer as recommended", option B, on #411):** no public launch and no paid promotion that uses Sesh or Seshat before the LEG-008 check reports on all three names. This replaces the earlier condition of no customer-facing use before LEG-008 reports.

## Alternatives rejected
- No engine name: leaves "what runs it?" unanswered and invites guesses about the core.
- Naming the core: forbidden by ADR-0016.

## Consequences
- brand.json lists both names (BRD-015).
- Pre-launch copy may name the assistant Sesh and the platform Seshat; any public launch waits for LEG-008 (Decision 6). The i18n catalogues pick this up under the screen rows.
- Founder-accepted risk (partner, 2026-12-08, on #411): the "Sesh" text on the publicly reachable marketing deployment stays exposed until LEG-008 clears the name; if LEG-008 does not clear it, the copy is renamed through the planned catalogue entry. No public launch or paid promotion before LEG-008 reports still holds.
- The trademark search is to cover three names: Seshna, Seshat and Sesh. LEG-008, Q-602 and R-034 named Seshna only; this PR extends them to all three names.

## Supersedes
None.
