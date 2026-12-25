# ADR-0130: First pilot agent is a draft-only receivables reminder

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: Eldon chose "the recommended option on our criteria" in chat on 2026-12-17 and approved the role; line-by-line review and the partner's review are still due)

## Context
OPR-016 asks for one optional, draft-only pilot agent, chosen with the lead, with role, tools, caps and kill switch per [SEC-020](../security/agent-least-privilege.md). The lead is the Qatar pilot lead, a bookstore. Eldon holds their real data export outside the repo; the repo carries only a hand-written synthetic sample shaped like that export. Eldon asked for the recommended choice judged on security first, then correctness, scale, accessibility, performance, cost and tokens.

## Decision
1. **Role.** `receivables_reminder` v1 ([definition](../../services/operate/agentdefs/definitions/receivables_reminder.v1.json)): finds posted customer invoices overdue by at least 7 days and writes a reminder draft per invoice, in Arabic or English by the customer's language, for a person to review. It never sends, submits, posts or changes a record. Every draft needs a human approval; sending stays a human action in the channels flow.
2. **Tools.** Exactly `sales_invoice.list`, `sales_invoice.get` and `customer.get`, each a generated R0 read; the loader refuses any other tool list (pinned in code). A grant can only narrow this list, and each granted tool must still be an R0 read in the tenant's Tool API at grant and run time. Data classes C1 and C2 only. No action-policy rows.
3. **No model in v1.** Draft text is a fixed i18n template; days overdue and amounts come from code; the customer name is sanitised, flagged and bidi-isolated, and free-text notes are never read. Model cost cap is 0.
4. **Caps (pilot values for this definition, not the platform D-5 answer).** Per run: 60 tool calls, 200 rows read, 20 drafts. Per day: 2 runs, 120 tool calls, 400 rows read, 40 drafts. A 7-day cooldown per invoice. Grant lifetime 14 days by default (a grant with no `expires_at` expires 14 days after its `issued_at`), 30 at most. Every cap is enforced on the drafting step (`build_drafts`): a run may start only while each daily counter is under its cap (at the cap is refused), per-run tool calls above the cap refuse the run, and rows read and drafts are cut to what the per-run and remaining per-day caps allow.
5. **Kill switch.** Platform (all definitions or this one), tenant and agent levels, read before every run and before every draft, no cache; a store fault or any answer other than `False` counts as engaged.
6. **Gate.** `build_drafts` runs `check_run` itself, so a caller cannot skip it. The session tenant must equal the grant tenant (ASCII `t_` ids only); only `active` grants run; the grant version must equal the current one; the clock must be timezone-aware; any malformed definition, grant, usage counter or row is refused or skipped with a reason code.
7. **Host.** `agentdefs/host.py` runs the agent through the scheduler ([ADR-0064](ADR-0064-scheduled-agent-authority-and-budgets.md)). It is off unless its deployment setting is exactly `True`, and it works only for a company that the platform's own store calls made up; both are asked again on every run. Setting an agent up gives it no permission: until a grant for that agent (`ag_<schedule id>`) and that person exists, every run is refused. Each read is one Tool API call as that person, marked as an agent's and tainted. A finished run's drafts reach the inbox only when they are, one by one, what the fixed code wrote in that run; otherwise none does. The person who set the agent up sees every run, refusal and stop with a text in Arabic or English.
8. **A right is looked up when it is used.** A right that is taken away mid-run ends the run at its next read; a role that is lost after the last read withholds the drafts before they are handed over. In both cases no draft is left.

## Alternatives rejected
- The agent's own word for how many calls it made and what it read: the desk that makes the calls counts them, and compares the drafts with what the fixed code wrote.
- Checking the day's caps when a run ends: two runs that start together would both pass; a run takes its whole share first and gives back what it did not use.
- Cutting the drafts of a stopped run to those written before the stop: the person who stopped the agent would still find its work in the inbox.
- Model-written reminder text in v1: puts customer-controlled text in a model context and costs tokens for little gain; can come as v2 under the same caps once the injection evals cover it.
- An agent that sends reminders after approval by itself: adds an external-send effect to the agent; sending stays with the human in the channels flow.
- A stock reorder or sales-summary agent first: lower value to the lead than unpaid invoices, and stock reads widen the data the agent touches.
- Including `customer.list` or contact fields: not needed to draft; the reviewer picks the recipient at send time.

## Consequences
- Metering uses an injected `UsageMeter` port (`today` and `record`); the default `UnreachableMeter` refuses every run. The host brings the store (`agentdefs/usage.py`); usage that cannot be read or recorded refuses the run (fail closed).
- Invoice names and customer ids must match a strict pattern (letters, digits, `/ _ . -`) or the row is skipped as malformed.
- Still to come on OPR-016: grants given by a person through the approval flow and a stored grant record, the approval inbox with its decisions (OPR-007; the host's inbox is in memory and cannot approve or send), stored schedules and run history, a route and a screen, the real authorizer and engine port with the agent's id on every call (OPR-004), a run on request by its owner, the customer's language, and TC-01 to TC-23 of [agent-least-privilege](../security/agent-least-privilege.md) before any pilot data.
- The Arabic template is unreviewed (ADR-0033) until a native reviewer signs it off.
- Conditions on the scheduler slice, met by the host: the usage store checks and reserves in one transaction (`today` then `record` is two steps, so two simultaneous runs could both pass) and claims a run id once; `check_run` runs before any read; the desk that makes the Tool API calls counts them; the row limit of a list is what the run has left; calls count also when the run is refused; a run that crashes keeps its whole share. The day of the caps is the UTC date, days overdue count in the company's own time zone.
- `build_drafts` reads the generated Tool API shape: `sales_invoice.list` rows with `id`, `customer`, `due_date`, `outstanding_amount` (`currency`, `value`) and `state` (`submitted` is open); `customer.get` has no language field, so drafts are Arabic unless the wiring supplies an optional `language` per customer.
- `customer.get` also returns contact details (marked sensitive). The drafting code never reads them; the host puts every answer through the privacy field filter for that person's role (OPR-026) and hands on the name only.
- Drafts made before a mid-run kill are returned as drafts only; the host throws them away, and the scheduler discards what a stopped run drafted (ADR-0064).
- Changing tools, caps or mode needs a new definition version and a new ADR.

## Supersedes
none
