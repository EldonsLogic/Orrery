# Session log: web-062-demo-tools-main

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code. The code from #956 was written by claude-opus-5-6; brought to main and fixed by claude-sonnet-5-6. Second read: claude-opus-5-6.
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

## Second push: findings of the second read (1 High, 5 Medium, 11 Low)
- H1: risk 3 and above is a person's only on the tool list (contracts/tool-api.md 4.1, ADR-0048 item 3). UAE sample: 91 actions, 76 the assistant may do or prepare, 15 a person's, the same 15 the practice page counts. A test compares every action with the chat runtime's own list for every sample plan; the one difference, `approval.agent_required` (OPR-004), is named in it.
- M1 to M5: new label and a line with how many always need a yes; "Who may use it" and a sentence on roles kept out of the chat; the draft Saudi list and the accountant's signature as a rule; what is built; "The company in this demo is made up." once on each of the two pages.
- Lows: search matches names only; a service that never answers gives "did not load" with "Try again" after 20 s (all demo company calls); old results cleared on a new search; only the search's own refusal sits on the field; focus stays on the heading; browser tab titles; plainer words for Submit, Propose a Blueprint change and Query a metric on these pages; "Who approves, in order"; rules without a test now have one; `tests.yml` matches every fixture JSON.
- L1 (ADR-0141 and search words): proposed sentence in the PR text; the ADR is not edited.
- Checks: the two Python files 321 passed; web practice-tools, demo, practice, approvals, records, home, messages, demoPages and brandName files passed (one records expectation updated for the call's abort signal); lint and typecheck passed. main merged in (tests.yml conflict: main's pull_request trigger kept, the fixture pattern kept).

## Third push: pages left on "Preparing…", and three Lows of the re-check (claude-sonnet-5-6)
- Cause: the static server of the picture script (Python `http.server`, connection queue of 5) reset requests for scripts and styles. With a queue of 128: 0 resets, every page finished under 0.5 s at a machine load of 48 to 55.
- It showed a fault in the pages: the export prerenders "Preparing…", so a lost script left it forever. `/tools/`, `/search/` and `/accountant/` now carry a note in both languages that the style sheet shows after 25 s, with a "Try again" link that needs no script (tried in a browser with every script dropped).
- A call's 20 s limit now starts again for each try and each wait of a busy service. "31 of them" now says what the number belongs to; the workflow comment says "name".
- Checks: the per-try test fails with a single limit; nine web test files 309 passed; lint; typecheck.

## Fourth push: the last one before the partner's read (claude-sonnet-5-6; reads by claude-opus-5-6 and a Sonnet RULES 42 pass)
- The note for lost scripts is once in the root layout, outside the demo's sign-in check, only with the demo switch and gone as soon as scripts run; it sits in a `role="status"` box.
- main merged again (with #958 and #959). The accountant's numbering sentence names the practice records' CUST-001 and INV-0001; the comment on the 20 s limit in `demo/api.ts` says what each caller does.

## Fifth push: the findings of the partner's model read (claude-sonnet-5-6; read by claude-sonnet-5-5)
- M1 search refuses records not marked as a stand-in. M2 the tool list says which actions the assistant's own check would run without the plan's yes (24 on the UAE sample), with the count. M3 ADR-0141 item 7 names the search words; partner pending.
- L1 to L7: plain refusal for records of a wrong shape; names shown without hidden controls; one `approved_plan`; two guards pinned; "007" refused and Arabic digits read; the abort listener removed and an aborted signal honoured; old results cleared on a language change.
- Checks: red first (Python 36, web 5), then 343 Python and 449 web tests, lint, typecheck, demo build with `check-export-csp`.
