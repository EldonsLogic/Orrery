# ADR-0153: Who may call which tool: one authorizer, asked at the last moment, from live sources only

Status: Proposed
Owner: eldon
Approved by: pending. Eldon's line-by-line read (ADR-0031), the partner's review and the security review (RULES 42) on the OPR-004 PR.

Plan ID: OPR-004.

## Context
- The Tool API contract ([tool-api.md](../../contracts/tool-api.md) section 4) fixes the order of the checks. The call service (OPR-021) had a port for steps 2 to 5 and nothing behind it.
- [ADR-0060](ADR-0060-role-assignments-in-regional-store.md) and [ADR-0062](ADR-0062-tool-api-roles-from-assignment-store.md) say where roles come from: a regional assignment store, asked on every call, an empty or failed answer denies. That store is not built (SEC-024). This record adds no store and no cache; the authorizer reads roles through the existing identity service and its injected resolver.
- [ADR-0039](ADR-0039-role-and-permission-mapping.md) (Proposed) forbids mixed scopes and holds back exports for masked or scoped roles.

## Decision
1. **One decision point.** `services/operate/toolapi/authorize.py` answers each question of the call service with `Allowed` or `Denied`. Anything else, an error included, denies.
2. **Nothing from the request is trusted.** Roles come from the sealed token claims through the identity service, which also checks the session, the membership and the tenant. Role ids in a request appear nowhere in the decision. The tool, its roles, scopes and field rules come from the applied plan; the tool handed over must equal the plan's, so a renamed, edited or outdated tool denies.
3. **Asked at the last moment.** Before the call; again just before a write reaches the engine; again after a read, before it is shown; and again before a stored answer is replayed. A right removed in between stops the call. A write that was already sent cannot be taken back.
4. **One scope.** If a caller's roles for a tool have different scopes, the call is denied. A role that may not read an entity gives none of its tools.
5. **Records.** The caller's record, and every record named in a field of a write, must be a record of the tenant inside the caller's scope. A missing record, another tenant's and one outside the scope get the same `not_found`. A place counts as the nearest branch, warehouse or department at or above it. A record at several places needs all of them inside the scope. A new or changed record stays inside the scope: a branch on a warehouse note must be the branch above the caller's own warehouse.
6. **Fields.** An argument for a hidden or read-only field denies, in a filter or an order too. Results keep only fields of the tool's output schema that no role of the caller hides, whichever of the roles gives the tool. (A role that may not use chat actions gives neither a tool nor a rule.) The same rules hold for the rows inside a record. The generator writes them into `field_access` as `lines.unit_price` (Tool API 0.7.0, set format 0.3.0). It gives no tool set for a rule on a field that is not there, and a set in an older format is refused, because it could lack such a rule. Rows have no id, so a change sends them all again: a caller who may not write one of their fields may not send rows in a change.
7. **Held back until it can be proven.** For a caller with a narrower scope than the company or with hidden fields: exports, reports, metrics and the platform's lists. Their answers name no record that could be checked.
8. **Agents.** An agent call needs everything its person needs, plus an agent id, a released kill switch, an active grant (the scheduler's own check, `RunGate`: a revoked, expired or unreadable grant denies) and an exact yes of that grant for the tool and the move. No grant source exists, so every agent call is denied today. The chat runtime now reads `approval.agent_required` and proposes such a write to a person.
9. **Switch.** The flag `operate.tool_calls` must be on. It is to be registered in the category `agent_authority`: off by default, two staff members to switch it on.
10. **Audit.** The record holds the roles that were loaded (none, if the check never got that far), what the request claimed as `claimed_role_ids`, the agent id and one closed word for the reason of a denial. That word never reaches the caller.
11. **Shared list.** Whoever may read `item` reads all items, in `get` and `list` and when an item is named in a form (question 1). Changes and exports keep the scope. For a caller whose scope is narrower than the company the answer keeps the selling price, a short list of numbers (VAT rate, reorder level, total stock), and text, choices, dates and yes or no whose name does not speak of a price, a cost or a supplier. Everything else a plan adds to an item stays out: any other number, a link to another record, a file, rows. What stays out is no filter or order either.
12. **One rule for places.** The live feed (#1013, `services/operate/agui/rights.py`) has a second rule: one place per kind, no step from a warehouse up to its branch. It must become this rule, with one record reader for both. The PR that merges second, #1011 or #1013, does it before it merges.
13. **Contract.** Tool API 0.6.0 to 0.7.0, set format 0.2.0 to 0.3.0. While the major is 0 a minor may break (contracts README rule 1), and this one does: a set stored in the older format is refused and has to be generated and signed again. No code stores or loads a set yet, so there is nothing to convert.

## Questions to the founders
Answers so far are Eldon's side only. This record stays Proposed until the partner's yes is recorded with its link.
1. **Who sees items and price lists whole?** Answer: everybody whose role may read them, only `get` and `list`; hidden fields stay hidden, never a buying price or a customer's special price. Built: items only. No mark in a plan tells a buying price list from a selling one, so price lists keep the scope. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Eldon's side: yes (general word); partner: pending.
2. **Who makes a delivery note and a goods receipt?** In the sample trading plan only the warehouse keeper has `create` on both, and the form needs a customer or supplier this role may not see. Answer: the keeper makes them, from an order, and the role table of the sample plan stays as it is. Conditions from the security review: only from an approved, still open order this person may see; only for the keeper's own warehouse; lines and quantities limited by what is still open on the order; a typed customer or supplier is refused, code fills it in from the order. **Built:** the refusal. **Not built:** making one from an order. Until then no role can make one through these tools. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Eldon's side: yes (general word); partner: pending.
3. **Who changes a transfer between two warehouses?** Answer: only somebody responsible for both. Reading is decided with the first pilot; until then it needs both too. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Eldon's side: yes (general word); partner: pending.
4. **Which customers does a branch see?** Customers, suppliers and price lists have no field for a branch, so a role with a branch or warehouse scope sees none of them, and a branch sales manager can make no quote, order or credit note. Answer: one branch field on the customer decides who sees it. Condition from the security review: only an owner or admin may set or change that field, so a sales person with "own records" cannot move a customer to another branch. A customer made by anybody else has no branch until an owner or admin sets it. **Not built:** the field and its lock. Until then such a call is refused. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Eldon's side: yes (general word); partner: pending.
5. Q-584, the code for a failed role store: `permission_denied` stays until the gateway decision.

## Alternatives rejected
- Trust the roles in the session and check once: a removed right would keep working until the token ends (ADR-0060).
- Filter rows outside the scope out of a list here: a wrong count or page would hide a broken filter in the engine port. The whole answer is refused and the fault shows.
- Name the reason of a denial to the caller: it would tell whether a hidden record exists.
- A union of scopes: it opens records that neither role was given (RM-015).

## Consequences
- Port duties (a) and (c) on the OPR-004 row are met. The engine port still owes, atomically with every write to a stored record: the caller's scope and `expected_version`, and for a move its `from` state (duty b).
- Needed before a live call: the role store (SEC-024), a record reader over live data that returns every location field of a record, rows included, the loader of the applied plan, the engine port, the approval store, the agent grant source, the registered flag.
- Each call reads the roles and records two times. That is the price of point 3; a cache would need a new record.
- Until the branch field of question 4 is built, a person with a branch or warehouse scope works only on records that have a place, and on items.
- A role with a hidden or read-only field in the rows of a document can create the document but cannot change its rows later.

## Supersedes
none
