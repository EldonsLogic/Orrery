# ADR-0168: A saved report is run from the chat for a month or a day that code has checked

Status: Proposed
Owner: eldon
Approved by: pending. Needed: Eldon's line-by-line review and a security review by a different model (RULES 42).

Plan ID: OPR-008. Tier 3 (a chat tool that reads company figures; Tool API and error catalog versions).

## Context
[Spec 04](../specs/04-operate.md) item 6: a saved report is run from the chat. The generated tool `report.run` takes a report id and filters, but no period, while every metric needs one: a calendar month or a day ([semantic layer](../product/semantic-layer.md)). No code ran the tool. Its description said that rows are limited to the caller's scope, and nothing in the metric layer does that: every figure covers the whole company.

## Decision
1. **Two arguments.** `period` is one calendar month (`YYYY-MM`), `as_of` one day for balances. Left out, the day is the last day of the chosen month, or today while that month runs. A day given beside a month is taken as given, also outside that month; the answer names the month or the day of each figure. The tool tells the model to ask the person for a period they did not name. Free text such as "last quarter" never reaches the metric layer.
2. **Checked by code against the metrics of the report** (`reports/period.py`): a report with a monthly figure needs a month; a day is taken only if a figure is counted on a day; an argument that no figure would use is refused, never left out in silence. Nothing later than today in the company's time zone, nothing more than ten years back. The report screens use the same functions. A fiscal year, a quarter or a range is refused, because no metric is defined over one.
3. **Role and scope at every run** (`reports/run.py`). The live setup is read each time: the reports, their readers, what each role covers and may read, and which fields it hides. Which roles the person holds comes from the verified session and is not looked up again: a role taken away counts until the session carries it no longer. Who saved the report plays no part. A person needs a role that may use the chat, covers the whole company and is a reader of the report. If several of the person's roles are readers, all of them must cover the whole company (the rule of ADR-0153 item 4: scopes are never added up). A figure is open only through one role that may use the chat, covers the whole company, is named by the metric and may read every record type the figure counts ([ADR-0126](ADR-0126-report-and-department-read-routes.md) item 17); rights of several roles are never added up. A report shared with the person that holds a figure they may not read is answered like one that does not exist (`RPT-005`), as on the report routes.
4. **A limited role gets no figure, and neither does a person with a hidden field.** Refused before the report is looked up: a role limited to a branch, a warehouse, a department or its own records, a person whose roles may read the records of no figure, and a person for whom any role they hold hides any field of a record type, of its rows or of rows inside those, to any depth (the rule of ADR-0153 item 7). Nothing says which fields a figure is counted from, so one hidden field stops every figure. The run checks this itself; it does not rely on an authorizer that a host puts in front. The metric layer gives no figure at all to a person whose setup nobody asked, so a new way to a figure is closed until it asks. All these cases get the same sentence, which speaks only of the person's role, and the answer is the same for a report that exists and one that does not. This ends when the metric layer can narrow a figure and names its fields.
5. **Figures only from `MetricService`,** from one reading of the records, all of them or none, never cached across runs. Any doubt (setup, time zone, currency, clock, records) gives no figure. A record of another company stops the run and is logged.
6. **The answer says what it counts.** The result holds `counting`, a text in Arabic and English written by code: from when to when in company time, whether the period is still running, and that a document counts at the time it was recorded and not by the date written on it.
7. **Code tells the person, not the model.** The tool result on the chat stream has one new optional field, `said`: a text in Arabic and English. For figures it is one line for each figure (its name, the month or day, the currency and the computed value) and then `counting`; for a refusal it is the catalog's own sentence, only from an entry without parameters, so no record value travels in it. `metric.query` sends such a line for its figure too, with the branch or customer it is limited to. A record of another company is logged and told to nobody: that refusal has no sentence. The web chat shows it in the reader's language as a line in the conversation, as plain text; anything that is not a text in both languages is left out. The model has no part in these lines and cannot change or leave out one of them; its own words stand beside them unchecked. This holds for every tool whose refusal has such a catalog entry, not only for reports. The model also gets the English sentence of a refusal, so that it does not guess a reason.
8. **The model sees only the reports and metrics the caller may ask for.** `requires_by_value` of the tool definition says which role may pass which id. The allow-list of a run (`runtime/allowlist.py`) shows the model only the ids that one of the caller's roles may pass, for `report.run` and `metric.query`; with none left, or a definition that leaves it open, the tool is not shown. The run still decides on its own (item 3).
9. **Versions.** Tool API 0.8.0 (0.7.0 is ADR-0153), a compatible addition; the generated tool's `version` is 2. Error catalog 0.6.0 with `report_period_not_valid` (`RPT-010`) and `report_not_for_role` (`RPT-011`).

## What a month is today
The metrics cut by a time stamp, not by a posting date: `parse_window` and `_documents` in `services/operate/metrics/registry.py` compare the event's `occurred_at` with a month that starts at 00:00 UTC. The writers stamp the moment the event is written (`record_events.py`, `now_iso`). So an invoice issued on 2026-12-01 at 01:30 in Riyadh (2026-11-30T22:30Z) counts in **November**. This touches entries before 03:00 in Riyadh and Doha, before 04:00 in Dubai and before 02:00 in Cairo (03:00 in summer time). A document dated 30 November and entered on 2 December counts in December. Nothing emits `document.issued` yet (Q-670), so no real figure is affected today. This ADR does not change the cut; `counting` states it. The change needs its own record and follows in this row (OPR-008); the semantic layer names it as a follow-up.

## Alternatives rejected
- **Let the model turn words into a period and pass it on unchecked:** a wrong month gives a right-looking figure.
- **Give a limited role the company figure with a warning:** it shows what the role may not see.
- **Cut months in the company's time zone here:** it changes every existing figure and the screens; it needs its own decision.
- **Leave the hidden-field rule to the authorizer in front:** a host that forgets it would give the figure.
- **Leave it to the model to repeat the reason and the time covered:** a wrong month with the sentence left out looks like a right answer.
- **Check the numbers in the model's text (`check_narrative`) in place of a line from code:** it finds a wrong number and not a wrong month or a wrong name beside a right number, it refuses honest sentences, and it would have to hold back an answer that is already on its way to the screen.
- **Fill a missing period with the current month:** the person would not know that a choice was made.

## Consequences
- A host adds `ReportToolPort(SavedReports(metric_service, blueprint=..., tenant_profile=...), inner)` to its tool ports. No deployed host builds the chat yet (Q-281).
- The authorizer of ADR-0153 may stand in front of this port as well; neither replaces the other. This decision covers `report.run` only.
- A company in which every role has a hidden field gets no report in the chat until the metric layer names its fields.
- The stored history of a chat, and an answer that is sent again after a repeated message, hold the model's words without the lines from code. The plan row for the switch-on (OPR-047) holds this, and an audit event that names the report or metric and the period.
- Arabic texts are unreviewed (ADR-0033).

## Supersedes
none
