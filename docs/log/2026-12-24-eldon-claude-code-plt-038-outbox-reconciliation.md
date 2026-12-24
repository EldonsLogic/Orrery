# Session log: plt-038-outbox-reconciliation

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (author; no advisor, no sub-agents)
Plan IDs: PLT-038

## Summary
The last part of PLT-038 on fakes: an event refused for good becomes a dead letter that holds up its own record only, `R-OUTBOX` reports waiting events, dead letters and sequence gaps per tenant, and the review findings of this row that were still open on main are closed. The row goes to `done` with this PR; ERP-047 takes the engine's own outbox (round 4).

## Brief (ADR-0031 condition 4)
From Eldon's coordinator session, shortened: finish PLT-038. An audit found one rest, `R-OUTBOX` (record-ownership.md 4.5 and 6.4). Check each audit statement against main. Tests first, on fakes and made-up data. (1) An event refused for good goes to a dead letter with reason, time and tenant; later events of other records go on; it never overtakes an earlier event of the same record; a passing fault is tried again and never dead-lettered. (2) The job reports the age of the oldest waiting event, dead letters and sequence gaps per tenant, under the time limit of #937. (3) Nothing of one tenant reaches another, no payload in logs, fail closed when a store does not answer. Rules as named constants with their source; a number that is a founder's choice gets a careful default and becomes a question in the PR. Only this plan row may change, to `done` if its whole scope is met. Draft PR only.

## Audit statements checked on main (5755f9569)
- True: `relay` stops at the first failure of any kind; no dead letter, no age, no gap check; `outbox.py` says so itself.
- Not complete ("one rest"): Eldon's answers on #937 also promise the partner's M1 and L1 to L4 of that review "with the next PLT-038 pull request". And four findings of the partner's last review of #692 are still true on main, reproduced with made-up data: N1 (a changed amount is a mismatch for one run only, then a proposal with the old amount stands without an alert), N2 (a fact that never becomes final never alerts), N3 (an unknown attempt state opens a proposal), N4 (an answer that cannot be hashed stops the whole list). N2 is against the row's own text, "alerts on aged discrepancies". No log or question entry had them.

## Files touched
- `services/control-plane/reconciliation/outbox.py`: refusal, dead letter, order per record, `requeue`, one relay per store, a checked acknowledgement; the rows of a transaction are built before anything commits.
- `services/control-plane/reconciliation/outbox_check.py`: new, the `R-OUTBOX` jobs.
- `services/control-plane/reconciliation/reconcile.py`: four results for `R-OUTBOX`, whole-number figures in an alert; N1 to N4 of the partner's last #692 review.
- `services/control-plane/reconciliation/scheduler.py`: M1, L1 (text), L2, L3 of the partner's #937 review.
- `services/control-plane/tests/reconciliation/`: `test_outbox_checks.py` new; cases added to `test_reconciliation.py` and `test_collector_limit.py`. Two older cases changed with their rule: the fake event store now answers with a sequence, and the two "not final" cases lie inside the grace period.
- `services/control-plane/README.md` (PLT-038 section), `docs/architecture/record-ownership.md` 4.5 (how a service store keeps the order, where it is built), `docs/PLAN.md` (this row only).

## How the order of one record is kept
A refused event and a dead letter hold up the later events of their own record (`subject` in the events contract) and of no other record, also when they are written later. The dead letter keeps its place in the outbox, so a released one goes out before the events that waited behind it. Chosen over letting later events pass, as the engine outbox does: a consumer would see an update of a record whose creation it never got, and a released event would come last. The price is that one record waits until a person acts; `R-OUTBOX` reports both the dead letter and the events that wait.

## Decisions
- No founder decision taken. `MAX_WAIT_SECONDS` (one hour) is a placeholder next to those of record-ownership.md section 8 point 1. `MAX_REFUSALS` (5) is the number of the engine outbox, held equal by a test. Open questions are in the PR: the waiting time, how often the check runs, who may release or drop a dead letter, one number for both outboxes.
- Refused means an error code of the event store (`EVS-...`), as in `record_events.py`. `EVS-CAUSE-001` is the exception: the event it waits for may still be in another outbox.
- #937 L4: the third push of that PR (the test) was written by Claude Sonnet 5.6; that log's own text does not say so, and logs are append-only.

