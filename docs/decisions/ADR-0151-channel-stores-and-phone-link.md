# ADR-0151: The channel stores run on PostgreSQL, and how a phone is linked to a person

Status: Proposed
Owner: eldon
Approved by: pending (Eldon, the partner, and a security review by an AI of a different maker)

Plan ID: OPR-015. Tier 3 (consent, identity, tenancy).

## Context
[Section 13 of the channel design](../product/opr-015-messaging-channel.md) and [ADR-0143](ADR-0143-channel-send-guards.md) owe a durable claim store, a store for the message budget, and the flow of section 5 that links a phone to a person, before a real message may go out. Until now these were ports with in-memory doubles. The partner decided on 2026-12-06 that this row has its own store where the AI budget store does not fit; it does not, because it counts money per model call and not messages.

## Decision
1. **One PostgreSQL database per country region**, schema `channels`, in the pattern of [ADR-0138](ADR-0138-regional-ai-budget-store-on-postgresql.md): the region is stamped in it, the rules are SQL functions with one statement per port call, the service's login may execute those functions and touch no table, a login that may do more is refused, a remote server needs TLS with a verified name, and no error carries driver text. The driver is the same asyncpg 0.32.0.
2. **Row-level security in addition.** Every function names its company first and sees only that company's rows, so a function that forgets its filter finds nothing of another company. Two questions are about the whole region, and lift this inside their function: whether a number is already linked, and whose number sent a STOP. This does not decide the open point Q-922 of ADR-0138.
3. **A claim and a reserved message unit belong to one attempt.** Giving them back leaves a mark, so a claim that was cut off and lands late holds nothing. The service therefore gives both back also when the call that made them failed.
4. **Times are the service's clock**, as in the ports, so the rules are tested to the second. All processes of a region need a synchronised clock.
5. **A phone counts for a person after proof.** The signed-in person reads the consent text, confirms their identity with a second factor, enters the number, and types the code that arrives on it into the same account. A code has six digits, lasts 10 minutes and allows 5 tries; a person gets at most 5 codes a day and a number at most 3, from all companies together (placeholders). Consent and link are written in one step, once, with the text version and language that the server showed.
6. **The link rests on the membership.** It stores the membership's session version and counts only while that is the current one. Leaving, suspension, a second-factor reset, "sign out everywhere" or a suspended company end it at once, and joining again does not bring it back.
7. **Ending wins.** Consent, link and membership are read once more right before a send. Withdrawing needs a session and no second factor, a STOP only the number. Both end the consent, the link and every open code, and wipe the number, also when the audit is down.
8. **One number, one person per region.** A number that another person holds is refused, unless that person's membership has ended or the link is past its age. The proof comes first, so nobody can ask whose number it is.
9. **Numbers are sealed** by the key service, bound to company, person and channel, with a keyed hash to find them. A code is kept only as such a hash. The audit holds neither.
10. **The inbox is written before any channel is asked**, so a message that cannot be sent is not lost; when it cannot be written, nothing is sent. A link holds a random id of 192 bits, lasts 24 hours (placeholder) and opens one item once, for its own signed-in person. For anybody else it answers like a link that does not exist. It signs nobody in and approves nothing.

## Alternatives rejected
- **The tables of the AI budget store:** other units, other lifetime, and the partner's lane.
- **A removal hook alone to end a leaver's link:** a missed call would leave the link alive. The hook exists as well, to wipe the number and the inbox.
- **A magic link as the proof of a phone:** whoever reads the message would be linked without being signed in.
- **Moving a number to the newest person who proves it:** a colleague with the phone in their hand for a minute could take the reminders of its owner.

## Consequences
- The number of a person who works in two companies of one region can be linked in one of them only. Between regions nothing checks this yet; it is needed before messages are read in.
- Changing the lookup key breaks every stored hash, STOP included. It needs a re-hash step first (not built).
- `sweep` wipes numbers past their age and removes old codes and links. Nothing calls it yet, and claims, budget rows and inbox items have no retention period yet.
- Standby copies must be synchronous, as in ADR-0138: a failover that forgets a claim or a STOP would send again.
- Nothing is switched on. The table of ADR-0143 and the open items of section 13 still stand before a real adapter.

## Supersedes
none
