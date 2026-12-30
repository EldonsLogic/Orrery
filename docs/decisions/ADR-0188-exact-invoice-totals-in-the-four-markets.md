# ADR-0188: Exact invoice totals in the four markets, and what the UAE refuses at posting because of its total

Status: Proposed
Owner: partner
Approved by: pending. Both founders said yes to the rule (below); this record and its code wait for both founders' approval of the pull request. Money setting and tax refusal (ADR-0031): Eldon's line-by-line read and the RULES 42 security review.
Founders' answers to rows 1a, 1b and 1c of the question https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202565111:
- The partner, 2026-12-29: "A as recommended for all." (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202925967, card 43: "Off at company set-up in all four countries; then refuse at posting what can never be printed in the UAE").
- Eldon, 2026-12-30, by button: "Exact totals, all four (Recommended)" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231768566). The option said: "UAE, Saudi Arabia, Egypt and Qatar; UAE tax invoices we could not print are then refused at posting; cash customers without small coins need a small write-off."
- Eldon, 2026-12-30, by button, to "A UAE company with no tax number sells with a discount taken off the grand total. May its plain invoice print (#1186)?": "Yes, print it (Recommended)" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8230117834).

Asked of both founders on 2026-12-30 (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8234330179), each card on its own:
- Card 1, how far exact totals reach: the three extras marked (P) below, and the effect on a return against an earlier invoice (point 2); corrected in https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235016156 (both directions, and a new option C). Eldon, 2026-12-30, by button: "Yes to all three (Recommended)" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235750934), option A; a click, not a read of the code. The partner has not answered.
- Card 2, the discount off the grand total for a company without a TRN (Consequences). Eldon, 2026-12-30, by button: "Keep the older rule (Recommended)" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235754475); a click, not a read of the code. The partner has not answered.

Nothing marked (P) is decided until the partner answers card 1 too.

Plan ID: CMP-046.

## Context
[ADR-0033](ADR-0033-v1-valuation-rounding-and-arabic-review.md) line 25 left the rounded total open: "a separate, per-market choice and is not decided here."

Read in the engine's source at the pinned versions (frappe 15.131.0, erpnext 15.129.2, `infra/dev/docker/engine-pins.json`), in the pinned image, 2026-12-30; source read and measured in that image. On a real bench of our own (2026-12-30) the dirham had 0.01 from our install, AED 105.35 posted exact, and with the fraction blanked it became 105.00 and posting was refused (`test_cmp_046_company_trn_real_bench`, `test_04`):
- The rounded total is the grand total rounded to the currency's smallest fraction (`set_rounded_total`, `erpnext/controllers/taxes_and_totals.py` lines 904-936); the difference is stored as `rounding_adjustment`, and the customer owes the rounded total.
- With no smallest fraction on the currency record, the rounding is to whole units (`round_based_on_smallest_currency_fraction`, `frappe/utils/data.py` lines 1196-1210). Measured: AED 105.35 gives 105.00.
- The engine's country list (`frappe/geo/country_info.json`) gives no smallest fraction for AED, SAR, EGP or QAR, nor for KWD, BHD, OMR or JOD. USD gets 0.01 from an engine migration.
- Each invoice has its own switch (`disable_rounded_total`, default "0"; `accounts_controller.py` lines 3205-3209). The global switch in Global Defaults only sets that field's default, which a person can untick on any invoice.

So a new company in any of our four markets bills AED 105.35 as 105.00 unless the person ticks the invoice's switch that turns the rounded total off. The UAE invoice pages refuse to print such a total (`uae_rounded_total_unsupported`, ADR-0142), and posting did not stop it.

Eldon's side read: "set the smallest fraction (0.01) for every currency a company may invoice in". Corrected in one point: 0.01 on a currency with three decimals would round a correct amount (KWD 1.234 gives 1.23, measured). So the build gives each currency of its list its own minor unit; for the three-decimal currencies that is proposal (P) (c) below.

