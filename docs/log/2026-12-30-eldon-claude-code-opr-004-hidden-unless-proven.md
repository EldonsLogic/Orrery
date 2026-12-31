# Session log: opr-004-hidden-unless-proven

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
#1011, second round on the same rule: which rows give a hidden price back. The rule is turned round. What code makes is hidden from whoever has anything hidden, unless the plan proves where it comes from. This closes both Mediums and the Lows of our read of 30937c404 and the four Lows of the partner side's read (review 6553766879).

## What changed
- **The rule (`toolapi/made_of.py`, `_unproven`, `states_price`).** Proof is that every source is a field beside the value, down to fields a person types. Rows are proof only when they state their own price: money made of a typed price and a typed quantity, by a short list of names. A link, money that names no money, and what the plan leaves unsaid are no proof. A day holds no amount.
- **Medium 1, a link through a link.** Totals no longer depend on which record a line links to. A value that names a link, and a field of a row that repeats a hidden name, follow links in any number of steps.
- **Medium 2, other computed money in the row.** A deposit's tax, a discount or a fee no longer counts as the line's amount.
- **Figures (`metrics/rights.py`).** The second copy of the rule is gone: the figures ask the same graph as the tool calls, built from the live setup.
- **An amount that names only a quantity** is hidden now (it was a written limit).
- **Texts.** ADR-0153 (Proposed) items 7, 11 and 14, `contracts/tool-api.md`, the head comment of `metrics/rights.py` (a person with two roles), Q-1007.

## What a person sees changed
- The four shipped sample plans: nothing. Old and new give the same answer to 2,443 questions (every mix of one, two and three roles).
- A plan whose rows state no price: totals are hidden from everybody with something hidden, not only from whom the item's price is hidden.
- A plan that hides nothing but gives items a cost: a person with a narrow scope loses amounts the plan does not explain. In the trading plan with all its rules taken out, the sales rep and the branch sales manager lose `paid_amount`, `outstanding_amount`, `zatca_status` and `zatca_uuid` of an invoice, and with them a second, company-wide role loses the figures that count invoices.

## Checks
- Slow second reading, rewritten to the new rule, with deposits, fees, VAT, discounts, packs and price lists in the random plans: the local runs after the last change to the rule agree on every question (400 plans, 30,299 questions, one and two roles); the suite repeats 160 plans and more on every run.
- Against the old code on random plans: tool calls show more in 0 of 12,944 questions, figures open more in 0 of 4,240.
- 33 parts of the rule taken out one at a time in scratch copies: each turns a direct test red.
- Suites (local, Python 3.12): toolapi 2,246, metrics 181, privacy 424, search 115, reports 753, readroutes 258, agentdefs 347, agui 624 (1 skipped), runtime 1,372 (1 skipped), Tool API contract tests 41, studio plan tools 299, evals boundary 13, marketing guards 1,581. No failure.
- Not run: the other operate folders, control-plane, the rest of blueprint and studio, web, PostgreSQL and bench tests.

## Files touched
- `services/operate/toolapi/made_of.py`, `services/operate/metrics/rights.py`
- `services/operate/tests/toolapi/`: `hidden_reference.py`, `test_authorize_graph.py`, `test_authorize_linked_rows.py`, `test_authorize_made_of.py`, `test_authorize_other_ways.py`
- `docs/decisions/ADR-0153-who-may-call-which-tool.md`, `docs/open-questions.md`, `contracts/tool-api.md`

## Decisions
- None by a founder. Open for both (Q-1007): may somebody who may not read items, and from whom no rule hides anything, see an order's total (the accountant of the minimal plan)? Built: yes, as before.

## Tokens or cost
Unknown.

## Next step
- A read of this change by another model with RULES 42, both sides, and the founders' own read (Tier 3).
