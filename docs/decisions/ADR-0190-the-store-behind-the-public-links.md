# ADR-0190: The store behind the public links

Status: Proposed
Owner: eldon
Approved by: pending. Tier 3 (separation of customers): both founders must accept it, and RULES 42 asks for a security review by a different model. Eldon has answered three questions by button: points 4 and 8, and the audit rule below; the partner has answered the last two (cards 26 and 27). On the record as a whole: Eldon's side said yes on Eldon's general word of 2026-12-30; Eldon has not read it and can change it ([8236369108](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236369108)). The partner, 2026-12-31: "A as recommended for all" ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)), which their side counts as the yes on ADR-0190 as a whole ([review 6573400374](https://github.com/EldonsLogic/Orrery/pull/1202#pullrequestreview-6573400374)). No founder's own read of the text is on record. Written by Claude Opus 5.6.

Plan ID: WEB-061.

## Context
A person with a pay, unsubscribe or accept link has no account and names no company. The gateway has to find out whose link it is, let it work once, and keep a record that holds up later. [ADR-0189](https://github.com/EldonsLogic/Orrery/pull/1197) (Proposed, in PR #1197) is how the page proves itself to the gateway. This record is what the gateway does with the call.

The partner said yes to building this piece in `services/gateway` on 2026-12-30 ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)); that is not an answer to this record.

## Decision
1. **PostgreSQL, one store per region**, with a schema of its own (`gateway_public`) next to the budget store's pattern (ADR-0138). Two gateway processes must not both say yes to one link.
2. **The company comes only from the stored link.** No function that the public side may call takes a company. Every record points at its link by ref, company and target together, so the database refuses a record that names another company.
3. **Each call of the public side and each change by the company side is one transaction with its audit row in it.** No row, no effect, no answer. The company side's two reads (its acceptances, and whether a contact opted out) leave no row. Rows of the audit, the acceptances and the published texts can only be added. A refused link always gets `unknown`; the reason is in the audit row only, apart from the ones in point 8 that the gateway has to hear of. A row names what was done to what: the link and its number, or the document and version that was published, or the shop address and whether it was put up or taken down. Its rows cannot be deleted by either login, so the table itself refuses an identifier of a wrong shape or length, the id of the person or service that acted included, and any action, answer or reason that is not on its fixed lists. The public side can write the words of its own operations only. **What this does not hold back:** an identifier may still be short text of someone's choosing. Per row that is 64 characters of letters, digits, `_` and `-` for the ref, the actor and the document or shop address, 128 characters of anything for a version, and the 32 bytes of a hash. The version and the actor come from the company login only. The number of rows is not limited here either. These are columns of ids, so what fits an id fits them.
4. **A second link for the same document may be accepted again, each acceptance its own record.** Eldon, 2026-12-30, Q-844: "Yes, each kept as a record (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8234431486)). What an acceptance starts runs once per company, document and version, whichever links it was accepted by: exactly one record is marked for it, also when two links are used at the same moment. **A document id stands for one deal:** one text, put to one customer, for one agreement. Terms that go to several customers get a document id for each deal, also when the words are the same, because of all acceptances of one document version only the first starts anything.
5. **Two logins that cannot do each other's work.** The public side uses links. The company side makes and withdraws them, publishes texts and reads its own records. Neither has a right on a table, and the store checks its login at every new connection and refuses to work with one that can do more in this schema. It does not look at other schemas (the budget store's check does not either), so neither login is given rights elsewhere. The company comes from the link only on the public side: the company login works for whichever company its caller names, so that caller has to have verified it. The database does not separate companies by itself (no row-level security), the same limit as ADR-0138 item 7 (Q-922).
6. **What an answer needs is kept in the store.** The company side writes the title and version id of each document and its shop addresses ahead of time, so an acceptance or an opt-out depends on no other service. The full text and its hash are not kept here. An opt-out is written when the visitor clicks and counts from the last click, so an old link still works after a later opt-in. There is one opt-out per contact, for every kind of message.
7. **A call is tried once.** If its answer is lost it may have taken effect; the page shows 503 and the visitor's next try says `used`. A request id serves one operation on one link; at the second claim of an id the caller is told so and must stop.
8. **The store keeps its own list of issued links** and checks every call against it. Eldon, 2026-12-30, on ADR-0189: "Server checks its own list (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235478461)); the partner, 2026-12-31: "A as recommended for all" ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667), card 26). The store makes the ref and the link number (72 random bits) itself, tells them once to whoever signs the link, and keeps the number only as a hash. A number that was not issued with that ref is refused like any other bad link, in the transaction of the effect, and the database cannot hold an acceptance or an opt-out for it. Showing a document's text is checked by ref only, because the page sends no number there. The page checks a link's signature before it calls, so three things mean that a key has leaked, or that whoever signs links did not use what the store gave: a ref that was never made, a number that was not issued with its ref, whatever else is wrong with the link (withdrawn, expired, of another kind), and a ref of a link of another kind. The store tells the gateway which one it is together with the answer, and the gateway raises an alert for each that names the ref, also when only the document's text is asked for; the page still gets `unknown`. **A real link of a contact or company that was removed raises none of them:** people click on old mail for years. Removing a link leaves a mark of its ref and number, both as a hash, and the day; it names no one. A call with both gets `unknown` and a log line. A made-up number on a removed ref still raises the alert. The mark does not hold the kind of the link.
9. **An unsubscribe link cannot be made short or withdrawn.** The store sets its life itself, ten days more than the ten years of the page's link, and refuses the company side's request to withdraw one: an expired or withdrawn link would show "done" and store no opt-out. One that was made by mistake can only be taken back by the owner of the tables.
10. **Checkouts are counted per company and invoice, and every link of the invoice shares them.** Counted per link, two links for one invoice would give two checkouts, and the customer could pay twice. A new one is made only when the last one has expired, or when the payments service says that it ended it: the amount changed, for example after a part payment, and it is certain that no money can come in on the old one. After an error or a late answer the gateway keeps asking for the same checkout, because that one may be payable. **An invoice that is stuck until a person looks is the safe side, two checkouts that can both be paid are not:** when the same checkout fails for the second time in a row, `public_links_checkout_stuck` goes out. The person looks at it in the payments service. If payers cannot pay with it, they end it there, and the next click opens a new one; if the service was only down, the checkout stays. Nobody has to touch the tables. Any answer for the checkout sets the count back, so one failure after a call that worked tells no one. The alert goes out once, also when several calls fail at the same moment, and then at most once a day for as long as the checkout still fails, so that a person who missed it hears again. After the checkout has worked, two new failures count from the start. One that could not be sent is tried again at the next failure a minute later or more. When a checkout and the one that replaces it both turn out to be over within one click, the alert goes out at once, at every such click: each time it is about new checkouts. Whether `ended` is true only the payments service can know, so this holds as far as that service keeps to `ports.py`; none exists yet. The payments service works out the amount and says whether the invoice is paid; the gateway never does. The store tells the gateway the company and the invoice, because the payments service is asked by them, and an answer for any other company, invoice or checkout is refused and raises an alert. The page gets neither.
11. **The payments contract says what the payments service owes us.** [connector-payments.md](../../contracts/connector-payments.md) 0.2.0, section 3.1: the state answer (`open`, `pending`, `paid`, `ended`), what a new key does with the invoice's older checkouts, what a key whose amount has changed gets, and what `ended` promises: no money can come in any more on that checkout. `ports.py` uses the same words. Section 3.1 is new, and for this call without an amount it also changes two rules of section 3: what a reused key gets when the amount has changed, and which older sessions are ended before a new checkout. Nothing in the repository implements the payments service yet, so nothing breaks; the schema stays as it is. A real service has to pass the cases of `AmountTests` before a real pay link goes out, because nothing on our side can tell a wrong `ended` from a true one. As they stand they drive a stand-in. The harness for a real service is still to be written, and it also has to check that `ended` stays `ended` for the same key, and that a checkout can no longer be paid after 24 hours. The gateway itself refuses only an `expires_at` more than 24 hours and 5 minutes away, like any malformed answer.

