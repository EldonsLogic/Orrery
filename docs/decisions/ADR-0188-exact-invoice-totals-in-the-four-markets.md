# ADR-0188: Exact invoice totals in the four markets, and what the UAE refuses at posting because of its total

Status: Proposed
Owner: partner
Approved by: pending. Both founders said yes to the rule (below); this record and its code wait for both founders' approval of the pull request. Money setting and tax refusal (ADR-0031): Eldon's line-by-line read and the RULES 42 security review.
Founders' answers to rows 1a, 1b and 1c of the question https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202565111:
- The partner, 2026-12-29: "A as recommended for all." (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202925967, card 43: "Off at company set-up in all four countries; then refuse at posting what can never be printed in the UAE").
- Eldon, 2026-12-30, by button: "Exact totals, all four (Recommended)" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231768566). The option said: "UAE, Saudi Arabia, Egypt and Qatar; UAE tax invoices we could not print are then refused at posting; cash customers without small coins need a small write-off."
- Eldon, 2026-12-30, by button, to "A UAE company with no tax number sells with a discount taken off the grand total. May its plain invoice print (#1186)?": "Yes, print it (Recommended)" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8230117834).

Plan ID: CMP-046.

## Context
[ADR-0033](ADR-0033-v1-valuation-rounding-and-arabic-review.md) line 25 left the rounded total open: "a separate, per-market choice and is not decided here."

Read in the engine's source at the pinned versions (frappe 15.131.0, erpnext 15.129.2, `infra/dev/docker/engine-pins.json`), in the pinned image, 2026-12-30; source read and measured in that image. On a real bench of our own (2026-12-30) the dirham had 0.01 from our install, AED 105.35 posted exact, and with the fraction blanked it became 105.00 and posting was refused (`test_cmp_046_company_trn_real_bench`, `test_04`):
- The rounded total is the grand total rounded to the currency's smallest fraction (`set_rounded_total`, `erpnext/controllers/taxes_and_totals.py` lines 904-936); the difference is stored as `rounding_adjustment`, and the customer owes the rounded total.
- With no smallest fraction on the currency record, the rounding is to whole units (`round_based_on_smallest_currency_fraction`, `frappe/utils/data.py` lines 1196-1210). Measured: AED 105.35 gives 105.00.
- The engine's country list (`frappe/geo/country_info.json`) gives no smallest fraction for AED, SAR, EGP or QAR, nor for KWD, BHD, OMR or JOD. USD gets 0.01 from an engine migration.
- Each invoice has its own switch (`disable_rounded_total`, default "0"; `accounts_controller.py` lines 3205-3209). The global switch in Global Defaults only sets that field's default, which a person can untick on any invoice.

So a new company in any of our four markets bills AED 105.35 as 105.00 unless the person ticks the invoice's switch that turns the rounded total off. The UAE invoice pages refuse to print such a total (`uae_rounded_total_unsupported`, ADR-0142), and posting did not stop it.

Eldon's side read: "set the smallest fraction (0.01) for every currency a company may invoice in". Corrected in one point: 0.01 on a currency with three decimals would round a correct amount (KWD 1.234 gives 1.23, measured). Each currency gets its own minor unit instead.

## Decision
1. **Exact totals in the four markets (rows 1a and 1c).** When our app is installed on a company's site, and once on each existing site at its next migration, the smallest fraction is set on each currency of the list our pages print and check (`CURRENCY_PLACES`):
   - 0.01 for the dirham, the Saudi riyal, the Egyptian pound, the Qatari riyal, the US dollar and the euro;
   - 0.001 for the Kuwaiti dinar, the Bahraini dinar and the Omani rial.
   - Measured in the pinned image over every amount up to 2,000.00 and 300,000 random ones, both signs: with these fractions the rounded total equals the grand total at the currency's precision (2 or 3 places), so AED 105.35 stays 105.35 and nothing is rounded away.
   - Not touched: a currency that already has a fraction (for example USD 0.01, or a fraction a person set), a currency not on the list (the Jordanian dinar among them), and a currency record that does not exist on the site.
   - The setting is a currency record, so it holds for the whole site: quotations, orders and purchase documents follow it as invoices do. Sites are set up only in the four markets (the set-up script refuses any other country; the adapter knows only these four).
   - It runs once per site. A fraction a person blanks later, or a currency added to the list later, is not set again by itself; the posting refusal (point 4) still stops a rounded UAE invoice.
   - If the fraction cannot be set or does not read back, installing or migrating stops with the cause and the commands that repair it.
   - We compute nothing: the engine rounds as before, now to the minor unit.
