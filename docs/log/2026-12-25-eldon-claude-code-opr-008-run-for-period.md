# Session log: opr-008-run-for-period

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-008

## Summary
A saved report can be run from the chat for one month or one day (ADR-0168, Proposed). Code checks the period against the metrics of the report, reads role and scope from the live setup at every run, and the answer says which time the figures cover and by which rule they count.

## Files touched
- `services/operate/reports/period.py` (the date rules, moved from the report routes so both use one), `reports/run.py`, `reports/builder.py` (`grains`), `reports/errors.py` (`RPT-010`, `RPT-011`).
- `services/operate/runtime/report_tool.py`: the tool port for `report.run`.
- `services/operate/readroutes/`: uses the shared date rules; no change in behaviour.
- `services/operate/toolapi/gen_platform.py`: `period`, `as_of` and `counting` on the generated tool, a description without the claim that rows follow the caller's scope.
- `contracts/`: Tool API 0.8.0, error catalog 0.6.0, README and the pinned tests.
- Docs: ADR-0168, the reports README, the OPR-008 row.

## Decisions
- ADR-0168 (Proposed). A role limited to a part of the company gets no figure while the metric layer cannot narrow one.
- Months stay cut at midnight UTC by the time a record was written. The answer says so; the change of the cut needs its own decision record and follows in this row.

## Checks
Tests were written before the code. Each rule was broken once in a scratch copy to see a test turn red. The first breakage run was void, because the copy lacked a folder and the unbroken code failed there too; it was repeated on a complete copy. One breakage was then not caught (the metric rights check in `grains`, which a second check covers); a test for it was added. Results are in the PR.

## Tokens or cost
Unknown.

## After the first review (different model, 2 Medium, 3 Low)
- The run itself refuses a person with a hidden field in any role they hold, also a field in the rows of a record; before, it relied on an authorizer that no code puts in front. One sentence for this and for a limited role (`report_not_for_role`).
- The reason of a refusal and the time a figure covers now reach the person from code: a new optional `said` on the chat stream's tool result, shown by the web chat in Arabic or English. The model gets the refusal's sentence too.
- The tool port passes on whether the port behind it can park a write. The contract says that the roles a person holds come from the session. The decision index says "tool result".

## Next step
Filters in a saved report, on a branch on top of this one.

## After the review from the partner's side (4 Medium, 8 Low)
- A person whose setup nobody asked gets no figure from the metric layer, and drafting or saving a report asks the live setup like every other way. Hidden fields are looked for in rows inside rows, to any depth.
- Code writes a line with every computed figure on the person's screen, for a report and for `metric.query`. A line from code was chosen over a check of the model's text: the model has no part in it, and such a check misses a wrong month or name beside a right number.
- The model is shown only the reports and metrics the caller's roles may ask for.
- A shared report with a figure the person may not read answers as on the routes; a record of another company has no sentence; the tool tells the model to ask for a period that was not named.
- Moved to the switch-on row (OPR-047): an audit event for the two chat tools, and the lines from code in the stored answer.
- `main` came in through #1012; the OPR-047 row holds the changes of both sides.