## Open before a real pay link goes out (for both founders)
**Who submits a checkout that a payer opens from a pay link?** Row AP-PAY-01 says that a person at the company does, within a limit, and that the approval binds the amount. Here the payer clicks, and the amount is worked out at that moment. The answers and what follows from each are in [Q-1035](../open-questions.md). This record decides nothing about it, and **no real pay link goes out before both founders have answered.**

## The audit rule for a person with no account (answered by both founders)
The gateway README allows no live route "until tenant, user and session from verified identity are bound to every audit record". A person with a public link has no user and no session. **How does that rule read here?**
- (a) For these operations the audit row names the signing key of the page, the request id, the link and the link's company instead (recommended: it is all that is known, and it claims no identity nobody checked).
- (b) The rule stays as it is, and public links wait for a way to identify the person.

Eldon, by button, 2026-12-30: "Yes, name the link (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235490963)), which is (a). He was told that such a row proves that this link was used and not who used it. The partner, 2026-12-31: "A as recommended for all" ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667), card 27), which their side lists as the answer to this paragraph ([review 6573818289](https://github.com/EldonsLogic/Orrery/pull/1208#pullrequestreview-6573818289)). Nothing is live before both founders have accepted this record.

## Alternatives rejected
- Memory in the gateway: two processes would each accept the same link.
- The engine's database: it has no such links, and public traffic would reach it.
- The audit spool (PLT-028) now: it is still being built. The audit table can be forwarded to it later.
- Asking a documents or contacts service during the call: it can be down, and a new version could slip in between its answer and our record.

