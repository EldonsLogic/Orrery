# ADR-0182: The UAE profit margin question is built now and refused at posting too

Status: Proposed
Owner: partner
Approved by: nobody yet. Tax logic (ADR-0031): Eldon's line-by-line read and the RULES 42 security review on PR #1160, and both founders' word on each point below.
The partner's answer: the partner, 2026-12-29, "A for all" to a list of cards (issue 950, comment 8198821413). A was: points 1 and 2 as built, and on point 3 the answer goes back to "No" when the customer changes. That comment's table names point 3 only; points 1 and 2 were in the same list of cards. Points 4 and 5 were not asked; the partner was told of point 5, and no later answer of the partner names them (comments 8201257112 and 8202925967 do not). Eldon's side (issue 950, comment 8202827930, 2026-12-29T23:05Z), table row "ADR-0182 points 1 to 5 (#1160, approved at `c433497e`)": "Yes to all five, as built", approved on recommendation, on Eldon's general word of 2026-12-30. That comment says: "Eldon did not answer the single questions himself, and this is no read of any text or code." It is not his line-by-line read under ADR-0031.

Plan ID: CMP-046.

## Context
[ADR-0142](ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) (accepted by both founders, 2026-12-24) point 7 plans a further Yes / No answer on the UAE invoice, `custom_uae_profit_margin_scheme`, default `No`, with `Yes` refused, because the UAE layout always prints the VAT amount and Executive Regulation Art. 29(7) asks for an invoice without it. PR #1160 builds it. The first review of #1160 (round 1, Claude Sonnet 5.5) named three points the accepted text does not settle (points 1, 2 and 3 below) and one it allows but that the founders should be told (point 5); point 4 records how the hidden record of who answered changes. The code refuses on points 2 and 5; on point 3 it does not (a person's `Yes` can become `No` and post). This record writes them down for the founders. ADR-0142 is not edited.

## Decision
1. **Built now, not with slice 5.**
   - ADR-0142 point 7 says: "It is built with the special cases in slice 5", option A ("the profit margin answer later") chosen, because B ("add it now") "widens this slice past the partner's six facts".
   - New: PR #1160 is option B, in its own PR after slice 2. When it was built, neither the PR, its session log nor the CMP-046 plan row named a founder's word for building it early (the plan row does not mention the profit margin answer, slice 5 or the special cases).
   - The partner's answer (see the top): A, built now. Eldon's side: yes, as built, approved on recommendation, on Eldon's general word of 2026-12-30 (see the top).
   - Effect: every UAE draft gets one more question, suggested `No`. Nothing prints outside dev and test (the release switch of ADR-0142 point 2 stays `pending`).
   - Alternative: hold PR #1160 until slice 5, as written.
2. **`Yes` is refused at posting too, not only on the page.**
   - ADR-0142 point 7 says only "`Yes` is refused", with the page as the reason. For the other special cases the table lets `Yes` post and the page refuse it.
   - New: posting refuses `Yes` (`uae_profit_margin_scheme_unsupported`), because the answers lock at posting and the layout could then never print the invoice Art. 29(7) asks for.
   - What it means for a company that sells under the scheme: it cannot post that sale in Seshna at all. Its only way to post is to answer `No`, a false answer; with VAT on its lines the invoice can then print as an ordinary tax invoice with the VAT amount, which Art. 29(7) excludes. The scheme is not detected; only a person's `Yes` stops it. Source for Art. 29(7): [uae-tax-invoice.md](../compliance/uae-tax-invoice.md) (the English text was read; the Arabic was not, so UNVERIFIED as binding text). Which businesses use the scheme is not stated here (UNVERIFIED).
   - Alternative: let `Yes` post and refuse only the page, as for the other special cases. The sale is then booked, but it has no UAE tax invoice until it is cancelled and amended.
   - The partner's answer (see the top): A, `Yes` is refused at posting too. Eldon's side: yes, as built, approved on recommendation, on Eldon's general word of 2026-12-30 (see the top).
