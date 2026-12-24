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
5. **Records.** The caller's record, and every record named in a field of a write, must be a record of the tenant inside the caller's scope. A missing record, another tenant's and one outside the scope get the same `not_found`. A place counts as the nearest branch, warehouse or department at or above it. A record at several places needs all of them inside the scope. A new or changed record stays inside the scope.
6. **Fields.** An argument for a hidden or read-only field denies. Results keep only fields of the tool's output schema that no role of the caller hides.
7. **Held back until it can be proven.** For a caller with a narrower scope than the company or with hidden fields: exports, reports, metrics and the platform's lists. Their answers name no record that could be checked.
8. **Agents.** An agent call needs everything its person needs, plus an agent id, a released kill switch, and an exact yes from the agent's own grant. No grant source exists, so every agent call is denied today. The chat runtime now reads `approval.agent_required` and proposes such a write to a person.
9. **Switch.** The flag `operate.tool_calls` must be on. It is to be registered in the category `agent_authority`: off by default, two staff members to switch it on.
10. **Audit.** The record holds the loaded roles, the agent id and one closed word for the reason of a denial. That word never reaches the caller.

## Open for the founders
The code refuses until these are answered. They are recorded in the PR.
1. Which lists does everyone who may read them see whole (items, price lists)? Built: none (`shared` is empty). Recommended: `item` and `price_list`, read-only, as reviewed platform data; customers stay scoped.
2. May a warehouse keeper write a delivery note or a goods receipt by hand? The sample trading plan allows it, but the form needs a customer or supplier that the role may not see. Built: refused. Recommended: keep it refused; the note comes from the order, whose moves `deliver` and `receive_po` name no customer or supplier.
3. Who may work on a transfer between two warehouses? Built: only a person whose scope covers both. Recommended: keep it for writes; decide on reading with the first pilot.
4. Q-584, the code for a failed role store: `permission_denied` stays until the gateway decision.

## Alternatives rejected
- Trust the roles in the session and check once: a removed right would keep working until the token ends (ADR-0060).
- Filter rows outside the scope out of a list here: a wrong count or page would hide a broken filter in the engine port. The whole answer is refused and the fault shows.
- Name the reason of a denial to the caller: it would tell whether a hidden record exists.
- A union of scopes: it opens records that neither role was given (RM-015).

## Consequences
- Port duties (a) and (c) on the OPR-004 row are met. Duty (b), the state check in the engine port, stays.
- Needed before a live call: the role store (SEC-024), a record reader over live data, the engine port, the approval store, the agent grant source.
- Each call reads the roles and records two times. That is the price of point 3; a cache would need a new record.
- With question 1 open, a sales person with the scope `own_records` cannot name an item they did not create.

## Supersedes
none
