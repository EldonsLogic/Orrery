# ADR-0191: Built-in and automatic engine roles hold nothing outside a reviewed list (amends ADR-0051 item 3)

Status: Proposed
Owner: partner
Approved by: pending (Tier 3: authorisation; a security review by a different model under RULES 42, then Eldon line by line). Written by Claude Opus 5.5.

Plan ID: ERP-008 (slice S4). Amends [ADR-0051](ADR-0051-adapter-role-and-state-namespacing.md) item 3, "Built-in rules kept", without editing it. Carries out [ADR-0039](ADR-0039-role-and-permission-mapping.md) items 1, 15 and 24. Internal document: it names the engine (ADR-0016).

## Context
- ADR-0039 item 15: automatic and built-in roles attached to engine users "hold no permission on any document type except a versioned allowlist kept in the repo, each entry with a reason, read-only unless justified". Item 24: "ADR-0051 item 3 is amended to match" before ERP-008 counts as done. That sentence is the reason for this record.
- ADR-0051 item 3 says built-in roles "keep exactly what they had". Measured on the pinned engine (a throwaway bench, synthetic data):
  - The engine gives every user except Guest and Administrator the roles `All` and `Guest`, plus `Desk User` for a system user. Our shadow users are website users with only `bp-` roles, so each holds `All` and `Guest` too.
  - On a fresh site these roles, with `Website Manager` (named in ADR-0039 item 1), hold 106 rules in force with a right (by type, role, level and owner-only flag): `All` alone holds 25, among them read, write, create and delete on `File` and `ToDo`, rights on `Event`, `Notification Log` and `Tag`, rights on own `Address`, `Contact` and `Communication`, read on `Country`, and a level 1 read on `Sales Invoice` (no field of it sits on level 1 today). Setting up a company in the UAE adds `All` read and export on `UAE VAT Settings` and `UAE VAT Account` (the engine's own regional setup).
  - A website user holding no role of ours read `Country`, `File`, `ToDo`, `Notification Log` and its own `Address` before this change.

## Decision
1. **The roles.** `All`, `Guest`, `Desk User` and `Website Manager` (ADR-0039 item 1). Other built-in roles (Sales User, Auditor and the rest) are not held by any engine user of a company and keep their rules, as ADR-0051 item 3 says.
2. **The list.** `apps/engine/change_engine/change_engine/adapter/builtin_role_allowlist.py`, version 1: entries of type, role, level, rights, reason. It is **empty**: none of our own calls needs a right of these roles. Measured: the document reader (customer statement and payment receipt), the act-as route, the act-as document route and the invoice email bench tests pass on a cleaned bench site; they check the member's own rights or write with the engine's permission check off by design. The outgoing mail bench class was not measured: its set-up fails on the base commit too. Checks on every entry (DENY-45): rights `select` and `read` only, unless the entry carries a written justification; no entry for `All` or `Guest` (the narrower of ADR-0039 items 9 and 15, under item 24); no entry for a compliance record of ADR-0042 (`ZATCA Submission`) or a locked ledger or audit type, for any role. A list that fails its checks refuses the clean-up before any write.
3. **The clean-up.** It takes away every right these roles hold in force on any type that the list does not give. A type with standard rules only gets them copied to custom rules first, with the engine's own copy (every other role keeps its rules); then the extra flags go to 0. Rows are kept, never deleted, so no type falls back to its standard rules. `select` counts as a right. It only ever takes away.
4. **The read-back.** After the writes, before the commit, the whole site is read back the engine's way (a type's custom rules if it has any, else its standard ones). A right off the list, or a rule column the adapter does not know, refuses and rolls back. A second run writes nothing. A standard rule that an engine update adds is found at the next run, not kept. The right columns are the same names the role write uses (the pinned engine's rule table, `select` included; ERP-008 S2). In a role write or disable the clean-up runs inside the same transaction as the role's own rules, before their read-back: a failure anywhere rolls back both, and the cached rules of every type the clean-up wrote, or had begun to write, are cleared too.
5. **Where it runs.** At site readiness (both the new-site path and the path of a site that already holds its state copy), and in every role write and role disable, for the whole site. A site that exists today is cleaned at its next role write or provisioning run. The hourly check (ADR-0039 D-1) is a later slice.

## What a person of a company notices
Nothing in our product. The engine is hidden behind our gateway; a member acts only through our routes, and those use the member's managed roles. The engine's own screens and lists that rested on these rules (to-dos, tags, files, notifications) are not offered to companies.

## Undo
- Taking the code out stops new clean-ups; it gives nothing back by itself.
- To bring rights back: each custom rule that stood before takes its earlier rights again, and each rule the clean-up copied takes the rights of its standard rule (same type, role, level and owner-only flag: a type may hold an owner-only and a plain rule on one level). The bench test does exactly this and gets back the same rules in force. It needs the earlier rights: on a fresh site every customised rule of these roles equals its standard rule except the two UAE rules, which the engine's regional setup writes again. This slice stores no copy of the earlier rights; a site whose rules were changed by hand cannot be put back exactly.
- No automatic undo is built: an undo adds rights and needs human approval (ADR-0039 item 19).

## Open points
- The hash chain, unit records and outbox tables of ADR-0042 have no engine names yet; they join the refused set when named.
- DENY-45 is met for this list's structure only: there is no reviewed baseline grant in the code, no C3/C4 field classification to check against, and the place rule for scoped roles is not checked here.
- The fingerprint and the hourly check (items 9, 17, D-1), and DENY-63, are still open for ERP-008.
- The engine lets every user read its own `User` record whatever its rules (measured); this is not a rule of these roles and stays.
- A company set up in the UAE after the clean-up gives `All` read and export on `UAE VAT Settings` and `UAE VAT Account` again (measured), until the next role write or provisioning run. The hourly check, or a clean-up after company set-up, closes this.

## Alternatives rejected
- Delete the rows: a type's last custom row going makes the engine read its standard rules again, and freed levels could be reused.
- Clean only the types a role write touches: a site keeps every other automatic right until that type is touched.
- A non-empty list for convenience: no call of ours needs one.

## Consequences
- The first clean-up of a site writes about 100 types (about 6 seconds on the bench); later runs only read. The trading-fixture bench class, which writes many roles, passes with it.
- The bench class `test_erp_008_default_deny_real_bench.py` runs in the bench job beside the other role bench classes.

## Supersedes
none (amends ADR-0051 item 3)