2. **Existing companies.** Posted documents keep their stored totals; nothing is recalculated or changed. A draft takes the exact total at its next save or posting, because the engine recalculates its totals then.
3. **Cash customers without small coins need a small write-off** (Eldon's words in the option he chose). We build none here.
4. **Refused at posting in the UAE (row 1b).** For a UAE company, posting a sales invoice that is not a note is refused, with the reason and the way out, when:
   - its total is still rounded (`uae_rounded_total_not_postable`): every UAE company, because the tax invoice page and the plain invoice page both refuse it. The way out: switch off the rounding of the total on the invoice, save and post again. A rounding adjustment that cannot be read is refused too.
   - its invoice discount is taken off the total after VAT (`uae_discount_after_vat_not_postable`), unless it is a plain sale of a company without a TRN ([ADR-0183](ADR-0183-uae-party-facts-as-built.md) point 7). The way out: take the discount off the total before VAT. If the company's record cannot be read, it is refused.
   - The tests are the pages' own: a rounding adjustment that is not 0, and a basis "Grand Total" (spaces trimmed) with a discount that is not 0.
   - The draft is warned of both under the heading of what will not post.
5. **Not refused at posting.**
   - A plain invoice of a company without a TRN with a discount off the grand total: it prints (Eldon, 8230117834).
   - A credit or debit note: not judged here. While the rate file is unsigned a UAE note gets no posting check, so a rounded note still posts today; once it is signed, the note's own checks (ADR-0179 point 8) refuse a rounded total.
   - On a plain invoice, a cash or non-trade discount: the plain page refuses it and the draft is warned, but it still posts, as before.
   - Every other reason the page can refuse a posted invoice that ADR-0183 point 1 lists as not caught, apart from these two.
   - Our check: of 72 invoice cases, every case now refused at posting was already refused by the page, and no print outcome changed.

## Alternatives rejected
- 0.01 for every currency (Eldon's side's read): it rounds three-decimal amounts.
- Only the global switch for rounded totals: it is a default a person can untick per invoice, so the posting check would still stop every invoice that is not a whole unit.
- Refuse a rounded total at posting without changing the setting: it would stop every UAE invoice that is not a whole dirham (8202565111).

## Consequences
- A customer owes the exact total in the four markets.
- A person who rounds a UAE total by hand can no longer post it; the words say how.
- Built under CMP-046 for the UAE refusal. Eldon's side proposed PLT-003 to hold the setting for all four markets (8231768566); that row is not changed here.
- The site rule of ADR-0135 already refuses saving a sales invoice with a discount after VAT (except a return against an earlier invoice). So, by our reading of the code (not tried on a tenant site), the plain invoice of 8230117834 cannot be saved on a site that has that rule. This record does not change that, and it is left for the founders.
- The plain-invoice page's code for a rounded total (`uae_plain_invoice_rounded_total_unsupported`) stays; the draft now names the refusal at posting in its place.

## Not decided here
- Currencies not on the list (the Jordanian dinar and others): no fraction is set.
- A site whose precision for a currency is set apart from the currency's own (`currency_precision` in System Settings): the measurement holds for precisions 2 and 3 only.
- The write-off for cash customers (point 3).
- Whether posting should also refuse a cash or non-trade discount on a plain invoice (point 5).
- The UAE tax adviser's confirmation of the plain invoice (ADR-0183, Q-1031).

## Supersedes
None. ADR-0033, ADR-0142 and ADR-0183 stay as they are. This record narrows ADR-0183 point 1's list of reasons that still post by two: a discount after VAT, except on a plain sale, and a rounded total.
