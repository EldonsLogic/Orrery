# ADR-0122: Egypt model calls with highly sensitive details replaced by placeholders (amends Q-880 and Q-881 for Egypt)

Status: Proposed
Owner: eldon
Approved by: Eldon's decision, 2026-12-10 (the coordinator relayed it as "then let's build it", and he approved the OPR-045 row with "Yes, add it"). The partner answered "C" (this change, for all Egyptian customers) on PR #707, 2026-12-10: https://github.com/EldonsLogic/Orrery/pull/707#issuecomment-7587078901. Pending: the RULES 42 security review by a different model, and the founders' review of this text.

## Context
On 2026-12-10, both founders answered Q-880 and Q-881 on PR #677:
- **Q-880:** outside a consented pilot, tenant content never leaves the country.
- **Q-881:** in a consented Egypt pilot, C3 or personal data (PD) does not leave Egypt before a PDPC licence, and only the `redact` transform clears PD.

[ADR-0053](ADR-0053-model-gateway.md) Decision 7 and [model-gateway.md](../architecture/model-gateway.md) section 6 carry those answers. Both are Proposed and owned by the partner.

Under that rule, Egyptian tenants get no AI on their own data, and no PDPC licence is expected soon (Eldon, 2026-12-10). The partner asked that the record name Q-880 as well as Q-881, because option C covers all Egyptian customers, not only consented pilots (#707 review, M2).

## Decision
1. **What is hidden.** For an Egyptian tenant, a model call may leave Egypt before any PDPC licence once only highly sensitive details are hidden. That means national id and passport numbers, bank details, salaries and the legally sensitive categories, each replaced by an opaque placeholder. The real values are put back into the reply. Names and ordinary business details may leave. Limits added since: only AI runs that a person starts in the chat, up to C3, never uploaded files, scans or inbound customer messages ([ADR-0160](ADR-0160-model-call-0-7-0-placeholder-transform.md), Proposed; see Consequences).
2. **Who it applies to.** All Egyptian customers (option C), not only pilots with Q-882 consent. Q-882 consent is not a condition of this route. Whether consent is still recorded for other purposes is not decided here.
3. **How it is done.** The swap and restore step is deterministic code in `services/operate/privacy/placeholder.py` (OPR-045), never a model. Its map is per call, held in memory only, and never logged or sent.
4. **What stays the same.** The rest of Q-880 and Q-881 is unchanged for the other markets, and for anything the step does not hide.

## Alternatives rejected
- A: only pilot customers with signed consent (Q-882). Not chosen by the partner.
- B: keep today's rule until Egyptian counsel confirms. Not chosen. Counsel's answer is still awaited (CMP-019, LEG-022).
- Host the model in Egypt now: no suitable in-country model was found (Eldon, 2026-12-10). An Egypt-hosted endpoint stays possible later under PLT-010.

## Consequences
- **Open before anything is wired, and needing a founder decision:**
  - model-call 0.5.0 with a `placeholder` transform (amending [ADR-0088](ADR-0088-model-call-0-4-0-redact-transform.md), Eldon). Added 2026-12-25: written as model-call 0.7.0 in [ADR-0160](ADR-0160-model-call-0-7-0-placeholder-transform.md) (Proposed), with a recommendation for the next point.
  - How the gateway may accept a placeholder item. It holds neither the map nor the listed values, so it cannot verify the swap. Accepting a caller's label is what Q-881 rejected for `pd_none`, so the founders must decide this knowingly (#707 review, M3; PLT-043, partner). Added 2026-12-31: both founders have answered it, label plus checks, only for AI runs that a person starts in the chat, up to C3 (ADR-0160, questions 1 and 2). ADR-0160 is still Proposed, so nothing is accepted yet.
  - Whether PLT-010 covers an Egypt-hosted endpoint later (partner, not yet answered).
- **Unchanged until then:** the Operate Egypt market gate (`privacy/market.py`) keeps refusing, and the gateway (#698) keeps refusing swapped text as PD. A placeholder item must go through a checked item type, never an Egypt region policy with `pd_may_leave=True`.
- **Wiring rules** (OPR-045, from the #707 review, M4):
  - Order: swap, then the OPR-026 mask, then gateway admission, the model, restore, then link and image filtering.
  - Every block sent to the model goes through `swap` with the same map.
  - Use one new map per call, closed in a `finally`.
  - Restore tool arguments only for tools and fields allowed to receive them.
  - Never add a locals-capturing error reporter on this path.
- **What the provider can still learn:** the class of each hidden value and whether two values are equal. `[[SENSITIVE_1]]` beside a name tells it that person has a sensitive attribute (#707 review, L5).
- **Legal status:** whether placeholder text is still personal data under Law 151/2020 is UNVERIFIED until counsel answers (CMP-019, LEG-022).
- **Partner's documents:** ADR-0053 Decision 7 and model-gateway.md section 6 should point to this ADR when the partner next amends them. This ADR does not edit them.

## Supersedes
None. It amends the answers to Q-880 and Q-881 for Egypt only (see [open-questions.md](../open-questions.md), Q-891).
