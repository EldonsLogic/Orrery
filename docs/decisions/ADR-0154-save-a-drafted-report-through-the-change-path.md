# ADR-0154: A report drafted in the chat is saved through the change path, after the person's yes

Status: Proposed
Owner: eldon
Approved by: pending. Needed: Eldon's line-by-line review, a security review by a different model (RULES 42), the partner's review of the PR that holds this ADR.

Plan ID: OPR-008. Tier 3 (it adds to the Blueprint from the chat and adds an entry to the Tool API error catalog).

## Context
[Spec 04](../specs/04-operate.md) item 6 says a report drafted from plain words is "saved as a Blueprint report via the change path". The builder (`services/operate/reports/`) drafts, checks and runs a report, but its result could be neither saved nor reached from the chat. The change path (`services/operate/change/`, OPR-009) refuses it: a report names its readers (`visibleToRoles`) and its metrics, and both are on the list of things a chat edit may never carry (Q-280). That list guards edits the model writes freely. A report from the builder is something else: code has checked every metric against the rights of the person who asks, and every reader against the roles of every metric.

## Decision
1. **One typed way in.** `ChangeService.propose_report` takes one report from the report builder. It makes the only edit that may add a report. The model's own edit list cannot carry it: the mark is set by code and never decoded, so a report added by an ordinary drafted edit is still refused.
2. **What it may hold.** The resulting diff must be exactly one added report with an id, a kind, two names, metric references with a display, readers and the builder's provenance. An entity, a filter, a split or a schedule is refused (`policy.check_new_report`). It is the one exception to Q-280's "no permissions from chat", and it is narrow: it adds a reader list to a new report and changes no existing role, reader or permission.
3. **Whose rights.** The builder checks the report with the asking person's roles when it is drafted. The change path asks the builder again when the preview is made and once more after the yes, with the roles the person has at that moment. Every metric must be readable by that person, and every reader role must be able to read every metric, so a report never shows a figure to a role that could not already read it. No check wired, a check that breaks, or a preview that cannot be written in words: refused.
4. **Who may save.** The roles that may change the setup from the chat (`allowed_roles`, set by the host), as for every other change. Anybody else is told so in one sentence before a model is asked. See Q1.
5. **Approval and undo.** Risk R2, the same digest-bound yes, expiry, single use, stale check and audit as every change. The preview says in words whether it is a report or a dashboard, the name in both languages, the figures, the readers and that the figures cover the whole company. The diff compiles to one `report.upsert` whose inverse is `report.disable`; a test applies it and takes it back on the contract's fake adapter.
6. **Names, ids and number.** A name another report already has is refused; case, spacing, accents and hidden characters do not make a name different. A taken id gets a number. A rename from the chat keeps the same rules: a name with a figure, a percentage or a third language is refused, because the report screens would hide the report, and the preview shows the old and the new name. A company can have 100 reports, the number the report list serves; the next one is refused in words. A setup made elsewhere can hold more: the list then shows the first 100 and counts the cut for operations (`list_cut`).
7. **From the chat.** The router marks "create, add, build or save a report (or dashboard)" as a change of risk R2 with the reason `report_object`. The report must be the thing that is made: the words before it may only say what a report shows or how often, and the word after it must start a description. A field with "report" in its name, an inspection, delivery or expense report, and any record type the company itself calls a report keep the route they had, as do "show", "run", "give me" and "make a report of ...". A second order in the same sentence asks the person first. `reports/save.py` is the chat's change port: marked turns go to the builder, all others to the change service. Every `RPT-` refusal is told in the catalog's English or Arabic.
8. **Filters.** New code `RPT-009`, catalog entry `report_option_not_supported`: a report cannot be filtered, split or scheduled yet, ask without that part. Error catalog 0.4.1 to 0.5.0 (one new id, nothing else changes). Reason: three metrics take a customer or branch id as a parameter, but a Blueprint filter names a field of an entity, nothing maps one to the other, and the report routes accept no filter value. A stored filter that a run ignores would show a figure for the whole company under a narrower name.

## Founder questions (open before acceptance)
- **Q1, who may save (recommended: as built, only roles that may change the setup).** The alternative is that anybody may save a report only they can open. It needs its own reader rule, because readers are roles and not persons. Until answered the code refuses.
- **Q2, a report with metrics only has no record type (Eldon and the partner; recommended: the engine adapter keeps such a report in its record of the setup and writes nothing to the engine).** The figures come from the metric layer, so the engine has nothing to hold. Today the real adapter refuses `report.upsert` without an entity before any write (`unbuilt_definition_reason`, BPL-033), so on a real site the person is told "The change could not be applied. Nothing was changed." The alternative, naming an entity such as the sales invoice, would put the report on a ledger record type, which Q-280 keeps out of the chat. `apps/engine/` is the partner's lane; nothing is built there.

## Alternatives rejected
- **Allow `visibleToRoles` and `metrics` in the model's edit list:** the model could then write readers and metrics nobody checked.
- **A new Tool API tool that saves a report:** `blueprint.propose_change` is never callable by an agent (ADR-0048); a side door for reports would weaken that rule.
- **Drop an unsupported filter and save the rest:** the person would trust a figure that is not what they asked for.

## Consequences
- The host turns it on with one line: `ChatService(change=wire_report_save(builder, blueprints=..., drafter=..., clock=..., allowed_roles=...))`. No deployed host builds the chat yet.
- Still open for OPR-008: a host that builds the chat with `wire_report_save` and a real change port (Q-281), the model call behind the drafter port, running a saved report from the chat (`report.run` has no period argument), filters, splits and schedules, and Q2.
- `services/blueprint` now comes last on the import path of the change path, because its own `metrics` package hid Operate's when the chat was loaded first.
- Arabic texts are unreviewed (ADR-0033).

## Supersedes
none
