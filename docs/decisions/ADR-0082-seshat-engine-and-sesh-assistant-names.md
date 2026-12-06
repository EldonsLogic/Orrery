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
6. Both names join the LEG-008 trademark search (classes 9, 35 and 42) in Saudi Arabia, the UAE, Egypt and Qatar. The waiver below allows no customer-facing use of either name until the LEG-008 check reports on it; before that they are used only in internal documents and the prototype, never with a registered mark symbol. **This is not true of the repo today:** on `main` (checked 2026-12-06 at `5178fa89`) the marketing site under `web/marketing` already uses "Sesh" in about 55 files and 318 lines (pages, message catalogues, the `SeshDemo` component). That copy breaches the waiver condition until the founders decide to remove it or to record a named exception, which the partner must confirm (open question Q-602). `SITE_PUBLIC` is `false` (every page is noindex), but whether the pages are deployed and reachable is UNVERIFIED. This PR changes none of that copy. The BRD-013 screening (`docs/research/brd-013-name-screening.md`) covers Seshna and Sesh only, and its findings for Sesh (live US software registrations, crowded field) are for the partner to weigh when confirming; they are not repeated here. **Seshat has not been screened: no evidence of any search exists (UNVERIFIED).** A Seshat screen is added to LEG-008 and its result is recorded before either name is used.
   **RULES 52 waiver (partner decision, sayegh9, 2026-12-05, on #411):** RULES 52 is waived for Seshat and Sesh, as it was for Seshna, and the squatting and clearance risk is accepted. The waiver carries a condition: no customer-facing use of Seshat or Sesh until the LEG-008 trademark check reports on it.

## Alternatives rejected
- No engine name: leaves "what runs it?" unanswered and invites guesses about the core.
- Naming the core: forbidden by ADR-0016.

## Consequences
- brand.json lists both names (BRD-015).
- Once LEG-008 reports on them (not before), product and marketing copy name the assistant Sesh and the platform Seshat. The i18n catalogues pick this up under the screen rows.
- The trademark search is to cover three names: Seshna, Seshat and Sesh. LEG-008, Q-602 and R-034 named Seshna only; this PR extends them to all three names.

## Supersedes
None.
