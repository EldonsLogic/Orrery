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
3. **A claim and a reserved message unit belong to one attempt.** Giving them back leaves a mark, so a claim that was cut off and lands late holds nothing. The service therefore gives both back also when the call that made them failed. The company pays for what went out or may have gone out. When the provider refused for certain, the unit goes back and the claim stays; this replaces the rule of ADR-0143 that such a unit stays spent. The messages of one person may use at most 20 percent of the company's monthly budget (placeholder), and at least one message.
4. **Times are the service's clock**, as in the ports, so the rules are tested to the second. All processes of a region need a synchronised clock.
5. **A phone counts for a person after proof.** The signed-in person reads the consent text, confirms their identity with a second factor, enters the number, and types the code that arrives on it into the same account. A code has six digits, lasts 10 minutes and allows 5 wrong tries; a person may ask for at most 5 codes a day, and every try counts, sent or not. A number gets at most 3 codes a day, from all companies together; there only those count that went out, may have gone out, or were entered (placeholders). Consent and link are written in one step, once, with the text version and language that the server showed.
6. **The link rests on the membership and the roles.** It stores the membership's session version and the person's roles, and both are asked of the identity service at every message, twice. Each question has 2 seconds (placeholder) and no answer means no message. Leaving, suspension, a second-factor reset, "sign out everywhere" or a suspended company stop it at once, and joining again does not bring it back. It ends for good at the first message after the person lost any role they had when they made the link; getting the role back does not bring it back. Which role "allows" a reminder is not decided anywhere, so every one counts: a change of role asks for a new link, and a further role changes nothing. A person without a role cannot make a link.
7. **Ending wins.** Consent, link and membership are read once more right before a send. Withdrawing needs a session and no second factor, a STOP only the number. Both end the consent, the link and every open code, and wipe the number, also when the audit is down. Every STOP leaves an audit row, also when it comes again or when the number had no link. When the audit is down the link ends all the same and the webhook answers with an error, so that the provider sends the STOP again and the row is written then. The row names who held the number at the STOP, and nobody once the number was linked anew. For that, a link that a STOP ended keeps the hash of its number until a new link, until the person leaves, or until `sweep` removes it after the age of a link.
8. **One number, one person per region.** A number that another person holds is refused until that person has left the company, has unlinked it, has sent a STOP, or until `sweep` has ended a link past its age. Being suspended, or having to link again after "sign out everywhere", is not leaving. When the holder left and nobody reported it, the proof by the next person ends their link, recorded as the end of the membership. The proof comes first, so nobody can ask whose number it is.
9. **Numbers are sealed** by the key service, bound to company, person and channel, with a keyed hash to find them. A code is kept only as such a hash. The audit holds neither. An opt-in keeps the hash of its number until `sweep`, because the codes of a number are counted for a day.
10. **The inbox is written before any channel is asked**, so a message that cannot be sent is not lost; when it cannot be written, nothing is sent and each channel leaves an audit row. A link holds a random id of 192 bits, lasts 24 hours (placeholder) and opens one item once, for its own signed-in person. For anybody else it answers like a link that does not exist. It signs nobody in and approves nothing.

## Alternatives rejected
- **The tables of the AI budget store:** other units, other lifetime, and the partner's lane.
- **A removal hook alone to end a leaver's link:** a missed call would leave the link alive. The hook exists as well, to wipe the number and the inbox.
- **A magic link as the proof of a phone:** whoever reads the message would be linked without being signed in.
- **An event alone to end the link of a lost role:** `role.revoked` is in the event contract and nothing sends or reads it yet; a missed event would also leave the link alive. The event is owed in addition, so that the number is wiped at once and not at the next message.
- **Moving a number to the newest person who proves it:** a colleague with the phone in their hand for a minute could take the reminders of its owner.

## Consequences
- The number of a person who works in two companies of one region can be linked in one of them only. Between regions nothing checks this yet; it is needed before messages are read in.
- Whatever ends every session of a person in a company also ends their link. The identity service has such an end with the reason `logout`, which nothing calls yet: an ordinary sign-out that is wired to it would ask for a new link each time.
- A link is written before its audit row. When the row is refused, the link is undone. When that fails too, or the store never says whether it made the link, a CRITICAL log names the person and the consent: that is the guarantee, not that such a link cannot exist.
- Changing the lookup key breaks every stored hash, STOP included. It needs a re-hash step first (not built).
- That the provider sends a message again after an error, and for how long, is UNVERIFIED and belongs to the test of the real adapter. An old STOP that comes again ends a link made in between, too; the person can link the phone again.
- A provider that is down for a day uses up a person's five tries, and they can link the phone the next day.
- STOP and "one number, one person" compare the number as the person typed it. That the provider reports a sender in the same form is to be proven with the real adapter.
- `sweep` ends links past their age, which frees their numbers, and removes old codes, links and hashes. Nothing calls it yet, so until then such a number stays with its holder; and claims, budget rows and inbox items have no retention period yet.
- Standby copies must be synchronous, as in ADR-0138: a failover that forgets a claim or a STOP would send again.
- Nothing is switched on. The table of ADR-0143 and the open items of section 13 still stand before a real adapter.

## Supersedes
none
