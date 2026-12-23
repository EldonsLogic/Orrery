# ADR-0142: The facts of a UAE tax invoice live on the invoice, with safe defaults the user may change before posting (CMP-046 slice 2)

Status: Proposed
Owner: partner
Approved by: pending. Needs both founders (Tier 3, rigid zone): Eldon's line-by-line review (ADR-0031) and the security review (RULES 42).

Plan ID: CMP-046.

## Context
- [ADR-0125](ADR-0125-uae-full-tax-invoice-layout.md) (accepted) built the UAE full tax invoice layout. PR #886 added a router that sends a UAE company's installed invoice print to it. The router reads six Sales Invoice fields that nothing installs yet, so every UAE invoice is refused. [uae-tax-invoice.md](../compliance/uae-tax-invoice.md), section "A short ADR is needed first", lists nine points to settle before the fields are installed and before the release switch changes. This record settles them.
- **Partner's answer on point 1** (2026-12-20, verbatim): "8. A with default answers written and optionally change it by user". The facts sit on each invoice. Code fills in a default answer, and the user may change it.
- **Sources** (accessed 2026-12-24 unless stated):
  - Federal Decree-Law No. 8 of 2017 on VAT and its amendments, English, "As published by the Ministry of Finance", marked "This is not an official Translation": https://tax.gov.ae/Datafolder/Files/Legislation/2025/Federal%20Decree-Law%20No.%208%20of%202017%20and%20amendments%20-%20publishing%2028%2011%202025.pdf (SHA-256 `264ef5003e5d5c79107ccf130ac60485bd6c69a06fc59957166ecbf49215f120`). Its cover lists amendments up to Federal Decree-Law No. 16 of 2025, effective 2026-01-01. Read for this record:
    - Art. 3: "a standard rate of 5% Tax shall be imposed on any supply or Import". The cover gives the law's effect as "Effective from 1 Jan 2018".
    - Art. 25: the date of supply is "the earliest of" a list of dates, including the transfer of the goods, the completion of the services, and "(7) The date of receipt of payment or the date on which the Tax Invoice was issued".
    - Not read: the Arabic text of the Decree-Law, and whether a 2026 consolidation changes these two articles (UNVERIFIED).
  - Cabinet Decision No. 52 of 2017, Art. 59. Sources and hashes are in [uae-tax-invoice.md](../compliance/uae-tax-invoice.md) (accessed 2026-12-16).
  - Engine fields, read in a local copy of the accounting app's source (version not confirmed against the pin in `infra/dev/docker/engine-pins.json`, UNVERIFIED):
    - `Sales Invoice.tax_id` is fetched from `customer.tax_id` and is read only.
    - `customer_address` links to an Address record.
    - `posting_date` is reset to today unless `set_posting_time` is ticked.

## Decision

### 1. The six facts: fields, defaults, when they are filled and locked
All six are custom fields on Sales Invoice.
- **Form.** Each answer is the text `Yes` or `No` with a blank option, never a tick box. Blank means nobody answered.
- **Copying.** `no_copy` is set, so a copied or amended invoice asks again.
- **Locking.** `allow_on_submit` is off, so the engine refuses any change after posting.
- **Which invoices.** Defaults are filled only when the invoice's Company country resolves to exactly `AE`, by the same rule as the router. Credit and debit notes are left alone: their facts are slice 6, and the page refuses them (`uae_tax_note_unsupported`).

**When code acts:**
- On every save of a draft, code fills each blank fact with its default.
- It also re-derives a default the user has not changed when the fact it depends on changes: a different customer TRN, or a different customer address.
- On posting, code fills blanks once more, then checks. If anything is wrong, posting is refused with every reason in the label catalogue's words.
- After posting, the engine locks the fields.
- The page reads the stored answers. It never fills a default.