## Found, not changed
The engine outbox (ERP-009, partner's lane) lets later events of a record pass its dead letter and counts faults of the event store as tries. No sink is configured there today (ERP-047).

## Checks
- The new cases against main's code first (Python 3.11, macOS): 10 failed, one or more for each of N1 to N4, L2 and L3; 136 others passed. `test_outbox_checks.py` could not load there, because `outbox_check.py` did not exist.
- `services/control-plane/tests/reconciliation` with the change: 201 passed. `test_outbox_checks.py` and `test_collector_limit.py` five times more: 87 passed each time.
- 54 rules broken one at a time on a copy, from a green start: 53 made at least one named test fail. The one that did not (the gap numbers are whole numbers) was a second check of what `run_job` already refuses; it is removed, and two cases were added for the behaviour. A first round of this proof was thrown away: the unbroken code had one red test (a wrong expectation of mine). It hid three gaps: no test that events without a record do not hold each other up, a record that could commit without its event when the event's subject was bad (now fixed, with a test), and a check that did nothing (removed).
- After that last edit the three test files run on CI only; a small script outside the repo showed the two new cases end as `failed`.
- Draft PR #1023. The whole control-plane suite runs on CI only (the Mac is loaded): every check green at 456774182, the edited test files included. The commit after it changes this log and the test command in the README (it needs `jsonschema` and `referencing` now).
- `check_docs.py` (0 errors, 1 old warning), `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py`: OK.

## Round 2: the review of 93ab61b87 (Claude Sonnet 5.6: 3 Medium, 4 Low, RULES 42 passed)
Brief, shortened: close every finding in this pull request, so that the row is really done; of the "next slice" list in Eldon's review of #937 do what belongs to this row, point 3 in any case, each with a test; what belongs to another open row goes into that row's text; no new row; say when the change passes 1,000 lines without tests.

| Finding | What was done | Test |
|---|---|---|
| M1 engine outbox | Said in record-ownership 3.1 rule 5 and 4.5 and in the PR, with the question to the partner; the partner's code and row are not touched | none, text |
| M2 amount that was not final | The first amount counts from final facts only | `test_a_part_of_an_amount_that_was_not_final_yet_is_matched` |
| L1, L3 | README and the module text say that the reasons stand in the journal; 4.5 says that a cut at the end of the sequence is not seen | none, text |
| L2 | `outbox_send_failed` names the event; README and the module text say that such an event holds up the whole outbox | the two existing cases of a passing fault |
| L4 (N5 of #692) | A declined capture under a reference never issued is a mismatch; a bad field gives one finding, not two; a handler of the de-duplicator may hand on another event | three new cases in `test_reconciliation.py` |

M3, the list of #937 (tests in `test_scheduler_recovery.py` unless named):
1. Own connection: README and the comment at `Collector`. No collector exists that a test could check; DSC-023 (first real connector, open, Eldon's) now has to meet the list and test it.
2. Stop and restart: the run ledger knows whether an attempt ended; a run that was cut off runs once more in the same night when its lease is free, also under a new scheduler on the same stores; never a third time. SIGTERM belongs to the program around `tick`, which does not exist yet: it is in the list.
3. Settled operation: the journal state carries the open operations per module, and `unknown_outcome_findings` asks for them too.
4. `max_findings`; the other conditions are in the list.
5. `check_missed` has its own time limit, the alert `missed_check_failed` and a sign of life.
6. Limit per provider, counted in tenants: one tenant whose own data makes its collectors hang must not stop the provider for the others.
7. `run_again` with the name of the person, in the journal and in any alert.
8. The numbers are in record-ownership section 8 point 1.
9 was done in round 1. 10: the message names both settings; the case at line 255 of `test_collector_limit.py` uses `tick(s)`; the rest was done in round 1.

New placeholders for the founder: 2 tenants per provider, 10,000 findings, 60 seconds for the watch.

The four questions to the founders in the PR (record-ownership section 8 point 11, and 4.5 for whoever builds the host and the staff screen; no new row, because no open row wires a scheduler host): (a) an alert when an event waits longer than one hour, kept until the first real event store; (b) the check runs hourly before the first customer, nightly until then; (c) support staff may release a dead letter, with an entry in the audit log, and a second person approves dropping one; (d) five refusals. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.

Checks of round 2:
- The new and changed cases against the code of 93ab61b87 first (Python 3.11, macOS): 48 failed, 181 passed. 11 of the 48 fail only because `unknown_outcome_findings` takes two more arguments now.
- With the change: 229 passed, and again four times.
- 47 rules broken one at a time on a copy, from a green start: 46 made a test fail. The other one (a reference that cannot be looked up) had no test; it has one now.
- After that case and one for the hourly check were added: 231 passed, and the broken rule without a test is caught.
- The whole control-plane suite runs on CI only.
- The first green run had one red case, a wrong expectation of mine: a job enrolled tonight is not missed tonight.

## Round 3: the check of a8f37c98a (Claude Sonnet 5.6: 2 Medium, 2 Low, RULES 42 passed)
Brief, shortened: close the four points in one push, main merged; record the answers to questions 5 and 6 on the general word.

| Finding | What was done | Test |
|---|---|---|
| F1 the row said `done` before the partner's answer | `doing`, with what is left in the row and in record-ownership 4.5 | none, text |
| F2 two tenants whose collectors never return kept their provider from all others for good | The two-tenant rule counts only collectors given up in this tick; jobs whose last attempt did not succeed start last, per job and not per tenant; the alert names the provider; the list before real collectors asks for a total time limit | `test_tenants_whose_collectors_never_return_do_not_stop_their_provider_for_the_others` (three nights, a run by hand, a restart), `test_only_the_jobs_that_failed_start_last_not_their_tenant` |
| F3 a run by hand | Every alert of it names the person; the text says where a failed run is named | `test_every_alert_of_a_run_by_hand_names_the_person` |
| F4 | README and 4.5 say "Eldon's side, partner pending" | none, text |

One difference from the review's smallest fix: it asked to count a hung thread in the slot it started in. Then the others would still be refused for the whole first night, when nobody has failed before and the hanging tenants may come first. So it counts in its tick only, and the others run at the next tick. In exchange a provider that is really down could collect two more threads at every tick, up to the limit of all tenants. Hence one more rule without a new number: one provider holds at most half of `max_running_collectors` (`test_one_provider_never_holds_more_than_half_of_the_threads`). With 4 threads for each tenant that takes eight tenants, so a few cannot cause it.

Questions 5 and 6 (record-ownership section 8 point 11 (e) and (f)): the placeholders stay until they can be measured on a host; the engine outbox may stay outside `R-OUTBOX` once the partner has named the row that takes it. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.

Checks of round 3:
- The new and changed cases against the code of a8f37c98a first (Python 3.11, macOS): 8 failed, 229 passed; the case with the three nights is among them.
- With the change: 237 passed, and again three times. One older case compared the order of the alerts of a second night and was changed with the rule: a check that failed last night comes last.
- 13 rules broken one at a time on a copy, from a green start: each made a test fail.
- The whole control-plane suite runs on CI only.

## Round 4: the partner's answer
The third push passed its check (Claude Sonnet 5.6 at e4232c189, RULES 42 passed). The partner answered question 6 on 2026-12-24 (https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8047143971): ERP-047 takes the engine's own outbox, no new row. They add to that row in their next plan edit: order per record behind a dead letter, a store failure uses up no try, a way to release a dead letter, the age of the oldest waiting event. The event whose cause is not stored yet goes into the same row; they have not checked that point yet. Written into record-ownership 4.5 and section 8 point 11 (f); PLT-038 set to `done`. The ERP-047 row is not touched here. The partner's side on points (a) to (e) is still pending. Text only, main (7c32b3cca) merged; no code and no test changed.

## Tokens or cost
Unknown.

## Next step
Independent review by a different model (RULES 42), Eldon's line-by-line, the partner's review. Before a real event store: its own time limit, a decision on who releases a dead letter, and the list in the scheduler docstring.
