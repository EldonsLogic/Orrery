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
- `web/app/src/demo/{company,patient}.ts` (new): one reader for all pages of the practice company; a busy service is asked once more, then "Try again".
- `web/app/src/components/practice/`, `components/approvals/` (new), `app/(app)/approvals/`: approve one item or all of them.
- `web/app/src/components/home/`, `components/reports/`, `components/departments/`, `components/records/`: what waits, with the way to the approvals.
- `web/app/demo-pages.json`: approvals, home, reports and departments belong to the practice company.
- Tests: `services/studio/tests/test_online_approvals.py`, `test_online_limits.py` (new), `web/app/src/components/approvals/approvals.test.tsx`, `web/app/src/demo/patient.test.ts` (new), and the tests of the files above.

- After the reviews of the records and the figures (24 December): `web/app/src/records/`, `web/app/src/home/`, `components/practice/WaitingSection.tsx`, `services/studio/practice/{figures,records}.py` and their tests. Names head the records, every amount says which side of VAT it is on, long amounts fit their tile, an item that belongs to another names it, a payment waits for its invoice.
- Merged: `qa-009-practice-company` at 4cd972607. The service passes the digest stored at the approval to every part of the practice company.

## Decisions
- ADR-0141 (still Proposed): item 6 says what is stored for the approvals and what signing out does, item 7 which pages belong to the practice company, item 8 the limits on requests.
- A chat message takes no place of its address in the limits, because it waits for the AI for seconds and judges may share one address.

## Tokens or cost
Unknown.

## Next step
WEB-062: the partner's yes on ADR-0141, a review of this work by another model, a native reader for the new Arabic lines, then the host (README, "Steps for the person who sets up the host").
