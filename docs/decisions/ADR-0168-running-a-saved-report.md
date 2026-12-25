# ADR-0168: A saved report is run from the chat for a checked month or day, and can be limited to one branch

Status: Proposed
Owner: eldon
Approved by: pending. Needed: Eldon's line-by-line review and a security review by a different model (RULES 42).

Plan ID: OPR-008. Tier 3 (a chat tool that reads company figures; Tool API and error catalog versions).

## Context
[Spec 04](../specs/04-operate.md) item 6: a saved report is run from the chat. The generated tool `report.run` takes a report id and filters, but no period, while every metric needs one: a calendar month or a day ([semantic layer](../product/semantic-layer.md)). No code ran the tool. Its description said that rows are limited to the caller's scope, and nothing in the metric layer does that: every figure covers the whole company.

## Decision
1. **Two arguments.** `period` is one calendar month (`YYYY-MM`), `as_of` one day for balances. Left out, the day is the last day of the chosen month, or today while that month runs. Free text such as "last quarter" never reaches the metric layer.
2. **Checked by code against the metrics of the report** (`reports/period.py`): a report with a monthly figure needs a month; a day is taken only if a figure is counted on a day; an argument that no figure would use is refused, never left out in silence. Nothing later than today in the company's time zone, nothing more than ten years back. The report screens use the same functions. A fiscal year, a quarter or a range is refused, because no metric is defined over one.
3. **Role and scope at every run** (`reports/run.py`). The live setup is read each time: the reports, their readers, what each role covers and which fields it hides. Which roles the person holds comes from the verified session and is not looked up again: a role taken away counts until the session carries it no longer. Who saved the report plays no part. A person needs a role that may use the chat, covers the whole company and is a reader of the report. If several of the person's roles are readers, all of them must cover the whole company (the rule of ADR-0153 item 4: scopes are never added up). Only the roles that qualify lend their metric rights.
4. **A limited role gets no figure, and neither does a person with a hidden field.** Refused before the report is looked up: a role limited to a branch, a warehouse, a department or its own records, and a person for whom any role they hold hides any field of a record type or of its rows (the rule of ADR-0153 item 7). Nothing says which fields a figure is counted from, so one hidden field stops every figure. The run checks this itself; it does not rely on an authorizer that a host puts in front. Both cases get the same sentence, which speaks only of the person's role, and the answer is the same for a report that exists and one that does not. This ends when the metric layer can narrow a figure and names its fields.
5. **Figures only from `MetricService`,** from one reading of the records, all of them or none, never cached across runs. Any doubt (setup, time zone, currency, clock, records) gives no figure. A record of another company stops the run and is logged.
6. **The answer says what it counts.** The result holds `counting`, a text in Arabic and English written by code: from when to when in company time, whether the period is still running, and that a document counts at the time it was recorded and not by the date written on it.
7. **Code tells the person, not the model.** The tool result on the chat stream has one new optional field, `said`: a text in Arabic and English. For a figure it is `counting`; for a refusal it is the catalog's own sentence, only from an entry without parameters, so no record value travels in it. The web chat shows it in the reader's language as a line in the conversation, as plain text; anything that is not a text in both languages is left out. The figures themselves stay out of the stream. This holds for every tool whose refusal has such a catalog entry, not only for reports. The model also gets the English sentence of a refusal, so that it does not guess a reason.
8. **Versions.** Tool API 0.8.0 (0.7.0 is ADR-0153), a compatible addition; the generated tool's `version` is 2. Error catalog 0.6.0 with `report_period_not_valid` (`RPT-010`) and `report_not_for_role` (`RPT-011`).
9. **One filter: one branch.** The metrics declare two dimensions that a filter could use, `customer_id` and `branch_id`. Only the branch is taken: its values are in the live setup, so code can check one. A customer needs a reader of customer records that asks for the caller's rights; none is built (OPR-047). The only meaning is "is exactly this branch".
10. **Stored in the shape the Blueprint already has** (`filters: [{"field": "branch_id", "type": "select", "default": "<branch id>"}]`), so its schema does not change. The report has no entity, and every metric in it must be counted per branch. A person can also ask for a branch when running a report without one. A branch the report holds cannot be swapped or taken off, because the report's name speaks of it.
11. **Never left out, and no hint.** The checks of items 3 and 4 come first, so a limited role gets the same sentence with and without a filter, also for its own branch. An unknown branch is `report_branch_not_valid` (`RPT-012`), any other filter `report_option_not_supported` (`RPT-009`, its text is now true for both cases). Without the list of branches the host passes in, no report is filtered at all. `counting`, the preview before the yes and the report screen name the branch and say that an invoice recorded without a branch is not in the figure. A credit note without a branch gives no figure (`MET-006` rule of the semantic layer).
12. **Screens.** The run answer of the report routes names the branch (`branch`, route contract 0.3.0); a report whose branch is not known is not listed. Tool API 0.9.0, error catalog 0.7.0.

## What a month is today
The metrics cut by a time stamp, not by a posting date: `parse_window` and `_documents` in `services/operate/metrics/registry.py` compare the event's `occurred_at` with a month that starts at 00:00 UTC. The writers stamp the moment the event is written (`record_events.py`, `now_iso`). So an invoice issued on 2026-12-01 at 01:30 in Riyadh (2026-11-30T22:30Z) counts in **November**. This touches entries before 03:00 in Riyadh and Doha, before 04:00 in Dubai and before 02:00 in Cairo (03:00 in summer time). A document dated 30 November and entered on 2 December counts in December. Nothing emits `document.issued` yet (Q-670), so no real figure is affected today. This ADR does not change the cut; `counting` states it. The change needs its own record and follows in this row (OPR-008); the semantic layer names it as a follow-up.

## Alternatives rejected
- **Let the model turn words into a period and pass it on unchecked:** a wrong month gives a right-looking figure.
- **Give a limited role the company figure with a warning:** it shows what the role may not see.
- **Cut months in the company's time zone here:** it changes every existing figure and the screens; it needs its own decision.
- **Leave the hidden-field rule to the authorizer in front:** a host that forgets it would give the figure.
- **Leave it to the model to repeat the reason and the time covered:** a wrong month with the sentence left out looks like a right answer.
- **Fill a missing period with the current month:** the person would not know that a choice was made.
- **Free filters on any field of a record type:** nothing maps a field to a figure, and each would need its own rights check.
- **Let a role that is limited to a branch see that branch through the filter:** an invoice without a branch would be left out for that role without anybody who could notice; it waits for the scope rule of the metric layer.

## Consequences
- This narrows ADR-0154 items 2 and 8: a report from the chat may hold this one filter. The change policy takes exactly this shape. ADR-0154 question 2 changes with it: the engine adapter must also take a report of figures with this filter before saving is switched on with it. Until then the host passes no `branches` to the report builder of the saving path, and a filter is refused in words.
- The branch id in an event must be the branch id of the setup (Q-670, the emitter).
- Splits and schedules are not built: `MetricService` gives one figure and cannot group, and no scheduler runs reports (OPR-047).
- A host adds `ReportToolPort(SavedReports(metric_service, blueprint=..., tenant_profile=...), inner)` to its tool ports. No deployed host builds the chat yet (Q-281).
- The authorizer of ADR-0153 may stand in front of this port as well; neither replaces the other. This decision covers `report.run` only.
- A company in which every role has a hidden field gets no report in the chat until the metric layer names its fields.
- Arabic texts are unreviewed (ADR-0033).

## Supersedes
none
