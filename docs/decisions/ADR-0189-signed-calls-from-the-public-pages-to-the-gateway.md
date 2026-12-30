# ADR-0189: Signed calls from the public pages to the gateway

Status: Proposed
Owner: eldon
Approved by: pending. Tier 3 (sign-in between two services): both founders must accept it, and RULES 42 asks for a security review by a different model. Neither founder has answered yet. Written by Claude Opus 5.6.

Plan ID: WEB-061.

## Context
The public pages (`web/public`: pay, unsubscribe, accept, storefront) are a project of their own, apart from the app and from the gateway. To act on a link they must ask the gateway. The people who use these pages have no account, so there is no user identity to pass on: the gateway needs another proof that a call comes from our pages. That is a new way of signing in between two services, so RULES 42 asks for a record. Both security reads of [PR #1197](https://github.com/EldonsLogic/Orrery/pull/1197) found it missing. [ADR-0119](ADR-0119-per-purpose-public-link-keys.md) (Proposed) covers the keys that sign the links themselves, not this step.

The partner said yes to building this piece on 2026-12-30 ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)); that is not an answer to this record. The exact wire rules are in the [web/public README](../../web/public/README.md), "Gateway wire rules". The page's half is in PR #1197; the gateway's half is not built, and nothing here is switched on.

## Decision
1. **What is signed.** Every call carries an HMAC-SHA256 over a fixed tag with a version, the key id, the method, the path (which names the operation), the time, a request id and the SHA-256 of the body. The ref, the nonce and everything else a call says are in the body, so nothing can be changed on the way. The host is not signed; point 4 covers that.
2. **Clock window.** The gateway refuses a time more than 60 seconds from its own clock, either way.
3. **Each request id once.** An id is 128 random bits, new for every call. The gateway stores it after the signature has been checked, in one atomic step shared by all instances, and refuses it the second time. It keeps an id for at least 180 seconds, longer than the 120-second window, also when the call fails. This is on top of the single use of a link, keyed on (purpose, ref, nonce).
4. **Key ids and rotation.** The secret is 32 random bytes, never a link key or a rate-limit secret. Each environment has its own, and its key id names the environment. To rotate, the gateway takes the new key id first, the page switches, then the old one goes. After a leak the old one goes at once, and the pages answer 503 until they have the new one.
5. **Answers are not signed.** The page relies on TLS for who answered and repeats its request id, so the answer to another call is refused. Signing answers would protect only against someone who already breaks TLS or runs our gateway. The one answer that sends a person somewhere, the payment address, is also held to the page's own list of payment hosts.
6. **Errors close.** Anything that is not exactly an allowed answer ends in 503 for the visitor and one log line with a reason code and the request id. An outage is never "unknown link" and never "done".

### What the gateway takes on the page's word
The page checks the link (signature, purpose, expiry) and sends only the ref and the nonce, because the port contract keeps the link itself on the page. So the gateway cannot check the link again:
- One secret opens all five operations. Whoever holds it and knows a ref can start a payment session, opt that contact out, read the document's title, or accept the document, with nonces of their own. Single use does not stop this, because a new nonce counts as a new link.
- The id of the key that signed the link (`link_kid`) is what the page says. It helps to list what a leaked link key accepted; it proves nothing against someone who holds this secret.
- What must limit the damage, and is for the gateway's half to build: refs are random (at least 128 bits) and cannot be listed through these calls, a request that names a tenant is refused, and every effect is written to the audit trail in the same transaction.

## Open before acceptance (founders to decide; not decided here)
**Is it enough that the gateway takes the page's word for the link?**
- (a) Yes, as described above (recommended for now: nothing issues links yet, so the gateway has no list to compare with; correctness of the rest does not depend on it).
- (b) No: whoever issues a link stores its nonce with the ref, and the gateway refuses a nonce that was never issued. Safer, because this secret alone could then no longer accept or opt out. It needs the issuer, which no row has built, and it changes the conformance suite, which uses nonces nobody issued.

If (a), the question comes back when the issuer is built and before the first real link is sent.

## Alternatives rejected
- A plain bearer token: one leaked log line could be used again and again.
- Mutual TLS: stronger against a stolen secret, but it depends on hosting that is not chosen. It can be added on top.
- Sending the whole link to the gateway, which checks it again: the link would travel and could be logged in a second place, and the agreed port contract and its suite would change. It stays possible later: the gateway will hold the link keys anyway once it issues links.
- Signing with a link key: one leak would open both the links and the gateway.
- One secret per operation: the same page holds all of them, so whoever gets one gets the rest.

## Consequences
- The gateway's half (WEB-061, next PRs) needs a small shared table of request ids, clocks in step, and the key set.
- The [key runbook](../runbooks/public-link-keys.md) gets the steps of point 4 with the last PR of WEB-061, before go-live.
- Clock drift of more than a minute stops all public pages. The log line shows it as `status_401`.

**What a later change must prove.** A change to the signed text, the window, the key handling or the answers is Tier 3 and needs a new record. It shows that:
- both sides pass the same test vectors, computed outside both programs;
- a changed key id, method, path, time, request id or body is refused, and so is a repeated request, with two gateway instances running;
- every fault still ends in 503 and leaves its log line without a secret, a link or customer data;
- a new version of the signed text gets a new tag, and the old one is refused once both sides have moved;
- the conformance suite passes unchanged through the real client and the real gateway.

## Supersedes
none
