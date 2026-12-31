# ADR-0189: Signed calls from the public pages to the gateway

Status: Proposed
Owner: eldon
Approved by: pending. Tier 3 (sign-in between two services): both founders must accept it, and RULES 42 asks for a security review by a different model. Both founders have answered the question of point 7. On the record as a whole: Eldon's side said yes on Eldon's general word of 2026-12-30; Eldon has not read it and can change it ([8236369108](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236369108)). The partner, 2026-12-31: "A as recommended for all" ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)), which their side lists as "ADR-0189, after the small wording fixes" and calls "the yes on ADR-0189" ([8250132035](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250132035)). No founder's own read of the text is on record. Written by Claude Opus 5.6.

Plan ID: WEB-061.

## Context
The public pages (`web/public`: pay, unsubscribe, accept, storefront) are a project of their own, apart from the app and from the gateway. To act on a link they must ask the gateway. The people who use these pages have no account, so there is no user identity to pass on: the gateway needs another proof that a call comes from our pages. That is a new way of signing in between two services, so RULES 42 asks for a record. Both security reads of [PR #1197](https://github.com/EldonsLogic/Orrery/pull/1197) found it missing. [ADR-0119](ADR-0119-per-purpose-public-link-keys.md) (Proposed) covers the keys that sign the links themselves, not this step.

The partner said yes to building this piece on 2026-12-30 ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)); that is not an answer to this record. The exact wire rules are in the [web/public README](../../web/public/README.md), "Gateway wire rules". The page's half is in PR #1197, the gateway's half in the last PR of WEB-061 (`services/gateway/public_links/route.py`). Nothing here is switched on.

## Decision
1. **What is signed.** Every call carries an HMAC-SHA256 over a fixed tag with a version, the key id, the method, the path (which names the operation), the time, a request id and the SHA-256 of the body. The ref, the nonce and everything else a call says are in the body, so nothing can be changed on the way. The host is not signed; point 4 covers that.
2. **Clock window.** The gateway refuses a time more than 60 seconds from its own clock, either way.
3. **Each request id once.** An id is 128 random bits, new for every call. The gateway stores it after the signature has been checked, in one atomic step shared by all instances, and refuses it the second time. It keeps an id for at least 180 seconds, longer than the 120-second window, also when the call fails. This is on top of the single use of a link, keyed on (purpose, ref, nonce).
4. **Key ids and rotation.** The secret is 32 random bytes, never a link key or a rate-limit secret. Each environment has its own, and its key id names the environment. The page uses a key only in a deploy of the kind that name fits: a name that starts with `prod` on production only, any other on a preview only, and none where the deploy does not say what it is. The production values are set for production only. To rotate, the gateway takes the new key id first, the page switches, then the old one goes. After a leak the new one takes the place of the old one in one change, and the pages answer 503 until they have it too.
5. **Answers are not signed.** The page relies on TLS for who answered and repeats its request id, so the answer to another call is refused. Signing answers would protect only against someone who already breaks TLS or runs our gateway. The one answer that sends a person somewhere, the payment address, is also held to the page's own list of payment hosts.
6. **Errors close.** Anything that is not exactly an allowed answer ends in 503 for the visitor and one log line with a reason code and the request id. An outage is never "unknown link" and never "done".
7. **The gateway checks the link against its own list.** Eldon, by button, 2026-12-30: "Server checks its own list (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235478461)). The partner, 2026-12-31: "A as recommended for all" ([8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667), cards 26, 47 and 58; the question itself is card 26, [review 6573818289](https://github.com/EldonsLogic/Orrery/pull/1208#pullrequestreview-6573818289)). Whoever issues a link stores its ref, purpose, link number (the nonce, as a hash), expiry and withdrawal. The gateway refuses a call whose ref or nonce it did not issue together, or for another purpose, or that has expired or was withdrawn. The check is in the transaction of the effect, and the answer is `unknown` for all of them.

### What the gateway checks, and what it still takes on the page's word
The page checks the link's signature, purpose and expiry and sends the ref and the nonce, because the port contract keeps the link itself on the page. With point 7 the secret of this record is not enough to act: whoever holds it and knows a ref can no longer pay, accept or opt a contact out with a nonce of their own. What is left:
- Whoever holds the secret and also has a real link can use that link, as anyone who has the link can.
- `accept-document` carries only the ref, so the secret and a ref are enough to read that document's title.
- The id of the key that signed the link (`link_kid`) is what the page says. It helps to list what a leaked link key accepted; it proves nothing against someone who holds this secret.
- What must limit the damage, and is for the gateway's half to build: refs are random (at least 128 bits) and cannot be listed through these calls, a request that names a tenant is refused, and every effect is written to the audit trail in the same transaction.

What follows from point 7: no real link is sent before the check and the part that issues links are both in. The issuer gets the ref and the nonce from the gateway's list and signs the link with them. `signToken` (`web/public/src/tokens.mjs`) as PR #1197 has it makes a nonce of its own, and the gateway would refuse such a link; the last PR of WEB-061 (#1205) changes it to take the gateway's nonce and to sign nothing without one. The gateway's run of the conformance suite has to put the suite's link numbers in the list first, and gets a test of its own for a number nobody issued.

## Open before acceptance
Both founders must accept this record. The question of point 7 is answered by both.

## Alternatives rejected
- Taking the page's word for the link (chosen by neither founder, point 7): nothing more to build, but this secret alone could then accept a document or opt a contact out, with a nonce made up on the spot. Single use does not stop that, because a new nonce counts as a new link.
- A plain bearer token: one leaked log line could be used again and again.
- Mutual TLS: stronger against a stolen secret, but it depends on hosting that is not chosen. It can be added on top.
- Sending the whole link to the gateway, which checks it again: the link would travel and could be logged in a second place, and the agreed port contract and its suite would change. It stays possible later: the gateway will hold the link keys anyway once it issues links.
- Signing with a link key: one leak would open both the links and the gateway.
- One secret per operation: the same page holds all of them, so whoever gets one gets the rest.

## Consequences
- The gateway keeps the request ids in the store of [ADR-0190](ADR-0190-the-store-behind-the-public-links.md). Its host has to hand the route its key set, which takes only key ids of its own environment, and to do what the list in the [runbook](../runbooks/public-gateway-keys.md) says.
- The steps of point 4 are in the [runbook of this secret](../runbooks/public-gateway-keys.md).
- A validly signed link whose ref or number is not on the list, or whose ref belongs to a link of another kind, raises an alert at the gateway, one for each of the three reasons, because a key may have leaked. The page still gets `unknown`.
- Clock drift of more than a minute stops all public pages. The log line shows it as `status_401`.

**What a later change must prove.** A change to the signed text, the window, the key handling or the answers is Tier 3 and needs a new record. It shows that:
- both sides pass the same test vectors, computed outside both programs;
- a changed key id, method, path, time, request id or body is refused, and so is a repeated request, with two gateway instances running;
- every fault still ends in 503 and leaves its log line without a secret, a link or customer data;
- a new version of the signed text gets a new tag, and the old one is refused once both sides have moved;
- the conformance suite passes unchanged through the real client and the real gateway.

## Supersedes
none
