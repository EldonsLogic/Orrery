# Session log: plt-038-second-read

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (author; no advisor, no sub-agents)
Plan IDs: PLT-038

## Summary
Round 6 of PR #1023: the six Lows of the second read of 3f7d3a29 (Claude Sonnet 5.6: RULES 42 passed, no Blocker, High or Medium) are closed in one push, before the partner's side reads the PR again.

## Brief (ADR-0031 condition 4)
From Eldon's coordinator session, shortened: two people could drop any event that waits for its cause, while the PR text said only one whose cause was dropped; make the code do what the text says and refuse the others with a reason of their own, tests first. One test for each of the five breakages that no test noticed. GTM-006 also names the journal, the approvals, the alert channel and the watch for missed runs; GTM-006 or PLT-019 says that a dead letter of the pilot is only reported until the staff screen exists. The remaining Lows of the review. No new row, ERP-047 untouched, no new merge of main.

## What was done
| Low | Change | Test |
|---|---|---|
| L1 the drop was wider than the text | An event that waits for its cause can be dropped only once that cause was dropped, in this outbox or in another one of the tenant that the caller hands over (`others`). Any other gets `CauseNotDropped` | `test_an_event_can_be_dropped_once_its_cause_was_dropped_and_not_before`, `test_the_dropped_cause_may_be_in_another_outbox_of_the_same_tenant`, `test_no_other_waiting_event_can_be_dropped` |
| L2 no way out by hand | Said in the docstring of `outbox.py` and in record-ownership 4.5; no new act | none, text |
| L3 a wish to drop could not be taken back | `cancel_drop`, with person and entry; the text says that a wish has no time limit | `test_a_wish_to_drop_can_be_taken_back_and_the_event_stays` and the cases for every act |
| L4 the rows | GTM-006 and PLT-019 complete, see the brief; PLT-019 also says that two accounts of one human are one person | none, text |
| L5 the audit port | An act hands the audit store the tenant and the entry, so `AuditStore.append` fits as it is; the text says that it must give up by itself | `test_the_audit_store_takes_the_entry_of_each_act_as_it_is` |
| L6 five breakages unnoticed | One test each: a sent event is never marked as dropped; the default wait lets every hour run; any error of a step is contained; a wait between steps; after a kill the check runs again in the same hour. None of them showed a fault | `test_dead_letters.py`, `test_host.py` |

## Decisions
- No founder decision taken.
- L1 is narrower than the reviewer proposed (they would have changed the text); the brief asks for the code. The price: an event whose cause no store knows has no way out by hand. It is alerted at every run of the relay and waits until the cause or the code is corrected.
- The cause may lie in another service's outbox, so `ask_drop` and `drop` take the tenant's other outboxes. An outbox of another tenant is refused.

## Files touched
- `services/control-plane/reconciliation/outbox.py`, docstring of `host.py`
- `services/control-plane/tests/reconciliation/`: `test_dead_letters.py`, `test_host.py`, `test_outbox_checks.py` (three calls for the audit port)
- `services/control-plane/README.md`, `docs/architecture/record-ownership.md` 4.5, `docs/PLAN.md` (PLT-019, GTM-006)

## Checks
- The new and changed cases against the code of 3f7d3a29 first (Python 3.11, macOS), in the three files that changed: 45 failed, 118 passed. Many of the 45 fail there because the audit port takes the tenant too and `cancel_drop` did not exist. The new cases of `test_host.py` passed there: they hold what the code already did.
- With the change: 163 passed in these three files, 2309 in the whole `services/control-plane/tests`.
- 22 rules broken one at a time on a copy, the five of L6 among them: all caught.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py`, `scan_secrets.py`: no errors.
- `merge-bookkeeping` on GitHub stays red for the hand-resolved row DSC-023 (merge 6fb2aa15f); it is not a required check.
- Not checked: real stores, two scheduler hosts, the interval of the engine's relay. No second model has read this push yet.

## Tokens or cost
Unknown.

## Next step
A read of this push by a different model (RULES 42), then the partner side's review, Eldon's line-by-line.
