# Session log: sec-009-valkey-join-main

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: SEC-009

## Summary
#1040 takes in `main` at c9abf4590 (with #1005, which is merged), and ADR-0156 and Q-562 carry Eldon's answer of 2026-12-27 on the five settings. No code of the limiter, the adapter or the workflow changed. The adapter stays off by default and no host uses it.

## Merge
One conflict, `services/operate/tests/runtime/test_sharedlimit.py`, in `test_one_call_tries_a_store_that_rests_and_all_return_when_it_answers`. Both sides had made the test wait for the one call that tries. `main`'s text (6cdb3e8ca, 1da5b3b4a) is taken: it holds that wait too, and its time passes only when the test says so. The seven tests that this branch adds to the file, and its import, are kept. The other files that both sides changed (`docs/PLAN.md`, `docs/decisions/INDEX.md`, `docs/open-questions.md`, `services/operate/README.md`) joined without a conflict.

## Files touched
- `docs/decisions/ADR-0156-valkey-for-the-shared-chat-limits.md`: Eldon's answer with the exact question, the answers offered and what the message said ([#1040](https://github.com/EldonsLogic/Orrery/pull/1040#issuecomment-8129615626)). Partner: pending on the managed service at Google; the first four points have the partner's yes. Point 6 says, like the header, that the GitHub setting needs both founders (a Low of both sides' reads at cf8909a9). Status stays Proposed.
- `docs/open-questions.md`: Q-562, the same answer in short.

## Checks
On the joined tree, on this machine:
- `evals/tests`: 631 passed, 22 expected failures. `test_factory_drafting.py`, the reason why `python-tests` was red at d47392b7a, passes: `main` brought the fix (98ee4045a).
- `services/operate/tests`, complete, with the client library: 6,934 passed, 47 skipped (45 of them need a real server), 1 failed on macOS only, as before (`test_nobody_there`: a port that is bound and does not listen gives no refusal there). `services/operate/memory/tests`: 174 passed. `scripts/tests`: 1,529 passed; it holds the test that the Valkey check has no filter and no condition.
- With the rule "the first call tries a store that rested" taken out on a copy, the joined test turns red; the unchanged copy passes.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`: no error.
- No Valkey runs on this machine: the tests on real servers run on GitHub after the push.

## Decisions
[ADR-0156](../decisions/ADR-0156-valkey-for-the-shared-chat-limits.md): Eldon's answer is written down. Switching the limit on and its monthly cost still need Eldon's own word.

## Open
- Partner: the managed service at Google, and the card at the new head.
- The check `Limit store on Valkey 9.1` is not a required one yet: a GitHub setting that needs both founders, and a condition before any host switches the adapter on.
- Before the first host switches it on, from the reads at cf8909a9: name the Python parser in the settings, with a test; a size limit for an answer; a stricter look at the log lines in `test_what_waits_for_a_slot_asks_nothing_after_close`.
- A read of the join by a different model.
- `merge-bookkeeping` stays red on this pull request (it is not a required check): it passes a merge of `main` only when nothing but bookkeeping files conflicted. The merge e1fe67099 of 2026-12-25 and the one of today conflicted in other files, so both are for a reader.

## Tokens or cost
Unknown.

## Next step
SEC-009: after the merge the host wiring, the number of servers, the key secret, the alert, the proof on the managed service and the load test on a host.
