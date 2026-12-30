# Session log: opr-004-merge-main-1230

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
#1011 joins `main` at f8b3421fe. The example plan's order lines are an entity of their own since #1164 (item, quantity) and are no longer made of the item. In the example plan nobody sees more than before. In a plan of the new form the hidden price of an item could come back in two ways; both are closed, with tests.

## What changed
- **Order totals.** A line with an item and a quantity has no amount of its own, so a total over such lines is made of the item's price. When the plan explained the subtotal with some other field (a discount, as in the trading plan), the total was shown to a person from whom that price is hidden, and could be a filter and an order. Now rows that do not say what a line comes to bring in the records they link to (`toolapi/made_of.py`, `says_amounts`).
- **The same name in a row.** A `selling_price` or `buying_price` that stands on the line under the item's own name was shown and could be written. Now it is hidden with the field of the linked record.
- **Figures.** `metrics/rights.py` follows for a person with a company role and a narrower one (`_by_rows`), on all four ways to a figure.
- **Nothing lost in the sample plans.** Trading, minimal, modules and template: every mix of roles that was asked gets what it got before the change (13,162 questions, none differs).
- **Texts.** ADR-0153 items 11 and 14, and `contracts/tool-api.md` (`x-rows-of`, `x-made-of`). The set format does not change.
- **Tests.** New `test_authorize_linked_rows.py`. The 20 tests that were red on the joined tree keep their expectations and now make rows of the item themselves (`item_rows`), a form that the plan format still has. The slow second reading (`hidden_reference.py`) has the new rules too.
- **The join by hand.** `tests.yml` (one line from each side), the decision index (row by row), and the demo's tool page. There `main`'s newer text stays: the call service refuses the assistant every action that needs a yes, and this PR does not change that. The exception this PR closes comes out of `test_practice_plan_tools.py`.

- **The second join, `main` at a34e8c1b9 (#1157, #1160, #1090).** One clash, the decision index, joined row by row by `scripts/merge_bookkeeping.py`; the rows of both sides stand, also in `contracts/README.md`. No number is used twice.
- **PR #1174 (open) takes the report filters out of the plans.** Tried together with this branch: it merges without a clash and no test of this branch changes.

## Files touched
- `services/operate/toolapi/made_of.py`, `services/operate/metrics/rights.py`, `services/operate/tests/toolapi/*`, `docs/decisions/ADR-0153-who-may-call-which-tool.md`, `contracts/tool-api.md`; the join: `.github/workflows/tests.yml`, `docs/decisions/INDEX.md`, `services/studio/practice/tool_list.py`, `services/studio/tests/test_practice_plan_tools.py`, `web/app/messages/*.json`, `web/app/src/practice-tools/*`

## Checks
- `services/operate/tests`: toolapi 2,188, agui 624 (1 skipped), runtime 1,372 (1 skipped), the other folders 3,797 (136 skipped, most need PostgreSQL). No failure.
- Studio 7,153; blueprint 7,924; evals and scripts 2,489 (1 skipped, 22 expected failures); control-plane 4,129; contracts, marketing guards, operate memory and gap analysis 3,451; web tool pages, walk findings and messages 120. The evals check and gate pass.
- Each of the seven parts of the fix taken out in a copy: 1 to 8 tests turn red each time.
- 227 more random plans against the slow second reading, half of them with rows without a typed price: no difference.
- All of these ran on the tree with `main` at a34e8c1b9, except the web tests, the breakages and the random plans, which ran on the join before it.
- Not run here: gateway, the discovery suite except gap analysis, engine, web lint and types, tests that need PostgreSQL, MariaDB or a bench.

## Decisions
- None new. For a reader to judge: the accountant of the minimal plan may not read items, holds no rule of their own, and keeps the order totals that the plan gives them, as before (ADR-0153 item 14).

## Tokens or cost
Unknown.

## Next step
- A read of the hand-made parts and of the fix by another model, both sides; the partner's approval was given for 89d8aad1a only.