## Decision
1. **Exact totals at company set-up in the four markets (rows 1a and 1c).** What the founders answered: when our app is installed on a company's site in the UAE, Saudi Arabia, Egypt or Qatar, the dirham, the Saudi riyal, the Egyptian pound and the Qatari riyal get the smallest fraction 0.01, so totals are no longer rounded to whole units. Sites are set up only in the four markets (the set-up script refuses any other country; the adapter knows only these four). The build sets the fraction on each currency of the list our pages print and check (`CURRENCY_PLACES`), and goes further than the answer in three ways, each a proposal:
   - (a) (P), asked of both founders in comment 8234330179; Eldon yes (8235750934), the partner not answered: it also runs once on each existing site at its next migration (point 2).
   - (b) (P), asked of both founders in comment 8234330179; Eldon yes (8235750934), the partner not answered: the setting is a currency record, so it holds for the whole site: quotations, orders and purchase documents follow it as invoices do.
   - (c) (P), asked of both founders in comment 8234330179; Eldon yes (8235750934), the partner not answered: the Kuwaiti dinar, the Bahraini dinar and the Omani rial get 0.001 (three decimals).
   - The US dollar and the euro are on the list too and get 0.01 where none is set. The engine ships 0.01 for both (on a new site of ours, 2026-12-30, both had it already), so nothing changes there; no founder was asked about them by name.
   - Measured in the pinned image over every amount up to 2,000.00 and 300,000 random ones, both signs: with these fractions the rounded total equals the grand total at the currency's precision (2 or 3 places), so AED 105.35 stays 105.35 and nothing is rounded away.
   - Not touched: a currency that already has a fraction (for example USD 0.01, or a fraction a person set), a currency not on the list (see "Not decided here"), and a currency record that does not exist on the site. The codes skipped for a missing record are printed by the install or migration.
   - It runs once per site. A fraction a person blanks later, or a currency added to the list later, is not set again by itself; the posting refusal (point 4) still stops a rounded UAE invoice.
   - If the fraction cannot be set or does not read back, or the open drafts (point 2) cannot be counted, installing or migrating stops with the cause and the commands that repair it.
   - We compute nothing: the engine rounds as before, now to the minor unit.
2. **Existing companies ((P) (a): Eldon yes, the partner not answered).** The migration changes no posted document; their stored totals stay. A posted document is worked out again only when the engine recalculates it later, as in the cases below. A draft takes the exact total at its next save or posting, because the engine recalculates its totals then, and nobody is told at that moment. So the migration prints, for the operator, how many open drafts per document type carry a rounding adjustment in a currency it changed: a count, no names (a document's name can carry a customer's name) and no amounts; it changes no draft.
   - A return against an invoice posted before the change: measured on a real bench of our own, 2026-12-30. On the code before this record, with the dirham's fraction blank, a UAE company without a TRN posted AED 105.35 at a rounded total of 105.00 (adjustment -0.35) and AED 105.65 at 106.00 (+0.35). The migration then set 0.01. A full return of each, made with the engine's own return function, was accepted and posted at -105.35 and -105.65. The engine keeps a return's open amount on the return itself (`update_outstanding_for_self` on), so each original stays open at 105.00 and 106.00 and each return at -105.35 and -105.65. On the customer's account that leaves 0.35 in the customer's favour for the first (0.35 too much credit) and 0.35 still owed for the second. So such a return is off by the old rounding adjustment, in either direction. These returns were measured while the UAE VAT rate file is unsigned, when a note gets no posting check of ours; not measured with a signed file.
   - By reading the engine's source (erpnext 15.129.2), not run: the same recalculation reaches three more cases. In each, the new or changed document is rounded to the new fraction (`set_rounded_total`, `erpnext/controllers/taxes_and_totals.py` line 904), while the earlier document keeps its rounded total:
     - An invoice or order made after the change from a quotation or order posted before it. The engine's mapping works the new document's totals out again (`quotation.py` lines 467 and 610, `sales_order.py` line 1342). A quotation of 105.35 posted at 105.00 is billed at 105.35: an old quote of 105.00 may be billed as 105.35. This is the second cost Eldon was told of with card 1 (8235750934).
     - A return against a supplier's bill posted before the change. It is made by the same return function (`erpnext/controllers/sales_and_purchase_return.py` line 925) and keeps its open amount on itself by default (`update_outstanding_for_self`, default 1), while the bill was booked to the supplier at its rounded total (`purchase_invoice.py` line 1087). So the supplier's account is off by the old rounding adjustment, as for a sales return.
     - A posted order whose items are changed afterwards with the engine's update of items (`update_child_qty_rate`, `erpnext/controllers/accounts_controller.py` line 4668; sales and purchase orders, and also quotations and supplier quotations). It works the totals out again (line 5107) and saves them, so the order's stored total becomes the exact total.
     - Card 1 and its correction name only the return against a customer's invoice. The first of these three cases was named to Eldon with his answer (8235750934); the other two were put to no founder.
   - What to do about such returns is card 1 of comment 8234330179, as corrected in comment 8235016156: A, write both directions in this record (done here); B, new companies only; C, as A, and the migration also lists the affected invoices for a person to settle. Eldon answered A (8235750934); he was told both costs: an invoice posted rounded before the change and then fully credited is off by the rounding, and an old quote of 105.00 may be billed as 105.35. The partner has not answered. Nothing is built for it.
   - On the same bench the migration printed "Sales Invoice 2" for the two open drafts with a rounding adjustment, and their stored totals were unchanged.