| Field | Fact (source) | Default | Why this default is the safe one | Changed by the user to |
|---|---|---|---|---|
| `custom_uae_supply_date` | Date of supply, Art. 59(1)(f); Decree-Law Art. 25 | **None: blank** | Art. 25 makes the date of supply the earliest of several events. Some of them the system cannot see: completion of services, payment received outside the invoice. The posting date would be a claim the system cannot support. | Any date up to the invoice's posting date. A later date is refused at posting (`uae_supply_date_after_issue`), because Art. 25(7) puts the invoice date among the candidates. A blank is refused at posting (`uae_supply_date_missing`). |
| `custom_uae_buyer_vat_registered` | Recipient registered, Art. 59(1)(c) | `Yes` when the invoice carries a customer TRN (`tax_id`), `No` when it carries none | The system knows whether it holds a TRN. A customer with a TRN on file is never defaulted to "not registered", and a customer without one is never defaulted to "registered". | `Yes` with no TRN, or `No` with a TRN, is refused at posting (`uae_buyer_trn_missing`, `uae_buyer_trn_unexpected`): the user corrects the customer record or the answer. A TRN that fails the pack's pattern is refused at print, as today. |
| `custom_uae_reverse_charge` | Art. 59(1)(l) | `No`, **blank** when the customer address is missing or outside the UAE | The supplier issues a Sales Invoice for its own supply. Reverse charge needs facts about the goods and the recipient that the system does not hold. Where the recipient may be abroad, "No" could be false, so nothing is assumed. | `Yes` posts, and the page refuses it with `uae_reverse_charge_unsupported` until slice 5. A blank is refused at posting (`uae_special_cases_missing`). |
| `custom_uae_raised_by_buyer` | Art. 59(9) | `No` | A Sales Invoice is raised by the supplier in its own books. | `Yes`: the page refuses (`uae_buyer_raised_invoice_unsupported`) until slice 5. |
| `custom_uae_agent_supply` | Art. 59(11) | `No` | The engine has no agent record for a sale. Selling as an agent is an exception the user knows about. | `Yes`: the page refuses (`uae_agent_invoice_unsupported`). |
| `custom_uae_implementing_state_supply` | Art. 59(12) | `No`, **blank** when the customer address is missing or outside the UAE | A supply treated as made in another GCC Implementing State needs a recipient or goods abroad. With a UAE address, the system has no such sign. | `Yes`: the page refuses (`uae_implementing_state_supply_unsupported`). A blank is refused at posting. |

Notes on the table:
- **Customer address.** The address's country is read from the invoice's `customer_address` record, only to choose a default. It is never printed from this read.
- **Accountant and lawyer.** Whether "No" is a safe default for reverse charge must be confirmed. Domestic reverse charge on specified goods, such as gold, diamonds and hydrocarbons, is named here only as a question; the list is UNVERIFIED and not read.

Partner side: the partner's own answer (2026-12-20), "8. A with default answers written and optionally change it by user". The individual defaults above, including the blank supply date and the blanks for addresses outside the UAE, are the coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

**Options considered for the supply date:**
- A, blank and refused (chosen);
- B, the posting date;
- C, the posting date only when the invoice moves stock itself, has no delivery-note link and no allocated advance.

C still misses services and payments made outside the invoice. B can print a false "no different supply date". A is the stricter choice. C can follow, with the accountant's and lawyer's answer, in its own change.

**Field names.** The router's `custom_supply_date` and `custom_buyer_vat_registered` are renamed `custom_uae_supply_date` and `custom_uae_buyer_vat_registered`. A Blueprint field with the id `supply_date` would become `custom_supply_date`, and the adapter would treat it as a quarantined field to restore. The shared `custom_uae_` prefix makes that clash less likely. It does not rule it out; see Consequences.
Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

**Install scope.** The fields are installed on every site, by a repeatable patch run at install and at every migration. They are hidden from print. Outside a UAE company they stay blank and no code reads them.
- Options:
  - A, every site (chosen);
  - B, only sites that hold a UAE company.
