# ADR-0190: The store behind the public links

Status: Proposed
Owner: eldon
Approved by: pending. Tier 3 (separation of customers): both founders must accept it, and RULES 42 asks for a security review by a different model. Neither founder has accepted it. Eldon has answered three questions: points 4 and 8, and the open one below. Written by Claude Opus 5.6.

Plan ID: WEB-061.

## Context
A person with a pay, unsubscribe or accept link has no account and names no company. The gateway has to find out whose link it is, let it work once, and keep a record that holds up later. [ADR-0189](https://github.com/EldonsLogic/Orrery/pull/1197) (Proposed, in PR #1197) is how the page proves itself to the gateway. This record is what the gateway does with the call.

The partner said yes to building this piece in `services/gateway` on 2026-12-30 ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)); that is not an answer to this record.

## Decision
1. **PostgreSQL, one store per region**, with a schema of its own (`gateway_public`) next to the budget store's pattern (ADR-0138). Two gateway processes must not both say yes to one link.
2. **The company comes only from the stored link.** No function that the public side may call takes a company. Every record points at its link by ref, company and target together, so the database refuses a record that names another company.
3. **Each call is one transaction with its audit row in it.** No row, no effect, no answer. Rows of the audit, the acceptances and the published texts can only be added. A refused link always gets `unknown`; the reason is in the audit row only, apart from the one in point 8 that a person has to hear of. A row names what was done to what: the link and its number, or the document and version that was published, or the shop address and whether it was put up or taken down. The table itself refuses an identifier or a word of a wrong shape or length, because its rows cannot be deleted.
4. **A second link for the same document may be accepted again, each acceptance its own record.** Eldon, 2026-12-30, Q-844: "Yes, each kept as a record (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8234431486)). What an acceptance starts runs once per company, document and version, whichever links it was accepted by: exactly one record is marked for it, also when two links are used at the same moment. **A document id stands for one deal:** one text, put to one customer, for one agreement. Terms that go to several customers get a document id for each deal, also when the words are the same, because of all acceptances of one document version only the first starts anything.
5. **Two logins that cannot do each other's work.** The public side uses links. The company side makes and withdraws them, publishes texts and reads its own records. Neither has a right on a table, and the store checks its login at every new connection and refuses to work with one that can do more.
6. **Texts, opt-outs and shop addresses are kept in the store**, written ahead of time by the company side, so an acceptance or an opt-out depends on no other service. An opt-out counts from the last click, so an old link still works after a later opt-in.
7. **A call is tried once.** If its answer is lost it may have taken effect; the page shows 503 and the visitor's next try says `used`. A request id serves one operation on one link; at the second claim of an id the caller is told so and must stop.
8. **The store keeps its own list of issued links** and checks every call against it. Eldon, 2026-12-30, on ADR-0189: "Server checks its own list (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235478461)); the partner's answer is owed. The store makes the ref and the link number (72 random bits) itself, tells them once to whoever signs the link, and keeps the number only as a hash. A number that was not issued with that ref is refused like any other bad link, in the transaction of the effect, and the database cannot hold an acceptance or an opt-out for it. Showing a document's text is checked by ref only, because the page sends no number there. The page checks a link's signature before it calls, so a number that was not issued means that a key has leaked, or that whoever signs links did not use the store's number. The store tells the gateway this one reason together with the answer, and the gateway raises an alert that names the ref; the page still gets `unknown`.
9. **An unsubscribe link cannot be made short.** The store sets its life itself, ten days more than the ten years of the page's link: an expired one would show "done" and store no opt-out.
10. **Checkouts are counted per company and invoice, and every link of the invoice shares them.** Counted per link, two links for one invoice would give two checkouts, and the customer could pay twice. A new one is made only when the last one has expired. The payments service works out the amount and says whether the invoice is paid; the gateway never does. The store tells the gateway the company and the invoice, because the payments service is asked by them, and an answer for any other company, invoice or checkout is refused and raises an alert. The page gets neither.

## Open before acceptance (for the partner)
The gateway README allows no live route "until tenant, user and session from verified identity are bound to every audit record". A person with a public link has no user and no session. **How does that rule read here?**
- (a) For these five operations the audit row names the signing key of the page, the request id, the link and the link's company instead (recommended: it is all that is known, and it claims no identity nobody checked).
- (b) The rule stays as it is, and public links wait for a way to identify the person.

Eldon, by button, 2026-12-30: "Yes, name the link (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235490963)), which is (a). He was told that such a row proves that this link was used and not who used it. The partner's answer is owed, and nothing is live before it.

## Alternatives rejected
- Memory in the gateway: two processes would each accept the same link.
- The engine's database: it has no such links, and public traffic would reach it.
- The audit spool (PLT-028) now: it is still being built. The audit table can be forwarded to it later.
- Asking a documents or contacts service during the call: it can be down, and a new version could slip in between its answer and our record.

## Consequences
- How to make the two logins, and how to take the whole schema out again, is written at the top of the migration.
- Whoever builds the part that signs links must take the ref and the link number from `issue_link`. No real link is sent before that.
- Whoever sends mail must ask `opted_out_at` first. No code does yet.
- The audit table grows with every call and has no end date yet; that belongs with the retention rules before go-live.
- Whoever publishes texts makes a document id for each deal. The store cannot see when one id is used for several.
- Three alerts have to reach a person before a real link is sent: `public_links_number_not_issued`, `public_links_unsubscribe_unknown` and `public_links_payments_mismatch`. Today they are error lines in the gateway's log.
- No payments service stands behind the checkouts yet; the tests use a synthetic one.
- The signed route and the conformance run are the next PR of WEB-061.

## Supersedes
none
