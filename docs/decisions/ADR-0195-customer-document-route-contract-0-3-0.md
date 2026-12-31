# ADR-0195: Customer document route contract 0.3.0: three statement refusals and the limits of card 32

Status: Proposed
Owner: eldon
Approved by: pending. No founder has read this record or the contract text. What the founders did answer is quoted under Context. Tier 3 (contract, security): a review by a model other than the author's, the RULES 42 security review, the other side's approval of the final head and a founder's card (ADR-0164).

Plan ID: ERP-025.

## Context
The engine method of the customer document route prints a statement since #1221 (merged as `c4730703`). It hands back three refusal codes that [`contracts/document-routes.md`](../../contracts/document-routes.md) 0.2.0 does not list, and it works with other limits than that version states. A gateway built to 0.2.0 would answer `500 other` for the three codes. [ADR-0145](ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md) section 5 (Accepted) keeps the route off until the contract names the codes, the 250 entries, the slots per processor and the statement's order. `contracts/README.md` rule 2 asks for a decision record for the change; this is it, as [ADR-0181](ADR-0181-document-render-contract-0-2-0.md) was for 0.2.0.

The partner's side wrote ten replacements ([comment on PR #1221](https://github.com/EldonsLogic/Orrery/pull/1221#issuecomment-8253196504)). Each was compared with the code on `main` before it was taken.

**What the founders answered:**
- **Card 32, the limits.** Eldon, 2026-12-30, by button: "250 entries, one per CPU (Recommended)" ([comment on PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8235354739)); a click, not a read of the code. The partner, 2026-12-31, typed for the whole list of open cards: "A as recommended for all" ([comment on PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667)); card 32 is on that list.
- **Card 25, entries on another account.** The partner: the same answer to the same list. Eldon's side: A with two conditions, taken by the coordinator on Eldon's general word of 2026-12-30; Eldon did not read or answer the card ([comment on PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236878391)).
- **The finance-book and opening-entry refusals.** Both come from the review of #1221. On the finance-book refusal the partner answered on 2026-12-31, typed for all open cards: "A for all cards as recommended"; the option was to keep refusing with the clear message, as built in #1221 ([comment on PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258661285)). Eldon was not asked about it. No card asked a founder about the opening-entry refusal.

## Decision
1. **Three more codes are passed on.** ADR-0145 section 2 item 5 lists the codes the method passes on unchanged. That list is extended by `statement_entries_on_other_account`, `statement_finance_book_entry` and `statement_opening_entry_in_period`: each 422, not retryable, given only after the rights to the customer, company, account and ledger are checked.
2. **Two numbers of ADR-0145 section 3 change, as card 32 decided.** 3.1: at most 250 entries per statement PDF (it started at 500). 3.3: at most 4 renders at once per engine host, and never more than the processors the engine may use (it proposed 4). The 2 renders per tenant stay.
3. **The contract is 0.3.0**, Status draft. While the major version is 0 a minor version may break (`contracts/README.md` rule 1). What breaks against 0.2.0:
   - a statement's `customerId` and `companyId` may only be `rec_` ids; 0.2.0 left open whether they are the engine's record names, and any other text now ends in the 404;
   - a statement with 251 to 500 ledger entries is refused;
   - an engine host with fewer than 4 processors has fewer render slots.

   Nothing outside the engine uses the file, so nothing in use breaks: the route is off and the gateway handler (slice 7e) is not built.
4. **A wrong form of the body and a bad date are refused before the permission checks.** ADR-0145 section 2 item 5 passes `document_request_invalid` on "after the permission checks". For the form of the body and the dates the engine answers earlier, the same for every id, so these two answers say nothing about a record.

| Line | Change | Rests on |
|---|---|---|
| 3, 7 | Version 0.3.0; the header says that ADR-0145 holds, except for the three codes, the two limits and the moment a wrong form of the body or a bad date is refused, where this later record holds | this record |
| 15 | For a statement, `customerId` and `companyId` are our record ids (`rec_` and a ULID); any other text that passes `ID` answers the one `404 document_not_available`, from the engine; a receipt's `recordId` is still the engine's record name | the code (`act_as_hook.py`, `_record_name`); ADR-0126 item 9; ADR-0145 2.2 left it to 7c |
| 47 | The three codes in the 422 row, each with its meaning | point 1; ADR-0145 section 5 |
| 51 | `document_render_limit` also means that the read left too little of the render slot, which a customer with a long history can meet on every try although the code is retryable | the code (`_read_document`); ADR-0145 section 5, switch-on point (a) |
| 66 | The slot comes from the Redis lease store; the dates are checked first, then the ids; the order of the refusals; a render starts only while its slot lasts | the code (`_read_document`, `member_statement_request`, `_ledger_statement`) |
| 90 | The closed list counts seven reader codes and names the three new ones | point 1 |
| 97, 103, 110 | 250 entries; the smaller of 4 and the processors; the 8 MiB cap stays to be confirmed | point 2, card 32 |

## Alternatives rejected
- Leave the three codes out, so that the gateway answers `500 other`: the customer would learn nothing and could not choose another period or ask the accountant.
- One shared code for the three: the reason and the way out differ (after an opening entry a later period prints; for the other two the accountant makes the full statement).
- Let the gateway refuse an id that is not `rec_` and a ULID with its own 400: the engine already gives the one 404, and a second answer would tell a wrong form from a missing record.
- Edit ADR-0145: it is Accepted.

## Consequences
- The gateway handler (7e) can be built to 0.3.0. The route stays off. Of ADR-0145's switch-on list, slices 7b and 7c and the refusal for a hidden ledger field are merged, and this change names the codes, limits and order in the contract. Still open are, among others, slice 7e, SEC-024 (7d), the reviewed grant, the Arabic label review, the screen texts, a bound on the report's read of the history before the period and, for real customers, the outside security check, the qualified accountant's check of the figures and both founders' yes.
- The engine's code-table test no longer waits for the contract: `AWAITING_CONTRACT` is emptied in the same change.
- Open, for the partner's side: on a host with one or two processors one tenant's two renders can take every slot (review of #1221, Low 1). A lower tenant cap there or a smallest host size belongs on the switch-on list.
- Open, for an accountant and a founder (ADR-0145 section 5, point (b)): a customer whose books were opened inside the period. Today the statement is refused with `statement_opening_entry_in_period`. Another answer comes as a new version of the contract.
- Open, for an accountant and a founder (ADR-0145 section 5, point (c)): exchange journals. The engine's report leaves out every journal of the types exchange rate revaluation and exchange gain or loss, a reversal of one included. What counts is their amount on the customer's account, in that account's currency, up to the end date:
  - The amounts do not add up to zero (for example one journal with an amount on one side only): the statement is refused, because the closing row and the ledger sum disagree.
  - The amounts add up to zero (for example a journal and its reversal): **the statement prints today without these journals, and nothing warns.** The closing balance, what the customer owes, is right, and opening plus entries still equals closing. Two things can be wrong. Amounts dated in the period are missing from the page and from its debit and credit totals. If one journal is dated before the period and its opposite in it, the opening balance is off by that amount.
  - A journal with no amount in that currency changes no figure on the statement.

  They accept this or ask for a guard before the switch-on. A guard with a code of its own needs a new version of the contract.

## Supersedes
none. It extends ADR-0145 section 2 item 5, says when a wrong form of the body and a bad date are refused (point 4), and changes the entry and host numbers of its section 3 (3.1 and 3.3).
