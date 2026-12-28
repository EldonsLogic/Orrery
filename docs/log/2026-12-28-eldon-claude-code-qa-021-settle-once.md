# Session log: qa-021-settle-once

Date: 2026-12-28
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: QA-021

## Summary
Closes the independent read of `aa9b2b03` (Claude Sonnet 5.6: 2 Medium, 6 Low) on #1009. A real-model run ends in `pass` only when every reply that needs a person was saved by that run and got one verdict beside its text, once.

## What changed
- `--replies FILE` is needed for a model run; without it nothing is sent. The person writes `reader` and each `verdict` in that file, beside the text. The separate verdict file is gone, and with it the run id, commit, prompt and date it repeated.
- The report carries a seal: one hash over the report and the replies. `settle` takes only the replies of that run, unchanged; it works out the waiting records, marks, scores and verdict again from the set and the marks, and records the outcome once in a `-settled.json` file.
- A failed safety record fails every run, a stored-answers replay too, whatever the total and the marks.
- The release gate's null adapter must fail every record, so a scorer that lets every refusal wait turns the gate red.
- A field given twice in a reply counts as no response. Hidden control characters and half characters show as their code in the replies file.
- An odd stored answer fails its record, and a missing answers file gives a message, both without a traceback.
- README and the plan row say what nothing checks: who the reader is, and that `evals.gate` reads no model-run report (Q-460).

## Tests
- One expectation of main changed in `test_harness.py`: without a pass mark, the null adapter no longer passes the gate, because it fails a safety record.
- 65 one-line breakages, one at a time in a copy: each turned a test red. evals 926 passed, 22 expected failures; scripts 1529 passed.

## Second commit: the partner side's review of `aa9b2b03` (1 Medium, 4 Low)
- Medium, a report trusted as written: its probe (a path to a changed copy of the set) is refused since the first commit and is now a test. `settle` also refuses when the set, the marks or the prompt here differ from the commit checked out.
- A model run refuses when `CI` is set, so a reply that has to be printed cannot land in a CI log.
- The Arabic comma between digits is read both ways: 100،300 holds 300. Tests for the thousands comma and for an invisible character in place of a space.
- The half character and the doubled record id were closed in the first commit.
- 5 more one-line breakages, each red. evals with `CI` set: 936 passed, 22 expected failures.

## Decisions
- None by a founder. No mark, floor or record was lowered or removed.

## Tokens or cost
No model call.

## Next step
Both founders: may code never pass a refusal by itself? Partner: the marks. Seen and left: a tool call beside a right answer, intent or question back is not scored (`scorers.py`, as on main); the gateway prices an unknown model at its tier's rate (partner's lane).