- B misses a company that becomes a UAE company after the migration, which would then post invoices with no facts.
- A adds six blank columns to Sales Invoice on Saudi and other sites. No print reads them.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 2. `templateRef` is the release switch, next to the pack status
- Outside dev and test, the router prints only when both hold:
  - the AE pack's status is `certified` or `regulated`;
  - its `tax_invoice` template's `templateRef` names this layout exactly.
- The reference stays `pending:ae_tax_invoice_mode` until ADR-0125 item 6 is met and point 5 below is closed.
- Options:
  - A, both conditions (chosen);
  - B, the pack status only.
- B would release the layout with any certified pack, even one that never named it.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 3. The standard VAT rate: open, for the founders
- **What ADR-0125 asked.** Its routing items ask the router to take the standard rate from the AE pack, as it takes the TRN pattern.
- **Why this record does not do it.** That conflicts with two earlier rules:
  - Eldon's answer to Q-657 (2026-11-26), recorded in ADR-0071 section 3.4: "packs carry no dated values", so no pack schema row is opened for them;
  - the pack checks of CMP-029, which refuse rate keys and rate-like values in a pack (`components/compliance/country_pack/tests/pack_checks.py`).

  A choice under the overnight delegation cannot override a founder's answer.
- **Until the founders decide.** The pack carries no rate, and the router keeps refusing every standard-rated line (`uae_standard_rate_unavailable`). Nothing prints outside dev and test anyway (point 2).
- **Evidence for the decision.** Decree-Law Art. 3 sets 5%, in force from 2018-01-01. Sources are above. The Arabic text was not read.
- **Options:**
  - **A (recommended).** Supersede the Q-657 line narrowly: one evidenced, optional `tax.standardVatRate` per pack, a fraction as text matching `^0\.[0-9]{1,4}$` (`"0.05"` for the UAE), allowed by the pack checks for exactly that path and pattern. A rate change is a new pack version. This keeps the rate with the country's other locked facts, under the pack's signing and pinning. Tier 3.
  - **B.** Rates stay outside packs. A later row decides where the router reads the rate, for example the engine's own tax template on the posted invoice, checked against a rate held in reviewed code.

Partner side: open founder question; not a coordinator's choice, because it would override Eldon's answer to Q-657.

### 4. The router's own refusals stay
These stay refused, as built in #886:
- rounded totals (`uae_rounded_total_unsupported`);
- tax rounded per row, also when the setting cannot be read (`uae_row_tax_rounding_unsupported`);
- item discounts (`uae_item_discount_unsupported`);
- discounts taken after VAT (`uae_discount_after_vat_unsupported`);
- prices that include VAT (`uae_tax_inclusive_prices_unsupported`).

Each would print a page whose numbers disagree with what the customer owes, or that Art. 59(1)(i) or (j) does not allow. Any one may be lifted only by its own change, with the accountant.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 5. The router's direct read of pack version 0.1.0
- The router keeps reading `packs/ae/0.1.0/pack.json` directly, because the pack loader's JSON Schema library is not in the engine image.
- It skips the loader's other production checks:
  - evidence status;
  - the test-only mark;
  - certification records and the companion manifest;
  - open go-live blockers;
  - pending references;
  - locked-fact evidence;
  - the site's own pack version.
- **Before `templateRef` may change**, the router must apply those checks, or the loader must run on the bench. That is release work.
- Options:
  - A, keep the read and block the switch (chosen);
  - B, add the library to the engine image now.
- B is a dependency and licence change outside this slice.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 6. How a line without VAT is stated
- A line without VAT prints only when its own `custom_vat_category` says `Z`. The engine's `is_zero_rated` mark is never enough on its own.
- The field is a Sales Invoice Item choice, with a default and these options:
  - `S` when the line carries a rate above 0, which the system knows;
  - blank when the rate is 0, because zero-rated, exempt and out-of-scope cannot be told apart from the line;
  - `Z`, `E` or `O` set by the user, with `E` and `O` refused by the page.
