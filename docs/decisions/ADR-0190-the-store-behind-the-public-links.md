# ADR-0190: The store behind the public links

Status: Proposed
Owner: eldon
Approved by: pending. Tier 3 (separation of customers): both founders must accept it, and RULES 42 asks for a security review by a different model. Neither founder has answered yet, except for point 4. Written by Claude Opus 5.6.

Plan ID: WEB-061.

## Context
A person with a pay, unsubscribe or accept link has no account and names no company. The gateway has to find out whose link it is, let it work once, and keep a record that holds up later. [ADR-0189](https://github.com/EldonsLogic/Orrery/pull/1197) (Proposed, in PR #1197) is how the page proves itself to the gateway, and what the gateway takes on the page's word. This record is what the gateway does with the call.

The partner said yes to building this piece in `services/gateway` on 2026-12-30 ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)); that is not an answer to this record.

## Decision
1. **PostgreSQL, one store per region**, with a schema of its own (`gateway_public`) next to the budget store's pattern (ADR-0138). Two gateway processes must not both say yes to one link.
2. **The company comes only from the stored link.** No function that the public side may call takes a company. Every record points at its link by ref, company and target together, so the database refuses a record that names another company.
3. **Each call is one transaction with its audit row in it.** No row, no effect, no answer. Rows of the audit, the acceptances and the published texts can only be added. A refused link always gets `unknown`; the reason is in the audit row only.
4. **A second link for the same document may be accepted again, each acceptance its own record.** Eldon, 2026-12-30, Q-844: "Yes, each kept as a record (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8234431486)). What an acceptance starts runs once per ref and version: exactly one record of the two is marked for it.
5. **Two logins that cannot do each other's work.** The public side uses links. The company side makes and withdraws them, publishes texts and reads its own records. Neither has a right on a table, and the store refuses to start with a login that can do more.
6. **Texts, opt-outs and shop addresses are kept in the store**, written ahead of time by the company side, so an acceptance or an opt-out depends on no other service. An opt-out counts from the last click, so an old link still works after a later opt-in.
7. **A call is tried once.** If its answer is lost it may have taken effect; the page shows 503 and the visitor's next try says `used`.

## Open before acceptance (for the partner)
The gateway README allows no live route "until tenant, user and session from verified identity are bound to every audit record". A person with a public link has no user and no session. **How does that rule read here?**
- (a) For these five operations the audit row names the signing key of the page, the request id, the link and the link's company instead (recommended: it is all that is known, and it claims no identity nobody checked).
- (b) The rule stays as it is, and public links wait for a way to identify the person.

Nothing is live until this is answered.

## Alternatives rejected
- Memory in the gateway: two processes would each accept the same link.
- The engine's database: it has no such links, and public traffic would reach it.
- The audit spool (PLT-028) now: it is still being built. The audit table can be forwarded to it later.
- Asking a documents or contacts service during the call: it can be down, and a new version could slip in between its answer and our record.

## Consequences
- Whoever sends mail must ask `opted_out_at` first. No code does yet.
- The audit table grows with every call and has no end date yet; that belongs with the retention rules before go-live.
- The adapter with the checkouts of pay links, and then the signed route and the conformance run, are the next PRs of WEB-061.

## Supersedes
none
