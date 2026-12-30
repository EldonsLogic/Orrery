# Session log: opr-004-tool-authorizer

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
Built the authorizer behind the tool call service: who may call which tool, for which record, from live sources only; the chat runtime now reads `approval.agent_required`. Tier 3, draft PR, nothing is switched on.

Security review of b03a0856 (Claude Sonnet 5.6): 1 High, 2 Medium, 6 Low, all closed in the next push. Field rules now hold for the rows inside a record, items are read whole by everybody whose role may read them, and the recommendation to take `create` from the warehouse keeper is withdrawn.

## Files touched
- services/operate/toolapi/authorize.py: the decision (tool of the applied plan, roles, one scope, fields, records, places, what may be shown)
- services/operate/toolapi/controlplane.py: roles through the identity service, the flag, the agent's kill switch and grant
- services/operate/toolapi/calls.py: asks again just before a write and before a read is shown; loaded roles and the reason of a denial in the audit record
- services/operate/toolapi/errors.py, i18n/refusals.json: one sentence per refusal in English and Arabic (Arabic unreviewed)
- services/operate/runtime/allowlist.py: a write that wants a person is proposed
- services/operate/tests/toolapi/authz_world.py, test_authorize.py, test_authorize_table.py: the table over the sample plans and the ways around
- services/operate/toolapi/generate.py, shape.py, result.py: field rules for rows in `field_access` (`lines.unit_price`), set format 0.3.0; a rule for a field that is not there gives no tool set
- services/operate/privacy/fields.py: the same rule before a result reaches the model
- services/operate/tests/toolapi/test_authorize_fields.py, test_authorize_agents.py; tests/privacy/test_privacy_fields.py
- contracts/tool-api.md (0.7.0), contracts/README.md, contracts/tests/test_tool_api_row_fields.py and the three tests that pin the version
- docs/decisions/ADR-0153-who-may-call-which-tool.md (Proposed), INDEX.md, docs/PLAN.md, README.md, agent-runtime.md
- evals/harness/tool_catalog.py, evals/sets/agent_behaviour/tools.json, synthetic_tools.json, evals/tests/test_deterministic_boundary.py: the eval tool catalogue carries the generator's `agent_required` and is checked against it; no case, floor or baseline changed
- .github/workflows/tests.yml, scripts/tests/test_services_ci_filter.py: a change of the Discovery template also runs the operate suite, because the table test reads it

