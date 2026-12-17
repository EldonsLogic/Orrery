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

## Alternatives rejected
- Model-written reminder text in v1: puts customer-controlled text in a model context and costs tokens for little gain; can come as v2 under the same caps once the injection evals cover it.
- An agent that sends reminders after approval by itself: adds an external-send effect to the agent; sending stays with the human in the channels flow.
- A stock reorder or sales-summary agent first: lower value to the lead than unpaid invoices, and stock reads widen the data the agent touches.
- Including `customer.list` or contact fields: not needed to draft; the reviewer picks the recipient at send time.

## Consequences
- Metering uses an injected `UsageMeter` port (`today` and `record`); the default `UnreachableMeter` refuses every run, so nothing runs until the scheduler slice (OPR-013) supplies a real per-tenant, per-day store. That store is a condition of that slice; usage that cannot be read or recorded refuses the run (fail closed).
- Invoice names and customer ids must match a strict pattern (letters, digits, `/ _ . -`) or the row is skipped as malformed.
- Wiring to scheduled runs (OPR-013), the grant store and approval flow (OPR-007), the review inbox and audit events are later slices of OPR-016.
- The Arabic template is unreviewed (ADR-0033) until a native reviewer signs it off.
- Conditions on the scheduler slice (OPR-013): the usage store checks and reserves atomically (`today` then `record` is two steps, so two simultaneous runs could both pass); `check_run` runs before any read and the tool-call count comes from the Tool API, not the caller; rows are capped at fetch time (the cap here cuts rows already fetched); the drafting step records tool calls already made even when it refuses a run.
- `build_drafts` reads the generated Tool API shape: `sales_invoice.list` rows with `id`, `customer`, `due_date`, `outstanding_amount` (`currency`, `value`) and `state` (`submitted` is open); `customer.get` has no language field, so drafts are Arabic unless the wiring supplies an optional `language` per customer.
- `customer.get` also returns contact details (marked sensitive). The drafting code never reads them; the wiring slice must fetch customers with the privacy field filter on (OPR-026).
- Drafts made before a mid-run kill are returned as drafts only; the scheduler discards them under ADR-0064.
- Changing tools, caps or mode needs a new definition version and a new ADR.

## Supersedes
none
