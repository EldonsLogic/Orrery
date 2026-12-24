# Session log: web-062-practice-wiring

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
In the online judge demo, everything under "Your practice company" now comes from the plan the judge approved: the test month, approvals, home, records, reports and departments. The judge approves what waits, and all pages show the new figures. The findings of the security review of 24 December are fixed.

## Files touched
- `services/studio/online.py`, `online_practice.py`, `online_store.py`: `GET /v1/demo/{practice,records,figures}` and `POST /v1/demo/practice/release`, all from one stored company and one list of approved ids; sign-out; the plan of a space is made once and kept in memory.
- `services/studio/pace.py` (new): how much one space, one address and all visitors together may take at once.
- `services/studio/demo_ai.py`: the key and the model are checked at the start; a refused key costs our ledger nothing.
- `services/studio/requirements-online.txt`, `Dockerfile`: packages with hashes.
- `services/studio/README.md`: the addresses, the limits, and the steps for the person who sets up the host.
- `web/app/src/demo/{company,patient}.ts` (new): one reader for all pages of the practice company; a busy service is asked up to three more times, then "Try again".
- `web/app/src/components/practice/`, `components/approvals/` (new), `app/(app)/approvals/`: approve one item or all of them.
- `web/app/src/components/home/`, `components/reports/`, `components/departments/`, `components/records/`: what waits, with the way to the approvals.
- `web/app/demo-pages.json`: approvals, home, reports and departments belong to the practice company.
- Tests: `services/studio/tests/test_online_approvals.py`, `test_online_limits.py` (new), `web/app/src/components/approvals/approvals.test.tsx`, `web/app/src/demo/patient.test.ts` (new), and the tests of the files above.

- After the reviews of the records and the figures (24 December): `web/app/src/records/`, `web/app/src/home/`, `components/practice/WaitingSection.tsx`, `services/studio/practice/{figures,records}.py` and their tests. Names head the records, every amount says which side of VAT it is on, long amounts fit their tile, an item that belongs to another names it, a payment waits for its invoice.
- After the second security review (24 December): an approval names the plan its list belongs to, a disk of an earlier version gets the missing columns at the start, and judges who wait for the AI keep nobody from the pages, also when they open pages while they wait.
- Merged: `qa-009-practice-company` at aee85fe2f, its final head. The service passes the digest stored at the approval to every part of the practice company.

## Decisions
- ADR-0141 (still Proposed): item 6 says what is stored for the approvals and what signing out does, item 7 which pages belong to the practice company, item 8 the limits on requests.
- A chat message has a place of its own in the limits (one per space, 24 in all), because it waits for the AI for seconds. The container runs 48 threads for that.

- One address works on six requests at once and four more wait, so that the health check and judges elsewhere are answered sooner; four practice companies being made leave places for reading.

## Checks
- Python: `services/studio/tests`, `services/datasets/tests`, `services/blueprint/tests/simulator`, all pass. Web: vitest, `node --test`, lint, types, both builds pass. Docs, hygiene, plan, lanes and secrets checks pass.
- The whole path of a judge walked in a browser with a scripted AI, English and Arabic, 375 and 1280, light and dark: no finding. No call to a real AI was made.

## Tokens or cost
Unknown.

## Next step
WEB-062: payment reminders and questions about the practice company (`web-062-practice-ask`) join the menu; the partner's yes on ADR-0141, a review of this work by another model, a native reader for the new Arabic lines, then the host (README, "Steps for the person who sets up the host").
