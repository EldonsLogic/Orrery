# Session log: opr-004-figures-of-two-roles

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
One round on #1011 after the partner's read of 112932f4 (PASS, one Medium, four Lows). No figure opens any more whose parts the tool calls keep from the person. Three Lows are closed, one stays a written limit.

## What changed
- **Medium (point 5), a figure added totals that the tool calls keep back.** A person with a company role and a narrower one: only the narrower role reads items, so ADR-0153 item 11 keeps the cost of an item back, and with it an invoice total made of it. The figures gave the sum of these totals. `services/operate/metrics/rights.py` now leaves out the right to a record type of which item 11 keeps something back, through links and rows in any number of steps, so no figure that counts it opens. All four ways ask this one place. Which fields of an item tell what the company pays is asked of the tool calls' own list (`toolapi/made_of.py`, `SHARED` and `paid`). An item that cannot be read raises, and every way refuses.
- **Low, the plan argument of the chat filter had no test** (`runtime/loop.py`): a test in `test_loop.py`; without the argument it is red.
- **Low, `reads` in `toolapi/authorize.py` turned every error into "no".** A place that the plan does not know is still a no, as for a call. Locations that cannot be read raise, so the live feed asks again and the update is not lost.
- **Low, the headline of Q-1007** said more than the table Eldon saw: "as far as quoted; the rest is open".
- ADR-0153 item 7 (Proposed) and `contracts/tool-api.md` section 3 item 4 say the new rule.

## Files touched
- `services/operate/metrics/rights.py`, `services/operate/toolapi/authorize.py`
- `services/operate/tests/`: `toolapi/test_authorize_other_ways.py`, `runtime/test_loop.py`, `agui/test_updates_places.py`
- `contracts/tool-api.md`, `docs/decisions/ADR-0153-who-may-call-which-tool.md`, `docs/open-questions.md` (Q-1007)

## Checks
- Red first: the made-up plan gave all three sales figures in all four ways while the tool calls kept the invoice total back.
- Four ways a total can follow an item (a link on the document, a link in the rows, two links, rows made of the item), with and without a rule of the plan on the cost: a figure opens exactly for whom the tool calls show the total. Asked for both roles together and for each alone.
- 240 made-up plans, every role and every two roles: whoever has any field of a record kept back has no right to a figure that counts it.
- The four sample plans, every set of roles (528), for the chat and for the routes (1,056 runs): the figures are the same before and after; 102 runs give figures. Nobody loses one.
- Each of 8 parts of the new rule was changed once: each change turns a test red.
- `services/operate/tests`: 7,332 passed, 2 skipped. `contracts` and `services/operate/memory/tests`: 1,619 passed.

## Security review of this change (by its author, claude-opus-5-6; it does not replace the review by another model)
- **Can it show more than before?** No. The rights to figures only get fewer. The feed gives an error where it gave a no; an error shows nothing.
- **Left as it is:** a person whose company role and narrower role both read invoices gets no invoice from the tool calls, because their scopes differ (item 4), and gets the figures of the company role, which sees every invoice whole. No field is kept back there because of its content.

## Decisions
- None new. No founder's quoted answer (Q-992 to Q-995, Q-1007) speaks about figures of a person with two roles.

## Open
- Low, written limit (ADR-0153 item 14): `filter_result` without a plan knows only the rules of the one definition. Every caller in the product passes the plan.

## Tokens or cost
Unknown.

## Next step
- Join `main` after #1143, then a read of the new head by another model (OPR-004).