## Consequences
- How to make the two logins, and how to take the whole schema out again, is written at the top of the migration.
- Whoever builds the part that signs links must take the ref and the link number from `issue_link`. No real link is sent before that.
- Whoever sends mail must ask `opted_out_at` first. No code does yet.
- Whoever publishes texts makes a document id for each deal. The store cannot see when one id is used for several.
- The store marks which acceptance starts things and does not know whether they were started. Whoever builds that part needs a list of marked acceptances that were not acted on yet, or a crash in between goes unseen.
- WEB-058 asks for a hash of the text and a link to the full text with each acceptance. Both are added with that row, before a real accept link is sent.
- The migration closes the database to every login that is not named in it, as the budget store's does (ADR-0138 item 10).
- Six alerts have to reach a person before a real link is sent: `public_links_number_not_issued`, `public_links_ref_not_issued`, `public_links_other_kind`, `public_links_unsubscribe_unknown`, `public_links_payments_mismatch` and `public_links_checkout_stuck`. Today they are error lines in the gateway's log.
- No payments service stands behind the checkouts yet; the tests use a synthetic one. Whoever builds it (row DSC-023) keeps to section 3.1 of the payments contract, `ended` above all, and writes the harness that runs the cases of `AmountTests` against it (point 11).
- **A withdrawn link or a removed company ends no checkout at the payments service.** A payer who has the hosted page open can pay until it expires, 24 hours at most by the contract. If that must not happen, end the checkout there as well.
- One failure that no second click follows raises no alert: the payer saw 503, and the gateway's log has a line for it. Whoever hosts the gateway watches how many such lines come. A search for them on a clock would need a job that does not exist.
- The other alerts go out at every such call, because each names a link that a person has to look at. Whatever brings them to a person puts those with the same name and ref together.
- The gateway cannot cut off a payments service that takes longer than the time it was given. The contract forbids it, and the adapter lets only so many calls wait for it at once (`most_waiting`).
- Migrations 0002 and 0003 go in with the public links stopped, because the code before them and after them does not work with the other's database. The order and the way back are at the top of 0002.
- The signed route is `services/gateway/public_links/route.py`. The conformance suite of WEB-057 runs unchanged over the page's client, that route and PostgreSQL in `services/gateway/tests/test_web_061_route_postgres.py`. No service hosts the route yet; what a host has to do is a list in the [runbook](../runbooks/public-gateway-keys.md).

