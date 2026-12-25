# ADR-0163: A sender domain is proved at the registered domain, and a pinned public suffix list says which that is

Status: Proposed
Owner: eldon
Approved by: pending on both sides (Eldon and the partner). Tier 3 (a contract and tenant separation): needs a security review by a different model (RULES 42).
Diff: [PR #1070](https://github.com/EldonsLogic/Orrery/pull/1070), on top of [PR #1051](https://github.com/EldonsLogic/Orrery/pull/1051)

## Context
[ADR-0081](ADR-0081-email-sending-connector.md) and [ADR-0158](ADR-0158-email-contract-0-2-0-limits-and-webhook-corrections.md) (both Proposed) say that a company sends from its own domain, that one company has each sender domain (`EML-019`), and that subdomains of one registered domain share a warm-up. Three things were open:
- **Proof.** SPF, DKIM and DMARC say that a domain is set up for mail, not whose it is. A company could name another company's domain, pass, and lock the real owner out.
- **The registered domain.** `example.com.sa` is registered by a company, `com.sa` is not. No rule of DNS tells them apart; only a list does.
- **Shared reputation.** Two companies may have different subdomains of one registered domain (Q-944). A mailbox provider may judge the registered domain as one (UNVERIFIED), so the mail of one could hurt the other.

Facts, read at the source:
- The public suffix list is kept by volunteers for Mozilla under MPL-2.0; its authors ask to take it only from publicsuffix.org ([list](https://publicsuffix.org/list/public_suffix_list.dat), version 2026-12-23, accessed 2026-12-25).
- MPL-2.0 is copyleft for the file itself, not for the program around it ([licence](https://www.mozilla.org/en-US/MPL/2.0/), sections 1.7 and 3.3; the text is beside the list).

## Decision
Contract 0.3.0, section 4, and the connector:
1. **The list.** A pinned, unchanged copy with its hash, licence and [provenance](../../connectors/email/email_connector/suffix_list/PROVENANCE.md). Both parts count, the public endings and the private ones (`sa.com`). A missing or changed copy refuses every new name and every check; domains that are verified already go on sending. An ending that is not on the list is refused, although the list's own default would accept it.
2. **The name is untrusted text.** Taken is a plain ASCII domain name. Refused, each with words that say what to do, are addresses, URLs, IP addresses, endings alone, too long names and letters outside ASCII. Names in Arabic letters are taken in their `xn--` form; an `xn--` label in any other script is refused, because Cyrillic, Greek or Persian letters can copy another name.
3. **The proof is a code at the registered domain.** Each company gets one random code for each registered domain and publishes it as a TXT record at `_seshna-check.<registered domain>`, also when it sends from a subdomain. The owner of the domain therefore agrees to each company. Strangers on one shared domain cannot both send from it; a group with two companies can.
4. **`EML-019` after the proof.** Only a company whose own code was found hears that the domain is taken, and never by whom. If the holder's code is gone (the domain was sold), all names the holder has under the registered domain fail in the step that verifies the new company, with an alert.
5. **DNS stays behind a port.** This slice reads no DNS. The port answers with the TXT values and the results for SPF, DKIM and DMARC; an answer that fails or has another shape changes nothing.

## Open points (founders, Q-976)
The code does the stricter thing until they are answered:
- **Where the code stands.** Recommended and built: at the registered domain. The alternative, at the subdomain, is easier for a department that manages only its own subdomain, but lets strangers on one shared domain send from it.
- **Who may name a domain.** Recommended and built: an administrator of the company (a role with `isAdmin`).
- **Names in other scripts** (`café.com`, Cyrillic, Persian). Recommended and built: refused in phase 1; look at it again when a customer has one.

## Alternatives rejected
- Trusting SPF and DKIM alone as proof: a well set up domain of somebody else passes.
- A Python package for the list or for international names: a new dependency for 30 lines, and its bundled copy of the list changes without a review.
- Fetching the list while running: a change by a third party would change who may send without a review, and an outage would stop the check.
- The list's default rule for unknown endings: a typing mistake (`example.con`) would look like a domain.
- Refusing the second company under one registered domain always: Q-944 allows it, for a group with two companies.

## Consequences
- The copy must be renewed (steps and moments in the provenance file). An old copy is strict, not open: a new ending is refused. If a new copy changes which domain is the registered one for a stored name, that company needs its code at the new place first; the provenance file has the step.
- A company that controls only a subdomain needs the owner of the domain to add one record.
- Two companies whose owner let both in can still hurt each other at a mailbox provider. That is the owner's choice; each has its own count.
- Left: the real DNS reader, the job that repeats the check, and the list in "Not yet built" of `connectors/email/README.md`.
- Minor version by [contracts/README.md](../../contracts/README.md) rule 1. No field changes, and every 0.2.0 object stays valid; `verified` now also needs the code.

## Supersedes
None. Adds to decision 6 of ADR-0158.