## Decisions
- ADR-0153, Proposed (the coordinator fixed the numbers 0149 to 0154 for tonight's open PRs).
- First CI run (cb2c67421): five of my tests were wrong or too narrow (cancel verbs wait for the approval store, a fake that still answered `True`, a wrong tenant state, a warehouse of the wrong branch in the sample arguments), and four eval cases showed that the eval tools did not carry `agent_required`. Fixed. The CMP-046 step was red on main too.
- Second CI run (c1d3018e5): the table test found that the sample trading plan lets a warehouse keeper create a delivery note and a goods receipt whose customer or supplier the role may not see. Refused, pinned in the test, asked as question 2 of ADR-0153.
- PR #933 merged tonight; the authorizer now asks its kill switch and its grant (`RunGate`), and changes nothing in `runtime/kill_switch.py`.
- The minimal sample plan already carried such a rule and the tools lost it: the keeper may not see the item's selling price, and the order lines of that plan are made of the item.
- Records without a place in the table test (customers, items, price lists) showed that a branch sales manager can make no quote, order or credit note: open question 4 of ADR-0153.
- Eldon's side answered questions 1 to 3 on the general word of 2026-12-24; the partner's answer is pending and the ADR stays Proposed.
- The live feed (#1013) has its own rule for places. The PR that merges second makes it one rule; this branch does not touch its files.
- CI at 42f8b0fee: three contract tests pin the version of the Tool API and were still at 0.6.0. Moved to 0.7.0, with a test for the new wording; the note on the set format in `signing.py` follows too.
- Re-check of c53655729 (Claude Sonnet 5.6): all nine findings closed, RULES 42 passed, one new Low: plain numbers such as `buy_rate` and a link to the supplier reached a person with a narrow scope. Closed: a shared item now shows a short list of numbers and plain fields, everything else stays out.
- ADR-0153 questions 2 and 4 are answered on Eldon's general word of 2026-12-24, with the reviewer's conditions; both are written down as not built. The partner's answer to questions 1 to 4 is pending.
- The publish and apply path for OPR-021 is left out for size; the PR lists what it needs.

## Tokens or cost
Unknown.

## Next step
OPR-004: the security review and Eldon's line-by-line read of the PR; then the record reader over live data and the engine port (duty b).

## 2026-12-26: the partner side's review of 21ff81cc6 (one Medium, seven Lows)
Tool and model: claude-code / claude-opus-5-6. Each code point was first shown by a test that failed.
- M1: what the company pays stays out of the rows of a document made of the item. The generator names what the rows of a table are made of (`x-rows-of`, still Tool API 0.7.0 and set format 0.3.0, which are not on main yet); the authorizer hides `lines.<field>` there as on the item; a table without the name is refused. Found while testing and closed too: the answer to `item.update` showed those fields to a person with "own records" on an item of their own.
- L1: the audit record holds every loaded role, also after a denial, a switched-off flag or a stopped agent.
- L2: item 5 of ADR-0153 holds for a place of another kind too. The sample order names a branch and a warehouse, which fit when the branch is the one above the warehouse; item 5 now says so.
- L3: `test_the_live_feed_has_no_place_rule_of_its_own` is red in a tree with #1013 as it is now.
- L4: a person's call that carries an agent id is refused; tests for a missing or odd value of either word.
- L5: a platform tool's answer keeps its declared top-level keys. A hidden field is refused like one that does not exist. Left: a value of the wrong form for a hidden field is still named by the check of the arguments, which runs before anybody's rights are read.
- L6: the text of `controlplane.py` and item 2 speak of the session version. One session that was ended by itself is not looked up by `caller_roles`.
- L7, a correction of this log: the general word of 2026-12-24 (docs/log/2026-12-24-eldon-claude-code-answers-on-general-word.md) names neither ADR-0153 nor its questions. The lines above that call questions 1 to 4 answered on that word do not hold: all four are open on both sides, and ADR-0153 says so.

## 2026-12-26: the partner side's check of 74dbf2c15 (one Medium N1, four Lows) and our own read (two Lows)
Tool and model: claude-code / claude-opus-5-6.
- N1: a field that one role hides on the item showed in the rows of an order that another role gives. Hidden there too, for rows made of any record with a `get` tool; the contract and item 11 of ADR-0153 say what the code does.
- N2: a test compares `x-rows-of` with the plan on every sample plan; ADR-0153 says that a wrong name in a stored set is held only by its signature.
- N3 and N5 are said in ADR-0153: with a required hidden field the document cannot be made either; a value of the wrong form for a hidden field tells that the field exists.
- N4: questions 1 to 4 of ADR-0153 are Q-992 to Q-995, open for both founders.
- The test for #1013 finds a second place rule by what is in the file, wherever it sits, and asks for a call of `toolapi.authorize.reads`, the function that #1013 has written out for the PR that merges second.

## 2026-12-26: the partner side's check of 7fe87ea60 (one Medium) and two Lows
Tool and model: claude-code / claude-opus-5-6. One test per kind of value was written first; 18 of 23 cases failed on 7fe87ea60, and the other five say what must stay as it is.
- Medium: a value that code makes of something hidden (totals, tax, a line's amount, a margin, a text with a total, a value through a link, a sum over other records) is hidden too. The generator writes `x-made-of` on every field from the plan (`services/operate/toolapi/made_of.py`), the authorizer follows it in any number of steps, a missing mark hides and a stored set without it is refused. The filter for chat, search and the feed's title follows it too; search hands it all definitions, so rules on other records count there. ADR-0153 item 14 names what the roles of the sample plans no longer see, and the limits.
- Q-1007 (ADR-0153 question 6) is open for both founders.
- Low: the `hiddenFields` of a role count also when that role may not read the record; the contract, ADR-0153 and the code say the same.
- Low: the test for a second place rule in the live feed also finds one that asks the shared rule and decides by itself too, or reads the places by name in a text.
- Found while testing and closed: a value read through a link to a record that the person may not read at all.

## 2026-12-27: the read of f9ab70396 (one Medium, three Lows)
Tool and model: claude-code / claude-opus-5-6. Each point first failed on f9ab70396 (26 new cases).
- Medium: a link counted only when the linked record had a rule of its own, so a value two links away from a hidden price was shown. What a person may not see is now one answer over the whole plan (`Hidden` in `services/operate/toolapi/made_of.py`): records, rows and links are one graph, walked once. The tool calls, search and the chat ask it; the three places that followed steps by themselves are gone.
- A slow second reading of ADR-0153 from the Blueprint (`services/operate/tests/toolapi/hidden_reference.py`) is compared with it on random plans, with rings and without, for every role and every two roles. 3,000 plans agreed in a local run; the test runs 160, and 12 through every place a value can show.
- Low: a value that leads back to itself counts as one whose origin the plan does not say; a stored set with such a ring and no `*` is refused.
- Low: the list of what is lost is for one role; ADR-0153 item 14 now says what a second role adds.
- Low: tests for the guards that had none.
- What item 11 keeps back of an item now holds in search and in the chat's filter too.
- The answers of the four sample plans for every role and every two roles (614 shown, 270 refused) are the same as before.
- Time, trading plan, on one laptop: one decision 0.36 ms (before 0.20), a whole call 1.6 ms (before 1.2).

## 2026-12-27: the founders' answers written down, `main` joined
Tool and model: claude-code / claude-opus-5-6.
- Q-992 to Q-995: answered by both founders as far as the quoted words go. What was not in the words shown to Eldon, or to either founder, is named in each row as open. Q-1007: answered by Eldon, open for the partner. ADR-0153 points to the rows and stays Proposed.
