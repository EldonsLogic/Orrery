# ADR-0172: A figure counts a document on its booking date, the date the books use

Status: Proposed
Owner: eldon
Approved by: pending. Needed: Eldon's line-by-line review and a security review by a different model (RULES 42). The partner's side writes the event (Q-670).

Plan ID: OPR-008. Tier 3 (which month a money figure belongs to; Event stream contract).

## Context
A month in a figure was cut at 00:00 UTC by `occurred_at`, the moment an event was written. An invoice issued on 1 December at 01:30 in Riyadh counted in November, and one booked on 30 November and entered on 2 December counted in December. The ledger does neither: it books by the posting date. So a report could disagree with the books about the same month. The [semantic layer](../product/semantic-layer.md) named time zones as a follow-up; the company's time zone alone would cure only the first case.

Nothing emits `document.issued` yet (Q-670), so no figure with the old rule was ever given on real records.

## Decision
1. **Which date counts.** An invoice, a credit note or a payment counts on its booking date (`posting_date`), whatever the moment of entry. The date the ledger uses is the only one with which a report and the ledger agree on a month.
2. **The event carries it.** `document.issued` gets the required field `posting_date`: a real calendar day of the years 2000 to 2099, without a time and without a zone, checked in every data class (Event stream 0.10.0; 0.6.0 is #1006, 0.7.0 is #1090, 0.8.0 is #1097, 0.9.0 is #1098). The engine's event writer copies it from the document in the same transaction (partner's lane, with the other fields of Q-670). It is required although a new field is usually additive (events section 2): nothing has ever written this type, so no producer and no stored event changes, and an undated document that is once in the stream cannot be repaired. An event is never changed, a second one with the same id is not read, and the metric layer does not follow `causation_id`. A date that is real but wrong is corrected as in the books: the document is cancelled and issued again. The event of a payment has no registered type yet; when it gets one, it carries the same field, required too.
3. **No date, no figure.** A document or payment without a readable `posting_date` refuses every figure that reads its type (`MET-006`), for every month, because nobody can tell which month it belongs to. The contract keeps such a document out; this rule stands behind it. `occurred_at` never stands in for it: that would be a wrong month that looks right.
4. **What has no booking date** (a message, a sign-in, a stock count without a document) will count by the company's local day of `occurred_at`, from local midnight to local midnight by the rules of its time zone. No metric reads such an event today, so nothing is built for it.
5. **What the person reads.** The sentence beside a figure (`counting`, [ADR-0168](ADR-0168-running-a-saved-report.md)) says: the booking dates covered, that the booking date is the date in the books and not the day of entry, that a figure can still change when a document is entered late, and that a cancelled document is not taken off yet. The last sentence also stands beside the figure of `metric.query`; it goes when OPR-047 takes cancelled documents off, and a test holds both together.
6. **The guard of the event stream lets exactly this date through.** In financial data it takes any date for a phone number, which also stops a birth date. Only `posting_date` directly in the data of `document.issued`, holding a real calendar day of the years 2000 to 2099, is now allowed; the event of a payment joins when it has a type. A birth date of these years under this one key would pass; under any other key it is stopped.

## The cases
| Case | What happens |
|---|---|
| Booked on 30 November, entered on 2 December | Counts in November. November's figure changes on 2 December, as in the ledger. |
| Corrected by a credit note | The credit note has its own booking date and changes that month. The month of the invoice stays. |
| Cancelled after posting | The ledger keeps the entry and books a reversal on the day of cancelling (`enable_immutable_ledger`, Q-23; `make_reverse_gl_entries` in [ERPNext v15.129.2](https://github.com/frappe/erpnext/blob/v15.129.2/erpnext/accounts/general_ledger.py), read 2026-12-25). **The figures do not follow the ledger here, before and after this decision: a cancelled invoice stays in the revenue, in the number of invoices and in the receivables, and an invoice that is cancelled and issued again counts twice.** The sentence beside every figure says that a cancelled document is not taken off yet. Two things are missing. The writer must report the cancellation with the date of its reversal (partner's lane, Q-670). The metric layer must take the amount off in the month of that date; it reads only `document.issued` and `payment.created`, so it would pass over such an event (OPR-047, with a decision record of its own). No figure on real records may be switched on before both are there. |
| A closed month | The ledger refuses an entry dated in a closed period, except from a person with the right to book into it; then the figure follows the ledger. Reports keep no copy of a figure and need no rule of their own. |
| Summer time in Egypt | A day has no hours here, so nothing moves. Only "today" depends on the clock; it already follows the rules of the time zone. |
| The company changes its time zone | Every month stays as it was. Only "today" follows the new zone. |
| A document booked on a day to come | Counts in its own month. A balance of today leaves it out. |

## Old and new figures never mix
Figures are kept only in the memory of a process and in the snapshot of one request, so none outlives a new version. The one thing that leaves the service is the `watermark` of a report row, which says whether anything changed; its key label is now `v2`, so a mark of the old rule never matches one of the new. A shared cache (Q-562) must have the counting rule in its key. The metric ids stay: their figures were never given on real records, and the rule was announced as open.

## Alternatives rejected
- **Only move the cut to the company's midnight:** a document entered late still lands in another month than in the ledger, and a change of time zone would move old figures.
- **Use `occurred_at` when the date is missing:** a wrong figure without a sign of it.
- **Leave the field optional, as new fields usually are:** one undated document would stop every figure of a company with no way to repair it.
- **Let a later event repair an undated one through `causation_id`:** the metric layer would need a rule for corrections of its own, for a case the contract can keep out.
- **The date written on the document** (for a supplier's invoice it can differ from the booking date): the ledger does not use it.
- **New metric ids for the new rule:** two figures with the same name and different months, while the old one was never used.
- **Allow every date in financial events:** it would let a birth date through under any key.

## Consequences
- A writer that does not know the booking date cannot write the event. It must not pass over such a document in silence; what it does then belongs to its own design (Q-670).
- A figure of a past month can change until the month is closed. The sentence beside it says so.
- Arabic texts are unreviewed (ADR-0033).

## Supersedes
none (it replaces the section "What a month is today" of ADR-0168, which is also Proposed)
