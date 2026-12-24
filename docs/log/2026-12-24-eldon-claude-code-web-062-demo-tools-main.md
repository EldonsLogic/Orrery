# Session log: web-062-demo-tools-main

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code, claude-sonnet-5-6 (one helper, no sub-agents)
Plan IDs: WEB-062

## Summary
Brought the demo's three pages `/tools/`, `/search/` and `/accountant/` to main from `web-062-online-service` (the state after #956 and its text fixes), with the three functions that work them out from the approved plan. Draft PR against main.

## Changed against the demo branch
- The pages call the service through `demo/company.ts`; the demo branch uses the Ask panel's helper, which main does not have.
- Sentences that spoke of later are rewritten (list of accounts, e-invoicing, VAT question, tool list note).
- Search box follows the page's language until the visitor types; before, an English page kept the Arabic example and sent it.
- A test compares every row of the tool list with the generator: record type, risk level, person only, roles, approvers.
- `tests.yml`: a change to a web `*.fixture.json` or message file runs the studio suite.

## Not in this PR
The routes `/v1/demo/tools`, `/v1/demo/accountant`, `/v1/demo/search` live in the online service, which is not on main. Menu lines and `demo-pages.json` come with the demo's frame.

## Open
- Accountant page shows the plan's first numbers (CUS-00001, INV-00001); the practice records show CUST-001 and INV-0001. Plan numbers: `services/discovery/templates/trading-distribution/parts/entities-1.json`, `numbering`, shown through `services/discovery/accountant_view/view.py` `_numbering`. Record numbers: `services/datasets/generator.py` (`CUST-{idx:03d}`) and the market data read by `services/datasets/plan_month.py`. Smallest way once #959 is in: say in `services/studio/practice/accountant.py` `TEXTS["numbering"]` that the practice company uses its own sample numbers, such as INV-0001.
- All Arabic is a draft for a native reader.

## Checks
- `test_practice_plan_tools.py` and `accountant_view/tests`: 253 (run before the fixture was rewritten; one expected failure, then rewritten).
- Web: `practice-tools`, `demoPages`, `messages` tests, `pnpm lint`, `pnpm typecheck`, build with the demo switch.
- Pictures (Arabic 375, English 1280) with real answers of the functions; kept outside the repo.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Line-by-line review by the founder (Tier 3), then the partner's review (WEB-062).