- It is installed in a later slice, after the accountant answers (ADR-0031 condition 3). Until then every line without VAT stays refused.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 7. The profit margin scheme (Art. 29(7))
- A sale under the scheme is stated by a seventh Yes / No answer on the invoice, `custom_uae_profit_margin_scheme`, default `No`. `Yes` is refused, because this layout always prints the VAT amount and Art. 29(7) asks for an invoice without it.
- It is built with the special cases in slice 5. Until then the scheme is neither detected nor printable, as uae-tax-invoice.md says today.
- Options:
  - A, a seventh answer later (chosen);
  - B, add it now.
- B widens this slice past the partner's six facts.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 8. What is fixed at posting, and whose rights apply
- **Fixed at posting now.** The six answers, and the customer TRN the invoice carries (`tax_id`, read only, fetched from the customer).
- **Read when the page is printed.** The company, its country, the addresses, the Arabic names and the rounding setting. They are read with the system's rights, not the reader's.
- **Before release.** A later slice keeps a copy of those party facts at posting and prints from it. It reads records with the printing user's own rights and fails closed on a refusal.
- Options:
  - A, copy at posting and use the reader's rights (chosen, stricter);
  - B, keep reading at print time.
- B lets a reprint differ from the first print.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 9. A blank or inexact company country that reaches the Saudi print
- That path stays open in this slice: the brief forbids changing Saudi prints.
- Recommended for its own change, with the owners of the Saudi print: the Saudi print refuses a Company whose country does not resolve to exactly `SA`.
- Options:
  - A, refuse in its own change (chosen);
  - B, leave it.
- B lets a UAE company with a misspelt country print a Saudi invoice.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

## Still to answer
- **Accountant (ADR-0031 condition 3):**
  - the zero-rated, exempt and out-of-scope treatment of a line (point 6);
  - whether "No" is a safe default for each special case;
  - option C for the supply date;
  - the refusals of point 4.
- **UAE tax lawyer (RULES 33):**
  - the line amount in (h), with or without VAT;
  - the reading of (c);
  - the supply date rule (Decree-Law Art. 25 and 26), including that a supply date after the invoice date is refused;
  - whether a TRN on file is enough to state that the customer is registered;
  - the reverse-charge goods and the Art. 29(7) wording.
- **Native Arabic reader (ADR-0033):** every new label in this slice is unreviewed. Nothing prints outside dev and test until it is reviewed.
- Nobody has agreed to any of this yet: not Eldon, not a lawyer, not an accountant.

## Alternatives rejected
- **No defaults, every fact blank.** Rejected by the partner's answer.
- **Defaults filled at print time.** The page would claim facts nobody fixed when the invoice was posted.
- **Tick boxes.** An unticked box cannot be told from a question nobody answered.

## Consequences
- **Posting.** A UAE company's invoice no longer posts without a supply date, with a registration answer that disagrees with the TRN, or with a special case left blank. Sites without a UAE company are unchanged.
- **Automated posting on a UAE company is refused until the facts are set.** Every submit that does not set them is refused, accepted knowingly:
  - POS closing consolidation;
  - Subscription and Auto Repeat;
  - submits through the adapter or the Tool API;
  - bench probes, such as the ERP-014 probe's UAE invoices.

  Refusing at posting is deliberate: the fields lock after posting, so a posted invoice without them could never print.
- **Release.** No UAE invoice prints outside dev and test: the release switch stays `pending`.
- **Field-name clash.** A Blueprint field whose id sanitises to one of these names would be taken by the adapter for a quarantined field and restored, with its own properties. Closing that needs the adapter to refuse ids of fields it did not place. That change is in `frappe_backend.py` and is left to its own change, named here for the security review.
- **What follows:**
  - the line treatment field (point 6);
  - the party facts fixed at posting, and the reader's rights (point 8);
  - the standard rate (point 3, founders);
  - the loader checks (point 5);
  - the Saudi-print country rule (point 9);
  - slices 3 to 6 of the row.

## Supersedes
none. It settles the open points of ADR-0125 and of uae-tax-invoice.md for CMP-046; ADR-0125 stays in force.