## How long rows stay, and how to remove one contact or one company
**No end date is set yet.** The audit table grows with every call, also with each shop address a visitor tries. Before go-live it needs the flood limit of WEB-055 and an end date per table from the retention rules. Only request ids go by themselves, at the first call that comes ten minutes later. The marks of removed links carry the day of the removal; one is of no use once the page itself refuses the link, ten years after it was signed at the latest.

Neither login can delete anything. Until a procedure of its own with its own record exists, which go-live needs, the owner of the tables does it by hand, each in one transaction, after `SET LOCAL ROLE gateway_public_owner`. `RemovedTests` runs both as they stand here.

One contact, only when the company has removed the contact too, because the opt-out is forgotten with it:
```sql
DELETE FROM gateway_public.opt_out WHERE tenant_id = '<company>' AND contact_id = '<contact>';
DELETE FROM gateway_public.issued i USING gateway_public.link l
  WHERE i.ref = l.ref AND l.tenant_id = '<company>' AND l.kind = 'unsubscribe' AND l.target_id = '<contact>';
DELETE FROM gateway_public.link WHERE tenant_id = '<company>' AND kind = 'unsubscribe' AND target_id = '<contact>';
```
The audit rows stay. They hold the ref and the hash of the number, which then lead to no one. The mark of each link (point 8) writes itself.

An old unsubscribe link of a removed contact shows "done", stores no opt-out and tells no one. That is right only as long as nobody sends to that person. If they come back as a new contact, the mail they get then has a link of its own; the old one does not stop it.

One company, after an export of what the law asks to keep. First end its checkouts at the payments service, because the rows that know them go too: `SELECT invoice_id, idempotency_key, checkout_id FROM gateway_public.pay_session WHERE tenant_id = '<company>' AND ended_at IS NULL AND coalesce(expires_at > now(), true)` lists the ones that may still be payable; one without a `checkout_id` never answered, and the payments service finds it by its key. The rows of visits to its shop addresses go first: while an address was down, they name the address and no company, and a visit after the removal leaves such a row again. The three tables that only take new rows are opened and closed again in the same transaction:
```sql
ALTER TABLE gateway_public.acceptance DISABLE TRIGGER only_added;
ALTER TABLE gateway_public.document_revision DISABLE TRIGGER only_added;
ALTER TABLE gateway_public.audit DISABLE TRIGGER only_added;
DELETE FROM gateway_public.audit WHERE tenant_id = '<company>' OR (action = 'storefront'
  AND subject IN (SELECT slug FROM gateway_public.storefront WHERE tenant_id = '<company>'));
DELETE FROM gateway_public.seen_request WHERE split_part(used_for, ' ', 2) IN (
  SELECT slug FROM gateway_public.storefront WHERE tenant_id = '<company>'
  UNION ALL SELECT ref FROM gateway_public.link WHERE tenant_id = '<company>');
DELETE FROM gateway_public.opt_out WHERE tenant_id = '<company>';
DELETE FROM gateway_public.acceptance WHERE tenant_id = '<company>';
DELETE FROM gateway_public.pay_session WHERE tenant_id = '<company>';
DELETE FROM gateway_public.issued i USING gateway_public.link l WHERE i.ref = l.ref AND l.tenant_id = '<company>';
DELETE FROM gateway_public.link WHERE tenant_id = '<company>';
DELETE FROM gateway_public.document WHERE tenant_id = '<company>';
DELETE FROM gateway_public.document_revision WHERE tenant_id = '<company>';
DELETE FROM gateway_public.storefront WHERE tenant_id = '<company>';
ALTER TABLE gateway_public.acceptance ENABLE TRIGGER only_added;
ALTER TABLE gateway_public.document_revision ENABLE TRIGGER only_added;
ALTER TABLE gateway_public.audit ENABLE TRIGGER only_added;
```
If only the audit rows are kept, leave their three statements out. Those rows name the company, its documents and the people or services that acted for it.


## Supersedes
none