3. **Cash customers without small coins need a small write-off** (Eldon's words in the option he chose). We build none here. What was checked, by reading: the engine offers a write-off on the invoice itself only for point of sale (`erpnext/accounts/doctype/sales_invoice/sales_invoice.py`, around line 1285, erpnext 15.129.2), and our adapter and importer have no write-off. Not checked: a deduction on the payment, or a journal entry, in the engine. Who builds the write-off, and where, needs a plan row; none is made here.
4. **Refused at posting in the UAE (row 1b).** For a UAE company, posting a sales invoice that is not a note is refused, with the reason and the way out, when:
   - its total is still rounded (`uae_rounded_total_not_postable`): every UAE company, because the tax invoice page and the plain invoice page both refuse it. The way out: switch off the rounding of the total on the invoice, save and post again. A rounding adjustment that cannot be read is refused too. Who switches it off: today no contract, service or screen of ours offers that switch (`disable_rounded_total`); only the opening importer sets it, on opening invoices. So outside the engine's own form, which customers do not see, the way out is not open yet. On a site with the fraction set the case should not arise; a fraction a person set coarser (for example 0.05) is kept and then refuses most UAE invoices, and the way out for that is to set the fraction back to 0.01.
   - its invoice discount is taken off the total after VAT (`uae_discount_after_vat_not_postable`), unless it is a plain sale of a company without a TRN ([ADR-0183](ADR-0183-uae-party-facts-as-built.md) point 7). The way out: take the discount off the total before VAT. If the company's record cannot be read, it is refused.
   - The tests are the pages' own: a rounding adjustment that is not 0, and a basis "Grand Total" (spaces trimmed) with a discount that is not 0.
   - The draft is warned of both under the heading of what will not post.
5. **Not refused at posting.**
   - A plain invoice of a company without a TRN with a discount off the grand total: it prints (Eldon, 8230117834). The site rule of ADR-0135 still refuses saving it (Consequences).
   - A credit or debit note: not judged here. While the rate file is unsigned a UAE note gets no posting check, so a rounded note still posts today; once it is signed, the note's own checks (ADR-0179 point 8) refuse a rounded total.
   - On a plain invoice, a cash or non-trade discount: the plain page refuses it and the draft is warned, but it still posts, as before.
   - Every other reason the page can refuse a posted invoice that ADR-0183 point 1 lists as not caught, apart from these two.
   - Our check: of 72 invoice cases, every case now refused at posting was already refused by the page, and no print outcome changed.

## Alternatives rejected
- 0.01 for every currency (Eldon's side's read): it rounds three-decimal amounts. Whether those currencies are set at all is (P) (c): Eldon yes (8235750934), the partner not answered.
- Only the global switch for rounded totals: it is a default a person can untick per invoice, so the posting check would still stop every invoice that is not a whole unit.
- Refuse a rounded total at posting without changing the setting: it would stop every UAE invoice that is not a whole dirham (8202565111).

## Consequences
- A customer of a company set up in the four markets owes the exact total.
- A person who rounds a UAE total by hand can no longer post it; the words say how.
- Built under CMP-046 for the UAE refusal. Eldon's side proposed PLT-003 to hold the setting for all four markets (8231768566); that row is not changed here.
- The site rule of ADR-0135 already refuses saving a sales invoice with a discount after VAT (except a return against an earlier invoice). So the plain invoice of 8230117834 cannot be saved on a site that has that rule: the first read of this record's pull request ran the stored rule on such an invoice and it was refused. This record does not change that. Whether to keep the older rule or let these companies discount the grand total is asked of both founders in comment 8234330179, card 2. Eldon: "Keep the older rule (Recommended)" (8235754475), by button, a click, not a read of the code. The partner has not answered; nothing here changes the older rule.
- The plain-invoice page's code for a rounded total (`uae_plain_invoice_rounded_total_unsupported`) stays; the draft now names the refusal at posting in its place.

## Not decided here
- The three extras marked (P) in point 1, and what to do about returns against invoices posted before the change (point 2): asked in comment 8234330179, card 1, corrected in comment 8235016156; Eldon answered A (8235750934), the partner has not answered.
- Currencies not on the list: no fraction is set, so their totals still round to whole units (silently in Saudi Arabia, Egypt and Qatar; in the UAE posting refuses a rounded total). On a new site of ours (2026-12-30) these common currencies had no fraction: the pound sterling, the Indian and Pakistani rupees, the Turkish lira, the Lebanese pound, the Canadian and Australian dollars, the Jordanian dinar, the Philippine peso, the Bangladeshi taka, the Sri Lankan and Nepalese rupees, the Iraqi dinar, the Moroccan dirham, and the Sudanese and Syrian pounds. Of the common ones only CHF (0.05), CNY, EUR, USD and YER ship one. Our pages print only the nine currencies of `CURRENCY_PLACES`. The Jordanian dinar is left alone on purpose: its data says 100 fraction units but shows 3 places, and we do not guess.
- A site whose precision for a currency is set apart from the currency's own (`currency_precision` in System Settings): the measurement holds for precisions 2 and 3 only.
- The write-off for cash customers (point 3).
- Whether posting should also refuse a cash or non-trade discount on a plain invoice (point 5).
- The UAE tax adviser's confirmation of the plain invoice (ADR-0183, Q-1031).

## Supersedes
None. ADR-0033, ADR-0142 and ADR-0183 stay as they are. This record narrows ADR-0183 point 1's list of reasons that still post by two: a discount after VAT, except on a plain sale, and a rounded total.
