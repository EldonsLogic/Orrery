# ADR-0083: Our in-process engine apps are labelled GPL-3.0-or-later, thin, a label only until the IP assignment closes

Status: Proposed
Owner: eldon
Approved by: Eldon, in chat on 2026-12-03 (value GPL-3.0-or-later; label only until LEG-001 and LEG-002 close), recorded in Q-692 on this PR. Accepted on merge.

## Context
[ADR-0074](ADR-0074-gpl-boundary-research-and-narrow-counsel.md) rule 8 says every engine-side app has a decided licence and `app_license` is never "TBD" at G1; `change_engine/hooks.py` still says "TBD". Rule 9 says in-process apps stay thin: only adapters, hooks and fixtures we could publish under GPL-3.0 if we ever had to convey. LEG-021 asks for the decision; its recommendation was "GPL-3.0-compatible and thin", and Q-692 asked for the concrete value. QA-029 (partner) needs one approved list to check against.

Licence facts (our reading, not legal advice):
- The GPL-3.0 text, under "How to Apply These Terms to Your New Programs", gives the notice "either version 3 of the License, or (at your option) any later version" ([gnu.org/licenses/gpl-3.0.txt](https://www.gnu.org/licenses/gpl-3.0.txt), accessed 2026-12-03; CONFIRMED, licence text). Section 14 lets the licence name a proxy for later versions (same file; CONFIRMED).
- Our in-process apps are probably works based on ERPNext once they import its modules (FSF view; WIDELY HELD, no court has adopted it; [gpl-saas-boundary.md](../research/gpl-saas-boundary.md), ADR-0074 uncertainty 2). If we ever convey, they would have to go out under GPL-3.0.
- Whether ERPNext, HRMS and Webshop are "GPL-3.0-only" or "or later" is UNVERIFIED (ADR-0074 uncertainty 8). The "or later" label is therefore safe for our own code only because a GPL-3.0-or-later work can be combined with GPL-3.0-only code under version 3 terms (INFERENCE; counsel to confirm before conveying).
- SPDX has separate identifiers for `GPL-3.0-only` and `GPL-3.0-or-later` ([spdx.org/licenses](https://spdx.org/licenses/), accessed 2026-12-03; UNVERIFIED for the exact page text, identifiers are stable and widely used).

## Decision
1. The approved `app_license` list for our in-process engine apps (`apps/engine/*`, `components/*` that load into the engine process) is exactly one value: **`GPL-3.0-or-later`**. "TBD" is never allowed. QA-029 checks against this list; the licence register records it.
2. **This is a label only, for now.** It grants nobody any right and publishes nothing. Until LEG-001 and LEG-002 (IP assignment) close, the change engine module stays "Proprietary / Founder contribution" in the register. No licence file (LICENSE, `license.txt`, `hooks.py`, package metadata) changes in code under this ADR; QA-029 or its follow-up sets `hooks.py` once the founders say so.
3. Rule 9 stands: proprietary logic stays in external services, so the apps that carry this label are ones we could publish.
4. **Counsel:** not needed for the label, because no copy is conveyed. Counsel stays required before anything that conveys a copy (LEG-017, ADR-0074 decision 5), including whether the label is accurate for each app by then.

## Alternatives rejected
- `GPL-3.0-only`: matches ERPNext only if ERPNext is "only", which is UNVERIFIED; it gives up the option to move to a later GPL version for no benefit to us.
- A permissive GPL-compatible licence (MIT, Apache-2.0): a permissive grant on code that imports ERPNext does not remove the GPL obligation on the combined work when conveyed, and it would hand third parties broader rights over our adapters than rule 9 needs. It also reads as a stronger public promise before the IP assignment closes.
- Proprietary or "TBD": fails rule 8 and QA-029, and contradicts the plan to be able to publish thin apps under the GPL if we ever convey.

## Consequences
- QA-029 has its approved list; LEG-021 can flip to done once this ADR merges and the register is updated (done in this PR).
- No behaviour or file in code changes now. Setting `app_license` in `hooks.py` is a later step after LEG-001 and LEG-002.
- Re-check at every engine bump (ADR-0074 rule 10) and when the ERPNext "only or later" question is answered.

## Supersedes
None.
