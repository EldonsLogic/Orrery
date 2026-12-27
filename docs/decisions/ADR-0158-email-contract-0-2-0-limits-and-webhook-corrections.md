# ADR-0158: Email contract 0.2.0: warm-up stops campaigns only, a part of the daily caps is closed to them, and two corrections of the webhook section

Status: Proposed
Owner: eldon
Approved by: pending; the answers below are answers to questions, no approval of this ADR and no read of the PR. Decisions 4, 6, 7 and 8 (Q-942, Q-944, Q-973): Eldon, 2026-12-27 (about 23:14Z on 2026-12-26): "Yes to all 10" to "Do these ten points on email and invites stand as recommended?" ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106048649)), rows 1, 2 and 8. Decision 10 (Q-1005): Eldon, "Yes to all 8", row 5 ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106280903)), but for one point named there. Decisions 1, 2, 3 and 5 (Q-939, Q-940, Q-941, Q-943): Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"), as far as the [log of the answers](../log/2026-12-24-eldon-claude-code-answers-on-general-word.md) names it; Eldon can still change them. Partner, 2026-12-26 at 23:06:56Z: "yes for all as recommended"; [their post on PR #1051](https://github.com/EldonsLogic/Orrery/pull/1051#issuecomment-8106136557) names Q-999, "the other points of ADR-0158 as written" and Q-939, Q-940, Q-941, Q-943, Q-944 and Q-973; Q-1005 is in [their post on PR #1007](https://github.com/EldonsLogic/Orrery/pull/1007#issuecomment-8106137393). Open for Eldon: decision 9. Tier 3: needs a security review by a different model (RULES 42).
Diff: [PR #1051](https://github.com/EldonsLogic/Orrery/pull/1051)

## Context
[ADR-0081](ADR-0081-email-sending-connector.md) (Proposed) and [connector-email.md](../../contracts/connector-email.md) 0.1.0 left gaps that the build of DSC-026 found: a new sender domain "starts in warm-up" but has no field for it, the tenant budget has no field, unit or window, and campaigns could use up the caps an invoice needs. The connector filled them with its own records and refused invoices too when a record was missing. The [open questions](../open-questions.md) Q-939 to Q-944 were filed for this. The webhook work of PR #1007 found two sentences of section 5 that do not match what Amazon documents (Q-973).

Facts, read at the source:
- Amazon SNS lists `Timestamp` among the signed fields of a notification ([signature check](https://docs.aws.amazon.com/sns/latest/dg/sns-verify-signature-of-message-verify-message-signature.html), accessed 2026-12-24).
- Amazon SNS sends again after 429 and 5xx, not after other 4xx answers ([delivery retries](https://docs.aws.amazon.com/sns/latest/dg/sns-message-delivery-retries.html), accessed 2026-12-24).
- `com.sa`, `com.eg` and `com.qa` are public suffixes, so the domain a company there registers has three labels ([public suffix list](https://publicsuffix.org/list/), accessed 2026-12-25).

## Decision
Contract 0.2.0, sections 2, 4, 5, 10 and 11, with its schema:
1. **Warm-up field (Q-939).** `sender_domain` gets `warmup`, the same shape as on the connection. A domain without it stops marketing only. A transactional send never reads a warm-up.
2. **Budget (Q-940).** A new object `send_budget` for each tenant: `maxPerDay`, emails in any 24 hours for the whole tenant.
3. **A day (Q-941)** is any 24 hours in a row, and `marketingDailyCap` also holds in state `complete`.
4. **A part for invoices and notices (Q-942).** `send_budget.transactionalReservePercent` of both daily caps is closed to marketing, rounded in favour of transactional mail. Only that part is sure for invoices and notices: beyond it they and campaigns share the caps, first come, first served. With a cap of 10 and 20 percent, 6 invoices and 4 campaign emails fill the day, and the next invoice waits. Both founders want campaigns to stop once campaigns and invoices together reach 80 percent (Q-999); that is not built yet. The part starts at 20 percent (below). The contract names no default, and marketing is refused while the number is missing. A change during a day gives nothing back: with 80 of 100 sent by campaigns and the cap lowered to 80, invoices wait until those counts are 24 hours old; with 8 of 10 sent and the part raised from 20 to 50 percent, 2 invoices go and the third waits.
5. **Campaign size (Q-943).** The number of people the approver saw is the limit of a campaign.
6. **Sender domains (Q-944).** One tenant for each sender domain (`EML-019`). Subdomains of one registrable domain share one count (`warmupDomain`), and the lowest number among them holds.
7. **What SNS signs (Q-973).** The text says that Amazon signs the time. `signedTimestamp` stays `false` for SES, because it stands for the short replay window: a repeated delivery may be older than that window and must still count. Its age is held to the dedup memory instead.
8. **Could not check is 503 (Q-973).** 401 is only for a check that was made and failed.
9. **Who changes the budget (proposed).** Only the platform changes a `send_budget`, the cap and the percentage alike, never the tenant or its users, and every change is audited. Otherwise a tenant could raise its own limit.
10. **An event under a lost key (Q-1005), and our own clock (proposed).** A complaint, unsubscribe or hard bounce that can only be tied to a send whose address-hash key is not held is answered 503 and stays open. Until it is applied, the address named by a complaint or unsubscribe gets no mail of the kind it closes, whoever has it; the rest of the tenant's mail goes on. A hard bounce does the same from the first delivery at which a contact mailed under the lost key has that address; until then it closes nothing, as it may be about a mail Seshna never sent. The wait keeps the time of the first delivery, its state and its address when the keys change. The address is kept as a hash under a key that is held, as section 7 keeps every address, and is no entry of the suppression list: whose event it is, is still read from our own claim only. Once the event is applied, the entry on the list decides, and a valid lift of it frees the address, whatever key the event waited under. If no key is held at all, the tenant's sends stay refused until the same event is delivered again, or until a person of Seshna ends that one wait in an audited step that asks for a reference to a founder's written decision. The step checks the form of the reference only; that a founder decided, the person who calls it answers for. Three points are Q-1005: somebody whose address changed in between is not held at the new one, the wait of an address has no end if the key or the event never comes back, and the step for an event without an address. A signed Amazon SNS message more than 300 seconds ahead is 503 too, because it shows that our own clock is behind.

## The founders' points
The words of both founders stand in each question. Unless a point says otherwise, it is built or written as recommended. Open: who changes the budget (Eldon), and one part of Q-1005.
- **Size of the part for invoices (Q-942). Answered: 20 percent as a starting value.** A judgement without a source, to be looked at again with the first customer's real numbers. It is written into each tenant's `send_budget`; the code assumes nothing.
- **Subdomains share the warm-up of their parent (Q-944). Answered: yes**, so more subdomains never mean more warm-up mail.
- **Which parent counts (Q-944). Answered: the registrable domain**, "their main domain" in Eldon's table. The alternative, only a parent the customer has also connected, would let two subdomains of an unconnected parent have two allowances.
- **Two tenants with different subdomains of one registrable domain (Q-944). Answered: allowed**, for example a group with two companies, each with its own count. Decision 6 refuses only the same name. A mailbox provider may still judge the registrable domain as one (UNVERIFIED), so look at it again if one tenant's complaints hurt the other.
- **Both corrections of section 5 (Q-973). Answered: yes.** Decisions 7 and 8.
- **Who changes the budget (decision 9). Recommended: as written there.** Open for Eldon; no table named it.
- **Events under a lost key (decision 10, Q-1005). Answered: as built.** Left open: Eldon's table says that one of our people clears an address that stays blocked too long; no step built today does that for a wait that names an address.
- **When campaigns stop (Q-999)** and **how a verified domain becomes free again (Q-1004)**: answered as recommended there, not built here.

## Alternatives rejected
- One warm-up record for each parent domain, apart from `sender_domain`: the answer to Q-939 puts the number on the sender domain, and a second object could disagree with it. Taking the lowest number makes a disagreement harmless.
- Transactional mail outside the caps altogether: the provider's own quota counts it too, and an endless loop of notices would have no limit.
- `signedTimestamp: true` for SES: the schema then asks for a window of an hour at most, and a bounce that Amazon repeats after an outage would be refused.

## Consequences
- Built with this ADR in the connector (`limits.py`, sandbox only): decisions 1 to 6 except the refusal of a second tenant. Decisions 7, 8 and 10 describe what PR #1007 already does. Of decision 9 nothing is built: nothing writes a `send_budget` yet, and the gate reads it from the store only.
- Left for the slice that verifies sender domains: it writes `warmup` and `warmupDomain` (which needs the public suffix list, with its licence record) and refuses a domain another tenant has verified; how such a domain becomes free again is Q-1004. Nothing writes these fields or `send_budget` yet, so no marketing send works outside tests.
- Minor version by [contracts/README.md](../../contracts/README.md) rule 1: new optional fields and one new object; every 0.1.0 object stays valid. What changes for a user of 0.1.0: marketing needs three more values, transactional mail needs one less.

## Supersedes
None. Adds to decisions 6 and 9 of ADR-0081.
