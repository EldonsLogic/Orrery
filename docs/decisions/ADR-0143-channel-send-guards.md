# ADR-0143: Outbound channel guards: adopt design section 13, and what is owed before the first real adapter

Status: Proposed
Owner: eldon
Approved by: pending (Eldon: accepts section 13 for this slice with the conditions in this record, 2026-12-24, PR #918; it stays Proposed until an AI of a different maker has reviewed it, his rule of 2026-12-05; partner sayegh9: yes to this record as written, "C. A", 2026-12-24, [PR #918](https://github.com/EldonsLogic/Orrery/pull/918#issuecomment-8031115894), which leaves the status as it is)

## Context
The send guards of OPR-015 (PR #918) touch tenancy (places in flight per company) and compliance (the plain phone number reaches the adapter), so RULES 42 asks for an ADR. The partner's side asked for a short one in the round 1 review of PR #918 (coordinator's choice under the partner's overnight delegation, 2026-12-24, to be confirmed by the partner).

## Decision
[Section 13 of opr-015-messaging-channel](../product/opr-015-messaging-channel.md) is adopted as it stands. It is the record of the hosts, redirects, address checks, unknown outcome and places per company.

Before the first real adapter is connected, or `push_enabled` or `whatsapp_enabled` is switched on, the following is in place:

| Owed | Who |
|---|---|
| A durable, shared `ClaimStore` with a parallel-send test; its `claim` raises only when nothing was written; it keeps the attempt id with each claim, so that `release` removes only that attempt's own claim, also when it is repeated or follows a `claim` that was cut off; a claim that could not be given back is reported. Built 2026-12-24 ([ADR-0151](ADR-0151-channel-stores-and-phone-link.md)); a `claim` that raised after it was written is given back by its attempt id | Eldon (OPR-015) |
| Per-host answer: the reviewed list of push hosts and the store behind `SendGuards` (the store is built 2026-12-24, ADR-0151; its list is empty, which refuses every push) | both founders decide, Eldon builds (OPR-015) |
| Redirects: each adapter has a test against a redirecting server | Eldon (OPR-015) |
| Address checks: each adapter refuses a host that resolves to a loopback, private or link-local address | Eldon (OPR-015) |
| Unknown outcome: each adapter has timeouts shorter than the limit, passes the idempotency key on and raises every timeout and lost connection as `TimeoutError`. Since 2026-12-25 every error counts as an unknown outcome except `NotSent` ([ADR-0151](ADR-0151-channel-stores-and-phone-link.md) item 3), so each adapter shows with a test that it raises `NotSent` only when the message is certainly not out | Eldon (OPR-015) |
| Places per company: the event-stream wiring delivers a refused event again, to one caller at a time, and does not take a `duplicate` heard while the first call is running as final; 10 of 50 places per company is a placeholder, measured before the first real adapter; the founders then confirm or change it | Eldon (OPR-015), both founders |
| Metering: which audit data it trusts, and how an unknown send is compared with the provider's bill | Eldon (OPR-015, PLT-039) |
| Stores, clock, alert and adapter are safe to call from the send thread, and take nothing from a `ContextVar` | Eldon (OPR-015) |

The other items section 13 lists as owed (design approval, Arabic read by a native reader, the event contract) keep their own wording there.

## Alternatives rejected
- Section 13 alone in place of an ADR: RULES 42 asks for an ADR.
- A longer ADR that repeats section 13: two texts would drift apart.

## Consequences
A real adapter or a switched-on flag waits for the table above and for this ADR to be Accepted. Acceptance waits for a review by an AI of a different maker.

## Supersedes
none.
