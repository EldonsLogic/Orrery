# Session log: web-062-walk-service

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The service findings of the judge walk of the online demo (F1, F3, F8, F18, F19, F22, F23, and the data question of F5), stacked on `web-062-demo-service` (#1076).

## Files touched
- `services/discovery/templates/instantiate.py`: e-invoicing stays off in a Saudi plan until the VAT number is given; a payment method that belongs to one country is offered there only (F1, F3).
- `services/discovery/interview/agent.py`, `services/studio/talk.py`, `apphost.py`, `online.py`, `apphost_labels.json`: the VAT number is asked for before the plan is made, with a way to say that it is not at hand, and can be given later (F1).
- `services/discovery/gap_analysis/`, `services/discovery/quote/`: a missing VAT number is a row that blocks production; it has no price (F1).
- `services/studio/apphost.py`, `decide.py`, `services/discovery/owner_approval/labels.json`: a plan that the check refuses is not approved, and the answer names what is missing (F1).
- `services/studio/practice/`: the accountant's view says why e-invoicing is off; a reminder is signed with the name in the letter's own language (F18); "من يدين لنا بالمال؟" is understood by code (F19).
- `services/studio/naming.py`, `letters.py`: a sentence about the business is not taken for the company's name (F23).
- `services/datasets/plan_month.py`: the payment method of a sample payment comes from the plan's own choices (F3).
- `services/studio/tests/test_online_countries.py`: every country and sector of the demo, told with the least said and "usual settings", ends in an approved plan.

## After the security review (PASS at 3ad106a37, five Low, all done here)
- Words about the VAT number leave a finished plan, its approval and its practice company as they are; the reply says what is missing. Only a yes to the number itself makes another plan. A question left open stays open when the owner takes back a later answer (`services/discovery/interview/agent.py`).
- The approval page and the plan page say "Off until the plan has your VAT number" beside the e-invoicing mode (`ownerApproval.ui.mode.waits`, `blueprint.einv.waits`).
- The test of a refused plan stops the clock of the test phone: its code changes every half minute, and the test compared two of them.
- A registration number of a length that the contract does not hold is answered with "I can't store this number yet", and never offered for a yes. The question names the 15 digits as what we can store for now. The format itself is unchanged.
- A rejection binds the content it was given on (`services/discovery/owner_approval/README.md`: one decision per owner per version, a rejection of a digest beats every approval of it). A test now says so for newer code that makes another plan of the same answers: a new decision is needed, and the rejection stays on record for the old content. No code changed.
- Runs: `services/discovery` and `services/studio/tests` 7,606 passed, 5 expected failures; after a last small change of `apphost.py` the five test files that use it again, 797 passed. Web: lint and types clean, script tests 275 passed; in the whole vitest run 62 of 3,321 failed in 7 files, each file from a test that ran over its 5 seconds on a busy machine; those 7 files and the two changed ones alone, with 60 seconds: 641 passed. Each new rule broken once in a copy: a named test went red.

## After the second review (PASS at 71c90637c, one Low)
- `web-062-demo-service` at bf54b6a3b is merged in. One conflict, the import block of `services/studio/online.py`: both sides are kept. The share of one address and the pacing are as they are there.
- A short message that names the VAT number and says something else too ("tax number later, we have three branches") is read like any other message; before the plan is made the number is asked for after it (`services/studio/apphost.py`). What the AI finds waits for a yes; where it finds nothing or is down, the chat says so. The same holds for what stands beside a number that cannot be stored; that number stays hidden from the AI (`services/studio/talk.py`).
- Words about the number alone do not go to the AI. Code knows them by a list of words in both languages; any other word sends the message on.

## Left over from #1076 (PASS at bf54b6a3b by our independent read and by the partner's side, Lows only), done here
- Approve pressed on an old plan, after another one was decided on in a second tab, answers OA-006 (the plan changed); the same press sent twice still answers OA-007 (`services/studio/online.py`).
- `services/studio/README.md` says that two addresses together can still fill the twelve places for approvals for a while, that a decision that the flow refuses still takes its turn, and the sentence about the count of approvals stands after the load run of the questions.
- A test holds the share of one address at ten or more and below the whole line (`services/studio/tests/test_pace.py`).
- ADR-0141: the partner said yes to the points marked "partner: pending" (items 5, 6, 7 and 8), an answer to a card, with the partner's words and the link in the header. The ten of twelve places for one address are named as not asked.
- Correction to `2026-12-25-eldon-claude-code-web-062-approval-line-share.md`, line 19: the sentence that calls the address digest pseudonymous stands in item 8 of ADR-0141.
- Runs after the merge, in three parts: 441, 315 and 3,023 passed. One test of `test_apphost_sector.py` timed out on a local connection while the machine was overloaded; that file alone, twice: 118 passed. The new share test came after that; `test_pace.py`: 27 passed. Each new rule broken once in a copy: a named test went red.

## After the partner's review (comment at 55a82db4e: no Blocker, no High, one Medium, three Low)
- M1: ADR-0174 (Proposed) says why e-invoicing waits for the VAT number in a Saudi plan. No code changed for it.
- L1: the local host without an AI reads a VAT number that is written after the plan is made, or at another question. As with an AI, it waits for a yes; a number of another length is answered with "I can't store this number yet"; what stands beside the number is said to be unread (`services/studio/apphost.py`, `_about_number`).
- L2 (the page's "Approve your plan first" while a question is open) is in #1093. L3 (nine digits in Egypt) follows after #1099.
- The Low of the second read of #1076: a test that questions that are used up, by this judge or by the room, take no place of a decision on the plan (`services/studio/tests/test_online_approvals.py`). No code changed for it.
- Runs: the test files of the local host 997 passed; the online demo's approvals, pace, answers, limits and `test_online.py` 406; `test_online_countries.py` 127; the interview, the gap analysis and `test_template.py` 2,280. Seven one-line breakages in a copy: each red.

## After the second walk through the online demo (W1 to W5, W17 to W19)
- W2, Tier 3: a part that is only a sample or a test file never covers a tax need (ADR-0174, point 2). Saudi e-invoicing is "Not covered yet" on the approval page, the plan page and in the accountant's text, in the words the UAE has (`services/studio/review.py` `coverage`, `services/discovery/gap_analysis/analyse.py` `tax_library`, `web/app/src/approval/gapLines.ts`).
- Where else a sample counted: the VAT report, in every country, because the invoice parts that it needs are samples. It is "Not covered yet" now. VAT, payroll and wage protection never counted as covered. Withholding tax has no line in the gap report. Samples of parts that are no tax need (invoices, payments, stock) still count, and the page says that its list is an example.
- W1: only a bare greeting gets the invitation; every other first message is read, with one AI call at most, and waits for a yes. Without an AI code reads the company's name in it.
- W5: an Emirates ID (784 and twelve digits, however it is written) is taken out of a message before anything reads it. It reaches neither the AI nor the plan, the stored conversation or a log, and the chat says kindly what it left out.
- W4: the VAT number is read inside a sentence when the chat has just asked for it or the plan lacks it: one single run of exactly 15 digits, also with spaces or dashes or "SA" in front. The word beside it decides; a phone, bank account, card, ID, order, invoice or licence number is not taken. It still waits for a yes.
- W3: "I don't know" / «لا أعرف» leaves a question without a usual setting open at once. Before, the chat asked three times. The company name and the country are asked until they are answered.
- W17, W18, W19: without the AI a short answer is not called a longer message; "yes" is no company name; a long number that no question will ask for is not asked for.
- From the partner's review of #1083 (its L2): the service said "nothing was approved" where the approval flow could not confirm the outcome. It now says "We can't confirm your decision", in the words of the page (`decision_no_effect`, `oa.error.OA-015`). The codes `plan_not_ready` and `no_effect` stay; the page's own words for them are in #1083.
- ADR-0139 (Proposed) lists what changed in its points P1, P5 and P7.
- For whoever merges #1076 after #1036: `services/studio/tests/test_online_answers.py` said "or write to ahmed.saleh@example.com". With #1036 a name after "to" gets no figure and no AI call, so the test about masking went red on the merged tree. It says "or mail ahmed.saleh@example.com" now; take the same line along there.
- Runs: on the finished tree `services/discovery` 3,349 passed and 5 expected failures; all of `services/studio/tests` 4,954 passed (1,860, 676 and 2,418). Web: lint and types clean, 560 tests of the approval page, the plan page, the practice tools and the demo pages passed. 39 one-line breakages in a copy: each red. The changed line of `test_online_answers.py` is green with `practice/ask.py` as it is here and as it is in #1036 (ac33c22b5), and red in both when the mask of the address is taken out. No test calls an AI. Nobody looked at it in a browser.

## Decisions
- [ADR-0174](../decisions/ADR-0174-saudi-e-invoicing-waits-for-the-vat-number.md), Proposed: in a Saudi plan of a registered company without its VAT number e-invoicing is off, the plan can be approved, and it cannot go live. It needs the yes of both founders, and holds one open question for both: do the UAE and Egypt wait for the number too? The validator's rule BP-EINV-002 and the contracts are unchanged. Its second point: a part that is only a sample never covers a tax need, in any country.
- [ADR-0139](../decisions/ADR-0139-local-demo-ai-connection.md) (Proposed) has a dated note on what changed in the chat. Both founders confirm it with this pull request.

## Found while reading
- F8: the practice company is right. The plan holds one department location ("Finance department"); the plan page lists the functions of the roles as departments (`web/app/src/blueprint/summary.ts`). A page change.
- F22: the service answers a refused search with "The demo is busy" only; the heading above it is the page's.
- F5: the working week, the hours and the financial year are in the country packs (`components/compliance/country_pack/packs/<country>/0.1.0/pack.json`, `localeDefaults.week`, `.workingTime`, `.fiscalYear`), all marked unverified. The plan names only the pack and its version.
- An Egyptian VAT number of nine digits is refused: the Blueprint contract asks for 15 digits in every country. Not changed here, because it is a contract.

## Tokens or cost
Unknown.

## Next step
WEB-062: a look at the changes after 55a82db4e by a different model, the yes of both founders to ADR-0174, and the change for #1099 (the length of the number follows the country).
