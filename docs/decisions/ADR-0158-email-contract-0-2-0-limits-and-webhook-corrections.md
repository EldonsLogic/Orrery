# ADR-0158: Email contract 0.2.0: warm-up stops campaigns only, a part of the daily caps is closed to them, and two corrections of the webhook section

Status: Proposed
Owner: eldon
Approved by: pending. Decisions 1 to 6 (Q-939 to Q-944): Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through these points one by one and can still change them. Partner: pending. Decisions 7 and 8 (Q-973) and the size and domain points: the same, each recorded under "Points answered on Eldon's side". Decisions 9 and 10: proposed after the reviews of PR #1007 and PR #1051; neither founder has answered. Tier 3: needs a security review by a different model (RULES 42).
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
4. **A part for invoices and notices (Q-942).** `send_budget.transactionalReservePercent` of both daily caps is closed to marketing, rounded in favour of transactional mail. Only that part is sure for invoices and notices: beyond it they and campaigns share the caps, first come, first served. With a cap of 10 and 20 percent, 6 invoices and 4 campaign emails fill the day, and the next invoice waits. Whether campaigns should stop earlier is Q-999. The part starts at 20 percent (below). The contract names no default, and marketing is refused while the number is missing. Lowering a cap during a day gives nothing back: with 80 of 100 sent by campaigns and the cap lowered to 80, invoices wait until those counts are 24 hours old.
5. **Campaign size (Q-943).** The number of people the approver saw is the limit of a campaign.
6. **Sender domains (Q-944).** One tenant for each sender domain (`EML-019`). Subdomains of one registrable domain share one count (`warmupDomain`), and the lowest number among them holds.
7. **What SNS signs (Q-973).** The text says that Amazon signs the time. `signedTimestamp` stays `false` for SES, because it stands for the short replay window: a repeated delivery may be older than that window and must still count. Its age is held to the dedup memory instead.
8. **Could not check is 503 (Q-973).** 401 is only for a check that was made and failed.
9. **Who changes the budget (proposed).** Only the platform changes a `send_budget`, the cap and the percentage alike, never the tenant or its users, and every change is audited. Otherwise a tenant could raise its own limit.
10. **An event under a lost key, and our own clock (proposed).** An event that can only be tied to a send whose address-hash key is not held is answered 503, and that tenant sends nothing until it is applied: it could be anyone's opt-out. A signed Amazon SNS message more than 300 seconds ahead is 503 too, because it shows that our own clock is behind.

## Points answered on Eldon's side
- **Size of the part for invoices (Q-942): 20 percent as a starting value.** A judgement without a source, to be looked at again with the first customer's real numbers. It is written into each tenant's `send_budget`; the code assumes nothing. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.
- **"Parent domain" is the registrable domain (Q-944).** The alternative, only a parent the customer has also connected, would let two subdomains of an unconnected parent have two allowances. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.
- **Two tenants with different subdomains of one registrable domain are allowed (Q-944)**, for example a group with two companies, each with its own count. Decision 6 refuses only the same name. A mailbox provider may still judge the registrable domain as one (UNVERIFIED), so look at it again if one tenant's complaints hurt the other. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.
- **Both corrections of section 5 (Q-973): yes.** Decisions 7 and 8. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.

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
