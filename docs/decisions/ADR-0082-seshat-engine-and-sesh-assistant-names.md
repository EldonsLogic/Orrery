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
6. Both names join the LEG-008 trademark search (classes 9, 35 and 42) in Saudi Arabia, the UAE, Egypt and Qatar. Neither name appears in customer-facing copy until the LEG-008 check reports on it (see the waiver below); before that they are used only in internal documents and the prototype, never with a registered mark symbol. The BRD-013 screening (`docs/research/brd-013-name-screening.md`) covers Seshna and Sesh only, and its findings for Sesh (live US software registrations, crowded field) are for the partner to weigh when confirming; they are not repeated here. **Seshat has not been screened: no evidence of any search exists (UNVERIFIED).** A Seshat screen is added to LEG-008 and its result is recorded before either name is used.
   **RULES 52 waiver (partner decision, sayegh9, 2026-12-05, on #411):** RULES 52 is waived for Seshat and Sesh, as it was for Seshna, and the squatting and clearance risk is accepted. The waiver carries a condition: no customer-facing use of Seshat or Sesh until the LEG-008 trademark check reports on it.

## Alternatives rejected
- No engine name: leaves "what runs it?" unanswered and invites guesses about the core.
- Naming the core: forbidden by ADR-0016.

## Consequences
- brand.json lists both names (BRD-015).
- Once LEG-008 reports on them (not before), product and marketing copy name the assistant Sesh and the platform Seshat. The i18n catalogues pick this up under the screen rows.
- The trademark search is to cover three names: Seshna, Seshat and Sesh. LEG-008, Q-602 and R-034 currently name Seshna only; extending them is tracked in the follow-up listed in the 2026-12-05 waiver log (those files are outside this PR).

## Supersedes
None.
