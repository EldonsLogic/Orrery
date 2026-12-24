# Session log: plt-038-outbox-reconciliation

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (author; no advisor, no sub-agents)
Plan IDs: PLT-038

## Summary
In progress: the last part of PLT-038, dead letters in the outbox relay and the `R-OUTBOX` check.

## Brief (ADR-0031 condition 4)
From Eldon's coordinator session, shortened: finish PLT-038. An audit found one rest, `R-OUTBOX` (record-ownership.md 4.5 and 6.4). Check each audit statement against main. Tests first, on fakes and made-up data. (1) An event refused for good goes to a dead letter with reason, time and tenant; later events of other records go on; it never overtakes an earlier event of the same record; a passing fault is tried again and never dead-lettered. (2) The job reports the age of the oldest waiting event, dead letters and sequence gaps per tenant, under the time limit of #937. (3) Nothing of one tenant reaches another, no payload in logs, fail closed when a store does not answer. Rules as named constants with their source; a number that is a founder's choice gets a careful default and becomes a question in the PR. Only this plan row may change, to `done` if its whole scope is met. Draft PR only.

## Audit statements checked on main (5755f9569)
- True: `relay` stops at the first failure of any kind; no dead letter, no age, no gap check; `outbox.py` says so itself.
- Not complete ("one rest"): Eldon's answers on #937 also promise the partner's M1 and L1 to L4 of that review "with the next PLT-038 pull request". And four findings of the partner's last review of #692 are still true on main, reproduced with made-up data: N1 (a changed amount is a mismatch for one run only, then a proposal with the old amount stands without an alert), N2 (a fact that never becomes final never alerts), N3 (an unknown attempt state opens a proposal), N4 (an answer that cannot be hashed stops the whole list). N2 is against the row's own text, "alerts on aged discrepancies". No log or question entry had them.

## Tokens or cost
Unknown.

## Next step
Tests, code, draft PR.
