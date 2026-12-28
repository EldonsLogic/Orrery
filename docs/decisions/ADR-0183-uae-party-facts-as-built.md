# ADR-0183: The UAE party facts fixed at posting, as built

Status: Proposed
Owner: partner
Approved by: nobody yet. Tax logic (ADR-0031): Eldon's line-by-line read and the RULES 42 security review on PR #1161, and both founders' word on each point below.

Plan ID: CMP-046.

## Context
[ADR-0142](ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) (accepted by both founders, 2026-12-24) point 8 chose option A: "A later slice keeps a copy of those party facts at posting and prints from it. It reads records with the printing user's own rights and fails closed on a refusal." PR #1161 builds it. When a UAE company's invoice passes every posting check, the supplier's and the customer's details the UAE page prints are copied into a hidden field of the invoice, with the per-row tax rounding setting, and the page prints from that copy. The first review of #1161 (round 1, Claude Sonnet 5.5) named one Medium (point 1 below) and five founder questions (points 2 to 6) that the accepted text does not settle, or settles only by implication. This record writes them down for the founders. ADR-0142 is not edited.

## Decision
1. **Party details the page refuses can no longer be corrected after posting; the draft is warned, posting still allows them.**
   - ADR-0142 says, for the six answers: "Refusing at posting is deliberate: the fields lock after posting, so a posted invoice without them could never print" (Consequences). For advances and several deliveries it records Eldon's wish (2026-12-24): such an invoice "posts and can then never print; a warning on the draft would help", and PR #916 gives that warning (`uae_invoice_posts_but_will_not_print`). Point 8 does not say what happens to party details the page refuses.
   - Before PR #1161, correcting the company, customer or address record corrected the reprint. Now the copy keeps the details as they were at posting, and the page refuses them for good: a wrong or missing supplier TRN (`uae_supplier_trn_invalid`), a supplier without a name or address (`uae_supplier_details_missing`), a customer without a name or address (`uae_buyer_details_missing`). The only way out is to cancel and amend the invoice.
   - New: the draft warning names each of these cases before posting, in the same message as the other "posts but will not print" reasons. Each case has an English and an Arabic label (Arabic unreviewed); the warning shows the English words only, as the existing warning does. It uses the page's own rule on the values the copy would hold, read with the saving user's rights. A record that user may not read adds no reason, because posting refuses that user (point 2). A failure while checking gives the general warning without a reason and never stops a save.
   - Posting does not refuse them. The partner's answer to card 20 point 1 (refuse or warn) has not been given, so only the warning is built.
   - Alternative: posting refuses each case with a code of its own, checked on the same values that go into the copy, and writes nothing when it refuses. This is the stricter side and matches ADR-0142's reason for refusing the six answers at posting.
2. **Posting is refused when the person who posts may not read the company, the customer or an address.**
   - ADR-0142 point 8 names the printing user: the slice "reads records with the printing user's own rights and fails closed on a refusal". It says nothing about the user who posts.
   - New: the copy is read at posting with the posting user's own rights, and a record that user may not read refuses posting (`uae_party_facts_not_readable`). The first review reports that this can also fire when field-level rights hide a field, and that it refuses a case that PR #916 let post: a link to a billing address the user may not read, with no TRN on the invoice. Neither was checked on a real engine.
   - Also new, from fix round 1: posting is refused when the copy would be longer than the page reads back (`uae_party_facts_too_long`, 65,536 characters). At the engine's standard field lengths (140 characters, address lines 240) the longest copy is 18,266 characters, under a third of that. Only a field a site lengthened, or the invoice's own customer name (a longer text field, read only, filled from the customer's 140-character name) holding tens of thousands of characters, can reach it. Without this refusal such an invoice would post and never print.
   - Alternative: read the copy with the system's rights at posting, and keep the reader's rights only at print. Every invoice then posts whatever the poster may read, and the poster's own rights no longer decide what is copied.
3. **Whoever may read the invoice may read the copy.**
   - ADR-0142 point 8 does not say who may read the copy.
   - New: the field is hidden but on permission level 0, so inside the engine anyone who may read the invoice may read the copy's text. The first review found that the gateway passes on only declared fields, and none declares it. Most of it is already on the invoice or on its page. Two things were not on the invoice before: the customer's Arabic name, and whether tax was rounded per row (one yes or no).
   - Changed in fix round 1: the customer's primary address is no longer copied. The copy holds only the address the invoice itself names (`customer_address`), so the rights check at print and the printed address are about the same record. An invoice without a customer address is then refused at print (`uae_buyer_details_missing`), and its draft is warned (point 1).
   - Alternative: put the field on a higher permission level. A reader without that level may then not see the copy, and the UAE page would have to refuse that reader or read the copy with the system's rights (not built, not checked on a real engine).
4. **Invoices posted before the patch keep no copy and cannot print.**
   - ADR-0142 point 8 says that a later slice keeps the copy. It does not say what happens to invoices posted before that.
   - New: the patch adds the column blank and copies nothing for invoices already posted. While its company's country is the UAE, such an invoice is refused at print (`uae_party_facts_missing`). To print one, cancel and amend it. If the company's country is changed later, the invoice takes that country's page from the live records, as before the copy existed: the neutral page, or for Saudi Arabia the Saudi page and its own checks (the first review's Low 4). Today the UAE page prints on dev and test sites only.
   - Alternative: fill in copies in the patch from today's records. Those would be today's details shown as the details on the day of posting, which the system cannot claim.
5. **The rounding setting is in the copy, read with the system's rights.**
   - ADR-0142 point 8 lists "the rounding setting" among the facts read when the page is printed, "with the system's rights, not the reader's". It then says that the copy reads records with the printing user's rights. The first review notes that the text does not agree with itself on whose rights apply.
   - New: the per-row tax rounding setting is copied at posting, read with the system's rights (ordinary users cannot read that setting; unreadable counts as on). A later change of the setting neither lets an old invoice print nor stops it. The company, customer and address records are read with the user's own rights.
   - Consequence created by this PR: an invoice posted while the setting was on never prints as a UAE tax invoice, and the draft is not warned of it.
   - Alternative: keep reading the setting at print, with the system's rights, as before. Then switching it off later lets old invoices print, and switching it on stops them.
6. **The copy's country chooses the page.**
   - ADR-0142 says that the defaults are suggested "only when the invoice's Company country resolves to exactly `AE`, by the same rule as the router" (point 1), and lists "the company, its country" among the facts "read when the page is printed" (point 8). The router chooses the layout by the Company record's country, never by the print mode.
   - New: once an invoice has a copy, the copy's supplier country decides. A copy always holds a UAE supplier (the copy is made only for a UAE company, and one with another country is refused as unusable). So an invoice with a copy prints only the UAE page, also after its company's country changes: tried with the company moved to France and to Saudi Arabia, the automatic and the Saudi modes print the UAE page, and an explicit neutral mode is refused. An invoice without a copy follows the live country (point 4).
   - Alternative: the live country decides. A UAE invoice would then print on a Saudi or neutral page after its company moves.

## Alternatives rejected
Each point above names its alternative. None is chosen until the founders answer.

## Consequences
- Point 1 has no founder answer yet. Until it has one, a UAE invoice with a wrong supplier TRN, or missing supplier or customer details, still posts after a warning, and can then never print as a UAE tax invoice.
- The founders answer points 1 to 6. Until then PR #1161 keeps what is built: it warns on point 1 and refuses on points 2 and 4.
- The release switch of ADR-0142 point 2 stays `pending`. Outside dev and test no UAE invoice prints.

## Supersedes
None. Adds to ADR-0142 point 8 without editing it.
