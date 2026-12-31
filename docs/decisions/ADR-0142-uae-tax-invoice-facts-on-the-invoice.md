# ADR-0142: The facts of a UAE tax invoice live on the invoice, with safe defaults the user may change before posting (CMP-046 slice 2)

Status: Accepted
Owner: partner
Approved by: both founders, 2026-12-24 (Tier 3, rigid zone). Eldon: line-by-line review (ADR-0031) and "accepted from my side" on PR #914 at d74d8d2f. Partner: "1. A" on the card "yes, accept it: nothing is filled in silently". With it every line below marked "Partner side" stands as written; nothing there is left to confirm. Point 3 (Q-945): both founders chose option C, one reviewed UAE VAT file (Eldon on PR #914, partner "8. A", the same day); it is not built yet, so standard-rated UAE invoices stay refused until it is. Security review (RULES 42): passed, recorded on PR #914.

Plan ID: CMP-046.

## Context
- [ADR-0125](ADR-0125-uae-full-tax-invoice-layout.md) (accepted) built the UAE full tax invoice layout. PR #886 added a router that sends a UAE company's installed invoice print to it. The router reads six Sales Invoice fields that nothing installs yet, so every UAE invoice is refused. [uae-tax-invoice.md](../compliance/uae-tax-invoice.md), section "The short ADR: ADR-0142", lists nine points to settle before the fields are installed and before the release switch changes. This record settles them.
- **Partner's answer on point 1** (2026-12-20, verbatim): "8. A with default answers written and optionally change it by user". The facts sit on each invoice. Code writes a default answer, and the user may change it.
- **Sources** (accessed 2026-12-24 unless stated):
  - Federal Decree-Law No. 8 of 2017 on VAT and its amendments, English, "As published by the Ministry of Finance", marked "This is not an official Translation": https://tax.gov.ae/Datafolder/Files/Legislation/2025/Federal%20Decree-Law%20No.%208%20of%202017%20and%20amendments%20-%20publishing%2028%2011%202025.pdf (SHA-256 `264ef5003e5d5c79107ccf130ac60485bd6c69a06fc59957166ecbf49215f120`, fetched again with the same hash on 2026-12-24 for this revision). Its cover lists amendments up to Federal Decree-Law No. 16 of 2025, effective 2026-01-01. Read for this record:
    - Art. 1: "Implementing States: The GCC States that are implementing a Tax law pursuant to an issued legislation, and as specified in the Executive Regulation of this Decree-Law."
    - Art. 3: "a standard rate of 5% Tax shall be imposed on any supply or Import". The cover gives the law's effect as "Effective from 1 Jan 2018".
    - Art. 25: the date of supply is "the earliest of" a list of dates, including the transfer of the goods, the completion of the services, and "(7) The date of receipt of payment or the date on which the Tax Invoice was issued".
    - Art. 26(1) and (4): periodic payments and consecutive invoices; a voucher's date of supply is "the date of issuance or supply thereafter".
    - Art. 27(3): a supply that includes an export is outside the State when, among others, it is "an Export to a customer registered for Tax purposes in one of the Implementing States".
    - Art. 48(3), (4) and (8): a Registrant's supply in the State to another Registrant of crude or refined oil, natural gas or pure hydrocarbons, for resale or energy, is taxed on the recipient, if the recipient declared it in writing before the date of supply; the Cabinet may name other goods or services.
    - Art. 65, Art. 66 (a supply treated as made in an Implementing State gets a document "not labelled 'Tax Invoice'" and without tax) and Art. 67(1) ("within 14 days from the date of supply"; Art. 67(2) lets the Regulation set other periods).
    - Not read: the Arabic text, and whether a 2026 consolidation changes these articles (UNVERIFIED).
  - Cabinet Decision No. 52 of 2017 (the Executive Regulation), English consolidation, the file named in [uae-tax-invoice.md](../compliance/uae-tax-invoice.md) (SHA-256 `04165149a9fde3b0bd2ed33476b244e2e31fdd838d701113347b0924655f8c97`, fetched again with the same hash on 2026-12-24; the server's certificate chain is incomplete, so the file was checked by its hash). Read: Art. 19 (tax due to the extent of a payment or an invoice, the rest later), Art. 59(1)(c), (f) and (l), 59(6) (summary tax invoice) and 59(13) (summary invoice within 14 days of the end of the month) and 70(15) (pp. 60-61: a GCC state is treated as an Implementing State only "Where the GCC State treats the State similarly as an Implementing State in its published legislation" and with "Full compliance with the provisions of the Common VAT Agreement"). The Arabic was not read.
  - Cabinet Decisions No. 91 of 2023 (electronic devices), 127 of 2024 (precious metals and stones) and 153 of 2025 (metal scrap), each adding goods to the domestic reverse charge: named in Eldon's review of #914 (2026-12-23; he read 91/2023 at tax.gov.ae, the other two only as search extracts). Not read for this record: UNVERIFIED.
  - Engine fields, read in a local copy of the accounting app's source (version not confirmed against the pin in `infra/dev/docker/engine-pins.json`, UNVERIFIED):
    - `Sales Invoice.tax_id` is fetched from `customer.tax_id` and is read only.
    - `customer_address` (billing) and `shipping_address_name` (delivery) link to Address records.
    - `advances` rows carry `allocated_amount`; item rows carry `delivery_note`.
    - `posting_date` is reset to today unless `set_posting_time` is ticked.

## Decision

### 1. The six facts: fields, defaults, when they are filled and locked
All six are custom fields on Sales Invoice. A seventh, hidden and read only, `custom_uae_answer_source`, records for each of the five answers whether code suggested the stored value, a person gave or cleared it, or nobody answered (Eldon's review of #916, change 4). The server works this record out on every save and ignores a value sent by the client. PR #916 does: the engine keeps a value a client sends for a read-only field (checked in a local engine image running the pinned Frappe 15.131.0; it resets only fields on a permission level the user lacks), so the code reads the record only from the stored invoice and overwrites the sent value on every save. A new invoice has no stored record: an answer it carries counts as code's when it equals code's own suggestion, otherwise as a person's.
- **Form.** Each answer is the text `Yes` or `No` with a blank option, never a tick box. Blank means nobody answered.
- **Copying.** `no_copy` is set, so a copy made in the form starts with the fields blank. The engine's Amend button and copies made by code keep the old answers: for an amendment, code asks all five answers again on its first save (blank, or a new suggestion), and the supply date stays as copied for the user to correct. A copy made by code keeps its answers, judged as on a new invoice, and the date of supply of the other invoice (a known gap, see Consequences).
- **Locking.** `allow_on_submit` is off, so the engine refuses any change after posting.
- **Which invoices.** Defaults are suggested only when the invoice's Company country resolves to exactly `AE`, by the same rule as the router. Credit and debit notes are left alone: their facts are slice 6, and the page refuses them (`uae_tax_note_unsupported`).

Partner side: form, copying, locking and scope are the coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

**When code acts:**
- On every save of a draft, code suggests a default for each answer that nobody gave, and the form shows it. The user may change it until posting.
- Code renews on every draft save only the answers it suggested itself, from the current facts: the TRN on the invoice, the country of the billing or delivery address record, and (for reverse charge) the buyer's answer. A suggestion can become blank this way, and is then asked.
- An answer a person gave is kept, in any spelling: only an empty field is filled, and a value such as `yes`, `1` or an Arabic word is left for the check at posting, which refuses it. An answer a person cleared stays blank and is asked at posting.
- When the customer changes, all five answers are asked again.
- On posting, nothing is filled. The save that posts (the engine runs its checks again on it) fills nothing either; it only clears a code suggestion that the current facts no longer support, and all five answers when the customer changed in that same save. Posting then checks, and refuses a blank or contradicting answer with every reason in the label catalogue's words.
- After posting, the engine locks the fields.
- The page reads the stored answers. It never fills a default.

This is the stricter reading of the partner's words, and what Eldon proposed (his item 8 on #914).

Partner side: Coordinator's choice under the partner's overnight delegation (2026-12-24): option A, suggestions on the draft only, nothing filled at posting, a blank refused. Not chosen: B, defaults filled again at posting; C, defaults filled at print time; D, no defaults, every fact blank (see "Alternatives rejected"). The partner confirms or changes it in the morning.

| Field | Fact (source) | Default | Why | Changed by the user to |
|---|---|---|---|---|
| `custom_uae_supply_date` | Date of supply, Art. 59(1)(f); Decree-Law Art. 25, 26 | **None: blank** | Art. 25 makes the date of supply the earliest of several events. Some of them the system cannot see: completion of services, payment received outside the invoice. The posting date would be a claim the system cannot support. Help text on the field: "The earliest of: goods handed over, service finished, money received, this invoice's date." | Any date up to the invoice's posting date. A later date is refused at posting (`uae_supply_date_after_issue`), because Art. 25(7) puts the invoice date among the candidates (a later date can be lawful under Art. 26(4); see "Still to answer"). A blank is refused at posting (`uae_supply_date_missing`). An invoice dated more than 14 days after the supply gets a warning on the draft and at posting, never a refusal (Art. 67(1); `uae_invoice_late_after_supply`). |
| `custom_uae_buyer_vat_registered` | Recipient registered, Art. 59(1)(c) | `Yes` only when the invoice carries a TRN (`tax_id`) **and** the billing address is in the UAE; otherwise **blank** | No TRN on file is not proof that the buyer is not registered, and a foreign VAT number can look like a TRN (a Saudi one is also 15 digits). So it is never defaulted to `No`. | `Yes` with no TRN, or `No` with a TRN, is refused at posting (`uae_buyer_trn_missing`, `uae_buyer_trn_unexpected`). A TRN that fails the pack's pattern is refused at print, as today. |
| `custom_uae_reverse_charge` | Art. 59(1)(l) | `No` only when the buyer is **answered** `No` (not registered) and both the billing and the delivery address are in the UAE; otherwise **blank** | Between two UAE registrants reverse charge is ordinary trade for named goods (Decree-Law Art. 48(3), (8); the Cabinet Decisions above, UNVERIFIED). For a buyer or goods abroad, the place of supply decides. Since the registration default is never `No`, this suggestion appears only after a person answered `No`. | `Yes` posts, and the page refuses it with `uae_reverse_charge_unsupported` until slice 5. A blank is refused at posting (`uae_special_cases_missing`). |
| `custom_uae_raised_by_buyer` | Art. 59(9) | `No` | A Sales Invoice is raised by the supplier in its own books. | `Yes`: the page refuses (`uae_buyer_raised_invoice_unsupported`) until slice 5. |
| `custom_uae_agent_supply` | Art. 59(11) | `No` | The engine has no agent record for a sale. Selling as an agent is an exception the user knows about. | `Yes`: the page refuses (`uae_agent_invoice_unsupported`). |
| `custom_uae_implementing_state_supply` | Art. 59(12) | `No` only when both the billing and the delivery address are in the UAE; otherwise **blank** | Goods exported to a buyer registered for tax in an Implementing State are supplied outside the UAE (Art. 27(3)(b)(1)) and need a document not labelled "Tax Invoice" (Art. 66). An Implementing State is a GCC state that applies a tax law and that the Executive Regulation specifies (Art. 1). The English Regulation names none, so which states count today is UNVERIFIED. The Regulation's Art. 70(15) sets two conditions instead: the GCC state treats the UAE likewise in its published legislation, and fully complies with the GCC Common VAT Agreement; whether any state meets both today is UNVERIFIED. A missing delivery address is not the UAE. | `Yes`: the page refuses (`uae_implementing_state_supply_unsupported`). A blank is refused at posting. |

Notes on the table:
- **Addresses.** The country of each address is read from its Address record, only to choose a default, never printed from this read.
- **Accountant.** The accountant may later relax a blank to `No` with a list of goods; until then every answer in doubt is asked.
- **One date of supply.** One date cannot state an advance and the balance (Regulation Art. 19) or a summary invoice of several supplies (Art. 59(6), 59(13)). The page refuses an invoice with an allocated advance (`uae_advance_allocated_unsupported`) or with lines from more than one delivery note (`uae_several_deliveries_unsupported`) until the lawyer says which dates it must show.
- **Who answered.** The hidden seventh field keeps, at posting, whether each answer came from code or a person (Eldon's item 8 on #914). A suggestion the user never touched posts as a suggestion; posting is the user's act on a form that shows it. Not chosen: refusing at posting any answer still marked as a code suggestion until a person confirms it. A draft posted from the list or by code can carry suggestions nobody looked at (a known gap, see Consequences).
- **A customer abroad.** `No` with a number on file is refused unless the billing address is outside the UAE. For a customer abroad it may post, and the page does not print that foreign number as a TRN. A missing billing address, or one without a country, is not abroad: `No` with a number on file is refused at posting, and the message asks for the address. PR #916 does (`uae_buyer_country_needed`); an address the saving user may not read counts as missing, and the print keeps the number of a buyer without a country, so the page refuses it too. The page still refuses a buyer without an address (`uae_buyer_details_missing`).
- **Refusal words.** A blank special case is refused with the name of each blank field. Dates are read as the print reads them (a canonical date; a timestamp is refused). The registration field has help text too: "Yes only when the customer is registered for VAT in the UAE and its TRN is on the invoice. A VAT number from another country is not a TRN."

The partner's own answer (2026-12-20) is "8. A with default answers written and optionally change it by user". The blank supply date departs from "default answers written": it is the one fact the system cannot know. The help texts, the 14-day warning, the two print refusals and the record of who answered go with the choice below.

Partner side: Coordinator's choice under the partner's overnight delegation (2026-12-24): option A, every default in doubt stays blank and is asked (Eldon's changes 1 and 2 on #914). Not chosen: B, the defaults of the first draft (registration from the TRN on file, every special case `No`). The partner confirms or changes it in the morning.

**This narrows ADR-0125 item 5.** That item says "Nothing is assumed". Code may now suggest an answer on the draft. What stays: the page reads only stated answers, posting refuses a blank, and no answer is filled at posting or at print. ADR-0125 is not edited; this record is the narrowing.

**Options considered for the supply date:**
- A, blank and refused (chosen);
- B, the posting date;
- C, the posting date only when the invoice moves stock itself, has no delivery-note link and no allocated advance.

C still misses services and payments made outside the invoice. B can print a false "no different supply date". A is the stricter choice. C can follow, with the accountant's and lawyer's answer, in its own change.

**Field names.** The router's `custom_supply_date` and `custom_buyer_vat_registered` are renamed `custom_uae_supply_date` and `custom_uae_buyer_vat_registered`. A Blueprint field id that becomes a `custom_uae_` name would be taken by the adapter for a quarantined field and restored, hidden, or given a default or options (a pre-filled tax answer). So the engine adapter refuses (PR #916) every entity, field, relation or option step that names such an id, and every `role.upsert` whose `hiddenFields` or `readOnlyFields` name one (`protected_subject`): at plan for adding a field, and before any write for every such step. A Blueprint must name such a field otherwise (for example `emirate`, not `uae_emirate`). Listing the seven in `contracts/engine-rigid-fields.json`, so that the Blueprint compiler refuses them too, is asked of Eldon (his lane).
Partner side: Coordinator's choice under the partner's overnight delegation (2026-12-24): option A, the engine adapter refuses every entity, field, relation or option step that names a `custom_uae_` field; the line in the rigid-fields file is asked of Eldon. The partner confirms or changes it in the morning.

**Install scope.** The fields are installed on every site, by a patch that runs once per site, at install or at the migration that first sees it. A later change to the fields needs a new patch entry; a failed run is repaired with `run-patch --force`. The patch refuses to write when the accounting app's Sales Invoice table is missing. They are hidden from print. Outside a UAE company they stay blank and no code reads them.
- Options:
  - A, every site (chosen);
  - B, only sites that hold a UAE company.
- B misses a company that becomes a UAE company after the migration, which would then post invoices with no facts.
- A adds seven blank columns to Sales Invoice on Saudi and other sites. No print reads them.
- The patch syncs the table on every run and refuses when a field has no column: the engine commits the field records before the table change, so a run whose table change failed would otherwise leave records without columns and report success the next time.
- PR #916 adds the patch to `never_skip_patches`, so `migrate --skip-failing` stops at a failed run instead of passing over it. If the field records were saved and the table change failed, every Sales Invoice save on that site may fail until the repair named in the error is run (not run, UNVERIFIED).

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 2. `templateRef` is the release switch, next to the pack status
- Outside dev and test, the router prints only when both hold:
  - the AE pack's status is `certified` or `regulated`;
  - its `tax_invoice` template's `templateRef` names this layout exactly.
- The reference stays `pending:ae_tax_invoice_mode` until every item of this list is closed:
  - ADR-0125 item 6: the routing, the native Arabic review (ADR-0033), the lawyer's answer on (h) and `AE-release`;
  - point 3 (the standard rate, founders), point 5 (the loader's checks), point 6 (the line treatment), point 7 (the profit margin answer) and point 8 (party facts fixed at posting, the reader's rights) of this record;
  - the accountant's and the lawyer's answers listed under "Still to answer".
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
  - **A (recommended by the coordinator; changes the pack schema and checks for all four countries).** Supersede the Q-657 line narrowly: one evidenced, optional `tax.standardVatRate` per pack, a fraction as text matching `^0\.[0-9]{1,4}$` (`"0.05"` for the UAE), allowed by the pack checks for exactly that path and pattern. A rate change is a new pack version. This keeps the rate with the country's other locked facts, under the pack's signing and pinning. Tier 3.
  - **B.** Rates stay outside packs. A later row decides where the router reads the rate, for example the engine's own tax template on the posted invoice, checked against a rate held in reviewed code. Eldon (review of #914): a rate in reviewed code, as worded here, conflicts with ADR-0031.
  - **C (Eldon's, review of #914, 2026-12-23).** The pack's `tax.taxCodesRef` names a reviewed file (`apps/engine/compliance/ksa/vat_treatments.json` for Saudi Arabia). Saudi Arabia records its rate this way; its file is still a draft and no code follows the reference yet. The UAE pack has the same slot (`pending:ae_vat_treatments`). One reviewed UAE VAT file with the official source and start date, named by the pack, read by the router, with the rate checked at posting so that old invoices still print after a change. It leaves his answer to Q-657 as it is.

Partner side: open founder question, Q-945 in `docs/open-questions.md` (the row reaches `main` with PR #926); not a coordinator's choice, because A would override Eldon's answer to Q-657. Until both founders choose, every standard-rated UAE invoice stays refused.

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
- A sale under the scheme is stated by a further Yes / No answer on the invoice, `custom_uae_profit_margin_scheme`, default `No`. `Yes` is refused, because this layout always prints the VAT amount and Executive Regulation Art. 29(7) asks for an invoice without it.
- It is built with the special cases in slice 5. Until then the scheme is not detected, so a sale under it can print as an ordinary tax invoice with the VAT amount, which Art. 29(7) excludes. Nothing prints outside dev and test, and the profit margin answer is a release condition (point 2).
- Options:
  - A, the profit margin answer later (chosen);
  - B, add it now.
- B widens this slice past the partner's six facts.

Partner side: coordinator's choice under the partner's overnight delegation (2026-12-24), to confirm.

### 8. What is fixed at posting, and whose rights apply
- **Fixed at posting now.** The six answers, and the customer TRN the invoice carries (`tax_id`, read only, fetched from the customer). The UAE print of PR #916 reads only that TRN. (On `main`, the older print adapter falls back to the customer record when the invoice carries none, `bilingual_tax_invoice.py:1946`; the UAE route of PR #916 does not take that value.)
- **Read when the page is printed.** The company, its country, the addresses, the Arabic names and the rounding setting. They are read with the system's rights, not the reader's.
- **Read to choose a default.** The country of the billing and delivery Address, read with the saving user's own rights; without the right to read it the answer stays blank and is asked. PR #916 does.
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
  - whether a blank may become `No` for named goods or customers, special case by special case;
  - designated zones, and sellers with only exempt sales;
  - option C for the supply date;
  - the refusals of point 4.
- **UAE tax lawyer (RULES 33):**
  - the line amount in (h), with or without VAT;
  - the reading of (c);
  - the supply date rule (Decree-Law Art. 25 and 26): whether a supply date after the invoice date may be lawful (Art. 26(4), vouchers, "or supply thereafter"), and the 14-day rule of Art. 67 with the Regulation's exceptions (Art. 59(13), summary invoices);
  - which dates an invoice with an advance (Regulation Art. 19) or a summary invoice of several deliveries (Art. 59(6), 59(13)) must show;
  - whether a TRN on file is enough to state that the customer is registered, and how a foreign VAT number is kept apart from a TRN;
  - which GCC states count as an Implementing State today; if none, whether the answer is always `No`;
  - the reverse-charge goods (Art. 48(3), (8) and the Cabinet Decisions above) and the Art. 29(7) wording.
- **Native Arabic reader (ADR-0033):** every new label in this slice is unreviewed. Nothing prints outside dev and test until it is reviewed.
- Nobody has agreed to any of this yet: not Eldon, not a lawyer, not an accountant.

## Alternatives rejected
- **No defaults, every fact blank.** Rejected by the partner's answer.
- **Defaults filled again at posting.** A user could post an answer nobody saw (Eldon's item 8, our review B-M1).
- **Defaults filled at print time.** The page would claim facts nobody fixed when the invoice was posted.
- **Tick boxes.** An unticked box cannot be told from a question nobody answered.

## Consequences
- **Posting.** A UAE company's invoice no longer posts without a supply date, with a registration answer that is blank or disagrees with the TRN, or with a special case left blank. With the stricter defaults, many invoices (no TRN, an address abroad or missing, a registered buyer) need a person's answer before posting. Sites without a UAE company are unchanged.
- **Automated posting on a UAE company is refused until the facts are set.** Every submit that does not set them is refused, accepted knowingly:
  - POS closing consolidation;
  - Subscription and Auto Repeat;
  - submits through the adapter or the Tool API;
  - bench probes, such as the ERP-014 probe's UAE invoices.

  Refusing at posting is deliberate: the fields lock after posting, so a posted invoice without them could never print.
- **Release.** No UAE invoice prints outside dev and test: the release switch stays `pending`.
- **Field-name clash.** Closed in the adapter by PR #916 (point 1, "Field names"): every entity, field, relation or option step that names a `custom_uae_` field, and every `role.upsert` that hides or locks one, is refused before any write. The compiler's own refusal waits for the line in `contracts/engine-rigid-fields.json` (Eldon's lane).
- **Known gaps, kept for the security review:**
  - code that skips the engine's checks (`flags.ignore_validate`), a direct database write, or `db_set` can change or skip the facts; that is true of every engine check;
  - a company whose country is not exactly `AE` posts with no facts asked, and the router refuses its UAE print (`company_country_missing` or the neutral print's refusal);
  - refusals at posting are shown in English only until the native review, as in the router;
  - a copy made by code keeps the answers and the date of supply of the other invoice;
  - a draft posted from the list or by code can carry suggestions that nobody looked at; the record shows them as given by code;
  - wish of Eldon, 2026-12-24: advances and several deliveries are refused only at print, so such an invoice posts and can then never print; a warning on the draft would help. PR #916 gives it, a warning and never a refusal (`uae_invoice_posts_but_will_not_print`).
- **What follows:**
  - the line treatment field (point 6);
  - the party facts fixed at posting, and the reader's rights (point 8);
  - the standard rate (point 3, founders);
  - the loader checks (point 5);
  - the Saudi-print country rule (point 9);
  - slices 3 to 6 of the row.

## Supersedes
none. It narrows ADR-0125 item 5 ("Nothing is assumed": code may now suggest an answer on the draft; see point 1) and settles the open points of ADR-0125 and of uae-tax-invoice.md for CMP-046. ADR-0125 otherwise stays in force.

## Addendum 2026-12-31 (point 1: a save that suggests nothing, a new customer, an amendment)
Proposed with its pull request under CMP-046; the accepted text above is unchanged. Partner side: proposed by the partner's side, 2026-12-31. Eldon's side: waits for the review of that pull request (Tier 3, ADR-0031, RULES 42).
- **Where it applies.** A save that suggests nothing: a draft of a company outside the UAE, or a credit or debit note. Code suggests nothing there; it keeps the record of who answered.
- **A new customer, an amendment.** "When the customer changes, all five answers are asked again" and "code asks all five answers again on its first save" (six answers today) now hold on every save, also on one that suggests nothing. Every answer is cleared and recorded as nobody's, and the next UAE draft save suggests again where code can. An answer typed in that same save is cleared too: the accepted text does not say, and this takes the stricter way. The date of supply stays as copied. A posted or cancelled invoice is never changed.
- **Three answers rest on facts.** Buyer registration rests on the TRN on the invoice and the billing address. Reverse charge rests on both addresses and the buyer's registration answer. Implementing State rests on both addresses. An address counts as changed when another address record is chosen.
  - An answer to one of these three given on a save that suggests nothing stays tied to its facts, as code's own suggestion is.
  - On such a save, when one of its facts changes, such an answer is cleared and asked at posting, and never replaced by a suggestion, unless it is code's own value ("Yes" for registration, "No" for the other two). Code's own value stays, as any suggestion of code's: it is renewed at the next UAE draft save, and the save that posts clears it when the facts no longer support it.
  - On a UAE draft save, such an answer that is not code's own value is kept while its facts stand and code still suggests an answer; otherwise it is cleared and asked at posting. The save that posts keeps it only when the stored invoice was a UAE draft that is not a note.
- **A person's answer on a UAE draft.** The accepted text "An answer a person gave is kept" stays and wins on an ordinary UAE draft: an answer a person gives there is kept when its facts change later, except on a change of customer, and is checked at posting, as before.
- **Silent.** No message says that an answer was cleared, on the save that clears it or later; posting refuses the blank answer with the existing message on the special cases. An answer typed on a save that suggests nothing, in the same save as a change of one of its facts, is cleared too; on a UAE draft the same answer is kept.
- **What posts now that did not.** A person's own answer, or code's new suggestion shown on a UAE draft, now posts in a few cases where the code before refused: after an amendment or a change of customer, whose old answers are now asked again, and where an answer a person typed on a UAE draft is now recorded as the person's. Our offline check found no invoice that posts an answer nobody gave for its customer and for that invoice.
- Tests: `test_cmp_046_company_trn_real_bench` `test_05` on a real bench (a debit note's draft), and `test_cmp_046_invoice_facts`, among them `test_a_new_customer_asks_all_six_again_on_every_save`, `test_an_amendment_asks_all_six_again_on_its_first_save`, `test_an_answer_given_where_nothing_is_suggested_stays_tied_to_its_facts`, `test_an_answer_is_cleared_when_the_facts_it_rests_on_change`, `test_an_answer_is_kept_while_its_facts_stand`, `test_a_cleared_answer_is_refused_at_posting`.

## Addendum 2, 2026-12-31 (point 1: a person's answer is asked again when its facts change)
Proposed with its pull request under CMP-046. The accepted text and the first addendum above are not edited; this changes two accepted sentences of point 1 and three bullets of the first addendum, and corrects one.
- **Decided.** Partner: answer A, the recommended option, to the card about this point, typed 2026-12-31 15:43Z, verbatim "A for all cards as recommended" ([#950 comment 8258661285](https://github.com/EldonsLogic/Orrery/issues/950#issuecomment-8258661285), row "ADR-0142 point 1 (CMP-046)": "the recommended option"). The card itself was put to the partner in the chat and is not on GitHub; its option A was: clear the answer and ask again. Eldon's side: "clear it and ask again before posting, also when a person typed it on an ordinary UAE draft" (review 6573258156 on #1219), made the condition of its merge yes on #1219 ([comment 8254611395](https://github.com/EldonsLogic/Orrery/pull/1219#issuecomment-8254611395)); both decided by the coordinator on Eldon's general word of 2026-12-30. Eldon's own word is still owed.
- **What changes.** Point 1, "An answer a person gave is kept": it is now kept only while the facts it rests on stand. When one of those facts changes in a later save and the answer is left as it was, the answer is cleared and posting refuses it until a person answers again; code does not suggest in its place, also where it would suggest the same value. This holds on a UAE draft save, on the save that posts, and on a draft saved as a note or for another company. Point 1, "The save that posts ... only clears a code suggestion that the current facts no longer support, and all five answers when the customer changed in that same save": that save now also clears a person's answer whose facts changed in it. It replaces the first addendum's bullet "A person's answer on a UAE draft".
- **Which facts.** As in the first addendum: registration rests on the TRN on the invoice and the billing address, reverse charge on both addresses and the buyer's registration answer, Implementing State on both addresses. An address counts as changed when another address record is chosen, as there, and now also when its record was edited after the invoice was last saved (asked again once after any edit of it, a phone number too); this extends the first addendum's bullet "Three answers rest on facts". Raised by the buyer, agent and profit margin rest on no fact of the invoice in code's suggestions, so only a new customer or an amendment asks them again. Which facts each answer rests on follows code's suggestions; it is not a sourced reading of UAE law (UNVERIFIED, for the accountant and the lawyer).
- **Given again in the same save.** On a UAE draft, an answer the person changes in the same save as one of its facts is a new answer, given with the new facts, and is kept. On a note or another company's draft the first addendum stands.
- **An address record edited.** The partner's side added it to the same rule. The record's time is read with the saving user's own rights, as its country is, at most once per address and save, and only when a person's answer that rests on it is left as stored; the time compared is that of the invoice as last saved, never a time sent with the save. It holds on a UAE draft save, on the save that posts, and on a draft saved as a note or for another company; on such a draft an answer under code's letter that is not code's value is cleared too when this save's company or the stored invoice's is a UAE company, and a draft that was never a UAE company's is not changed. An answer given in the save in which the edit is first noticed is a new answer and is kept, also on a note's or another company's draft. A read of the record's time that fails stops a UAE draft save and the save that posts. When the save that posts clears an answer, posting is refused and nothing is stored; saving the draft once clears it, and once it is answered again the invoice posts.
- **Code's own value.** A suggestion of code's is renewed from the new facts on a UAE draft save, as before, so a value that is still right is not asked again.
- **A message.** On a UAE draft save and on the save that posts, one message names the answers cleared because a fact they rest on changed (label `uae_answers_asked_again`, English and Arabic, the Arabic waiting for the native review, ADR-0033). The first addendum's bullet "Silent" still holds for: a save of a note or another company's draft; a new customer and an amendment's first save; a suggestion of code's that becomes blank; and an answer given on a save that suggests nothing that a UAE draft save clears because code no longer suggests an answer, with no fact changed.
- **Correction to the first addendum** (review 6574299140 on #1219, Low 3). In its bullet "Silent", "An answer typed on a save that suggests nothing, in the same save as a change of one of its facts, is cleared too" lacks "unless it is code's own value", as its bullet "Three answers rest on facts" says.
- **Recorded as decided** in `docs/open-questions.md` (Q-1045).
- Tests: `test_cmp_046_invoice_facts`, classes `TestAskedAgain` and `TestAddressRecordEdited`, and `test_cmp_046_company_trn_real_bench` `test_06` on a real bench (with an address record edited after the last save).

## Addendum 3, 2026-12-31 (messages in the person's language; an address record's time)
Proposed with its pull request under CMP-046. The accepted text and addenda 1 and 2 above are not edited.
- **Messages in the person's language.** Every message of the UAE invoice facts (the warnings on the draft, the answers asked again, and the refusals at posting with the names they add) is put together from the label catalogue in the person's language: Arabic when the engine's language for the request (the user's own language, else the site's) starts with "ar", English otherwise, the way the app's other messages choose it. A name or number put inside Arabic words is isolated, so it keeps its own direction, and a list takes the Arabic comma. The English words stay as they were, except the one below. For these messages this replaces the accepted known gap "refusals at posting are shown in English only until the native review, as in the router" (Consequences); the router's own refusals are not changed. The Arabic words are drafts until the native review (ADR-0033). They are shown on screen before it, as the app's other messages are (a refused Hijri date, a refused rule); printed documents keep their own lock.
- **The way out, in the message.** `uae_answers_asked_again` now says: answer again, save the draft, then post; if the form still shows an old answer, clear it and save the draft first (review 6577509369 on #1238, Low).
- **An address record's time.** The record's time is still read with the saving user's own rights, as its country is (addendum 2). A save or a posting with the own rights of a person who may not read the customer's billing or delivery address on the invoice is refused by the engine itself, before these checks run, and changes nothing; the next save by a person who may read it compares the time. A read of the time that fails on a save of a note or of another company's draft counts as an edit there, so the answer is asked again; it never stops that save. The time is read there only for an answer given on a UAE draft, or for one under code's letter when this save's company or the stored invoice's is a UAE company, so a draft that was never a UAE company's is not changed.
- **Correction to addendum 2.** Its bullet "Recorded as decided in `docs/open-questions.md` (Q-1045)": the entry Q-1045 is added by its own pull request (#1243), still open when this was written (2026-12-31). Until that merges, the decision stands in addendum 2's bullet "Decided".
- **Eldon's own answer to addendum 2.** [#950 comment 8263182342](https://github.com/EldonsLogic/Orrery/issues/950#issuecomment-8263182342), Eldon's own answer, by button, relayed by the coordinator of Eldon's side, 2026-12-31. Asked: "#1238, the UAE tax change in the message above: may your partner's side merge it? They ask for your own word because it is about tax. No UAE customer is live." Answered: "Yes, approve and merge (Recommended)". "For exactly the head d4486ea039f4717050f2627b467b24c343b75a70"; "It is a click, not a read of the code." It covers merging #1238 (addendum 2) at that head. The formal approval on #1238 (review 6577816004) says that the rule of addendum 2 was shown in plain words right before the question and that no separate question about point 1 was asked. It is not Eldon's read of the text, it is not the ADR-0031 line-by-line record, and it does not cover this addendum.
- Tests: `test_cmp_046_invoice_facts`, classes `TestMessagesInThePersonsLanguage` and `TestAddressRecordEdited`; `test_erp_030_label_catalogue` (the catalogue's fingerprints); `test_cmp_046_company_trn_real_bench` `test_06` on a real bench (an Arabic user; a person who may not read the delivery address, whose own save the engine refuses).