3. **A changed customer asks the answer again, which gives `No`.**
   - ADR-0142 point 1 says: "When the customer changes, all five answers are asked again", and for an amendment "code asks all five answers again on its first save (blank, or a new suggestion)".
   - New: the sixth answer follows the same rule. A person's `Yes`, then a new customer on the same draft, gives the suggested `No`, and the invoice can then post as an ordinary one. Agent and raised-by-buyer already behave so; for this answer `No` is the wrong suggestion for the one sale where it matters.
   - Alternative (the strict reading, not built): the answer becomes blank and stays blank until a person answers, so posting is refused. It is not built because a blank that nobody answered is filled with `No` again at the next draft save (ADR-0142 point 1: code suggests a default for each answer that nobody gave). To keep it blank, the record of who answered would have to say that a person cleared it, which nobody did, or gain a fourth state, which ADR-0142 does not have. Both are new rules.
   - The partner's answer (see the top): A, the answer goes back to "No", as built. Eldon's side: yes, as built, approved on recommendation, on Eldon's general word of 2026-12-30 (see the top).
4. **The record of who answered has six letters.**
   - ADR-0142 point 1 says: a hidden record keeps, for each of the five answers, whether code suggested it, a person gave or cleared it, or nobody answered; the server works it out on every save and never takes the value a client sends.
   - New: a sixth letter, last, for this answer. An old record of five letters is read with "nobody" for the sixth, so code's earlier suggestions are still renewed and a person's answers stay theirs; a sixth answer already stored beside a five-letter record counts as a person's. A record of any other length, or with another letter, reads as nobody's for all six. ADR-0142 says nothing about a damaged record. In one, the code counts every filled answer as a person's, and a blank a person cleared is filled again with code's suggestion, if it has one, at the next draft save (the save that posts fills nothing). The app itself writes a full record or keeps the one it found (empty if there was none), so a record can only be damaged outside the app.
   - New, between the code reaching a site and its database step (the second patch): the five installed answers are handled as always, the sixth letter is "nobody", and a record a client sends is never stored, on every save (the first review's Medium 1). So six-letter records are written from the first draft save after the code arrives, before the patch. Without the record's own column (the first patch not run), nothing is suggested. Posting a UAE invoice is refused in both states (`uae_invoice_facts_not_installed`).
   - Way back: the old code reads a six-letter record as nobody's, so a draft saved after the code arrived (in the window too) keeps code's suggestions as if a person gave them.
   - Alternative: refuse every UAE draft save until the patch has run. Safer for the record, but it stops all UAE drafts for as long as a failed patch stays unrepaired, and it does not cover the saves of notes and other companies, which also store the record.
5. **Invoices posted before the patch keep a blank answer and never print as a UAE tax invoice.**
   - ADR-0142 point 1 says: nothing is filled at posting or at print, and the answers lock at posting.
   - New: the patch adds the column blank; posted invoices are not changed, and the page refuses them for the blank answer (`uae_special_cases_missing`). To print one, cancel and amend it; the amendment asks every answer again. Today this touches dev and test sites only, the only ones where the UAE page prints.
   - Alternative: fill `No` into posted invoices in the patch. That writes an answer nobody gave onto a locked tax document, which ADR-0142 point 1 forbids.

## Alternatives rejected
Each point above names its alternative; none is chosen until both founders answer. The partner chose the built option on points 1, 2 and 3. Eldon's side took the built option on points 1 to 5, approved on recommendation, on Eldon's general word of 2026-12-30 (see the top).

## Consequences
- A UAE company that sells under the profit margin scheme cannot use Seshna for those sales until the layout of Art. 29(7) exists (with the UAE tax lawyer's wording, ADR-0142 "Still to answer").
- Still open: the partner's answer on points 4 and 5, and Eldon's line-by-line read and the RULES 42 security review (ADR-0031); his side's yes to points 1 to 5 is approved on recommendation, on Eldon's general word of 2026-12-30, and he can still change each point. Until then PR #1160 keeps what is built: it refuses on points 2 and 5, and on point 3 a person's `Yes` becomes the suggested `No` on a new customer.
- The Art. 29(7) wording stays open with the lawyer; the release switch stays `pending`.

## Supersedes
None. Adds to ADR-0142 point 7 and point 1 without editing them.
