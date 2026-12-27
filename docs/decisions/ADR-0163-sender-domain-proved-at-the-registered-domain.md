# ADR-0163: A sender domain is proved at the registered domain, and a pinned public suffix list says which that is

Status: Proposed
Owner: eldon
Approved by: pending on both sides (Eldon and the partner); the answers here are answers to questions, no approval of this ADR and no read of the PR. Q-976 and Q-1004: Eldon, 2026-12-27 (about 23:14Z on 2026-12-26): "Yes to all 10" to "Do these ten points on email and invites stand as recommended?" ([PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106048649)), rows 3 to 6. Partner: Q-944 and Q-1004 are named in [their post on PR #1051](https://github.com/EldonsLogic/Orrery/pull/1051#issuecomment-8106136557); Q-976 is answered in no post of theirs and is open for them. Tier 3 (a contract and tenant separation): needs a security review by a different model (RULES 42).
Diff: [PR #1070](https://github.com/EldonsLogic/Orrery/pull/1070), on top of [PR #1051](https://github.com/EldonsLogic/Orrery/pull/1051)

## Context
[ADR-0081](ADR-0081-email-sending-connector.md) and [ADR-0158](ADR-0158-email-contract-0-2-0-limits-and-webhook-corrections.md) (both Proposed) say that a company sends from its own domain, that one company has each sender domain (`EML-019`), and that subdomains of one registered domain share a warm-up. Three things were open:
- **Proof.** SPF, DKIM and DMARC say that a domain is set up for mail, not whose it is. A company could name another company's domain, pass, and lock the real owner out.
- **The registered domain.** `example.com.sa` is registered by a company, `com.sa` is not. No rule of DNS tells them apart; only a list does.
- **Shared reputation.** Two companies may have different subdomains of one registered domain (ADR-0158; both founders, Q-944). A mailbox provider may judge the registered domain as one (UNVERIFIED), so the mail of one could hurt the other.

Facts, read at the source:
- The public suffix list is kept by volunteers for Mozilla under MPL-2.0; its authors ask to take it only from publicsuffix.org ([list](https://publicsuffix.org/list/public_suffix_list.dat), version 2026-12-23, accessed 2026-12-25).
- MPL-2.0 is copyleft for the file itself, not for the program around it ([licence](https://www.mozilla.org/en-US/MPL/2.0/), sections 1.7 and 3.3; the text is beside the list).

## Decision
Contract 0.3.0, section 4, and the connector:
1. **The list.** A pinned, unchanged copy with its hash, licence and [provenance](../../connectors/email/email_connector/suffix_list/PROVENANCE.md). Both parts count, the public endings and the private ones (`sa.com`). A missing or changed copy refuses every new name and every check; domains that are verified already go on sending. An ending that is not on the list is refused, although the list's own default would accept it.
2. **The name is untrusted text.** Taken is a plain ASCII domain name. Refused, each with words that say what to do, are addresses, URLs, IP addresses, endings alone, too long names and letters outside ASCII. Names in Arabic letters are taken in their `xn--` form; an `xn--` label in any other script is refused, because Cyrillic, Greek or Persian letters can copy another name.
3. **The proof is a code at the registered domain.** Each company gets one random code for each registered domain and publishes it as a TXT record at `_seshna-check.<registered domain>`, also when it sends from a subdomain. The owner of the domain therefore agrees to each company. Strangers on one shared domain cannot both send from it; a group with two companies can.
4. **`EML-019` after the proof.** Only a company whose own code was found hears that the domain is taken, and never by whom. When a company that is new at the registered domain proves it and the holder's code is gone, the domain was sold: all names the holder has there fail at once, in the step that verifies the new company, with an alert. A company that has a name there already (a buyer who began with a subdomain, a group) gets the holder's name after a wait: its first proof without the holder's code in the answer warns the holder, and a check at least 24 hours later that still misses the code moves the name. While the holder's code is published nothing starts, and an answer that has it ends the wait.
5. **An old answer brings no sold domain back.** A check writes only if the record and the code of the company that asks are still those it started from. It does not look again at the other company: if a holder's code was missing when a new owner's check asked DNS, and it came back and passed the holder's own check while that one was under way, the holder still loses its names there, and its invoices stop. That is left for the next slice. A holder that loses a domain gets a new code, and a code from before the holder's proof is replaced instead of taking the domain, so a server that still has the old zone cannot give a sold domain back.
6. **One failure warns, a lasting one stops.** `failed` stops invoices too. For a verified domain an open answer changes nothing; a failure sets `failingSince` and an alert; a check at least 24 hours later that also sees a failure, the same or another, sets `failed`. This rests on the company's own domain only: a warning that another company's proof began (decision 4) is over as soon as any answer has the code, and another failure in that answer starts its own 24 hours. The 24 hours stand in one place (`FAIL_AFTER`; Q-976 point 4). A company that no longer owns a domain can therefore go on sending from it until a new owner that has no name there yet proves the domain here, which stops it at once; a new owner that has a name there already stops it 24 hours after its first check. Without a new owner it goes on until two checks that far apart have failed: one to three days with a daily job, and without that job (today) until an administrator checks twice. Without the job the two failures can also be two short mistakes 90 days apart with no check between them: they stop the domain, or give its name to a company that has a name there already (decision 4).
7. **DNS stays behind a port.** This slice reads no DNS. The port answers with the TXT values and the results for SPF, DKIM and DMARC, and only when all servers that answer for the domain agree; an answer that fails or has another shape changes nothing.
8. **What a lost or moved domain does to mail on its way.** The gate reads the domain again before each mail, so a campaign in progress stops when its domain is lost. When a newer list moves the registered domain of a name, the company's campaigns from its names at the old and the new place wait 24 hours, invoices go on: counts would otherwise split between names that were checked again and names that were not, and a new name would begin at zero. The wait starts when the name is checked again. Until then one of the company's registered domains lies under another one, which one list never says, and a campaign mail from either counts for both, under the lowest number of both. A waiting opt-out event and the opt-out list belong to the company and the address and do not change.

## The founders' points (Q-976)
Eldon answered the first five as recommended (the words are in Q-976); they are open for the partner. The code does what stands here:
- **Where the code stands.** Recommended and built: at the registered domain. The alternative, at the subdomain, is easier for a department that manages only its own subdomain, but lets strangers on one shared domain send from it.
- **Who may name a domain.** Recommended and built: an administrator of the company (a role with `isAdmin`).
- **Names in other scripts** (`café.com`, Cyrillic, Persian). Recommended and built: refused in phase 1; look at it again when a customer has one.
- **How long a failure must last** before a verified domain stops sending. Recommended and built: 24 hours. Shorter stops a former owner sooner; longer gives a company more time to mend a mistake in its records.
- **What campaigns do after a newer list moved the registered domain of a name** (decision 8). Recommended and built: they wait 24 hours, invoices go on. The alternative, no wait, lets a company send up to two days' allowance on the day of the move.
- **How a verified domain becomes free again (Q-1004).** Answered by both founders. Decision 4 builds the part for a new owner. The release when a company leaves Seshna is not built.
- **MPL-2.0 for the list.** Still needs both founders' acknowledgement, as the [licence register](../legal/licence-register.md) says.

## Alternatives rejected
- Trusting SPF and DKIM alone as proof: a well set up domain of somebody else passes.
- A Python package for the list or for international names: a new dependency for 30 lines, and its bundled copy of the list changes without a review.
- Fetching the list while running: a change by a third party would change who may send without a review, and an outage would stop the check.
- The list's default rule for unknown endings: a typing mistake (`example.con`) would look like a domain.
- Refusing the second company under one registered domain always: a group with two companies needs it, and both founders want it allowed (Q-944).
- Failing a verified domain at the first bad answer: one server that is behind, or one mistake in a record that is put right the same day, would stop a company's invoices.

## Consequences
- The copy must be renewed (steps and moments in the provenance file). An old copy is strict, not open: a new ending is refused. If a new copy moves the registered domain of a stored name, the code at the old place counts until the company has added the one for the new place, which its next check shows, or until another company proves the name at the new place, which starts the wait of decision 4. If a new copy no longer takes a stored name at all (it became an ending), the name fails at its next check, with an alert; the provenance file has the step before such a release.
- A company that controls only a subdomain needs the owner of the domain to add one record.
- Two companies whose owner let both in can still hurt each other at a mailbox provider. That is the owner's choice; each has its own count.
- Left: the real DNS reader, the job that repeats the check, and the list in "Not yet built" of `connectors/email/README.md`.
- Minor version by [contracts/README.md](../../contracts/README.md) rule 1. One optional field, `failingSince`; every 0.2.0 object stays valid; `verified` now also needs the code.

## Supersedes
None. Adds to decision 6 of ADR-0158.
