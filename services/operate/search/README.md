# Search across CRM, inbox and records (OPR-025)

Owner: eldon. Status: service and reference backend; no database adapter yet.

`SearchService(tenant_id, tool_defs, backend, audit=None, sources=None).search(principal, query, sources=None, limit=20)`
returns hits for one verified caller (tenant, user and roles from the principal only). A service is built for one
tenant and one applied Blueprint revision: the caller rebuilds it on every apply and never shares it across tenants; a
principal of another tenant is refused. Design and rules are in the module
docstrings: [service.py](service.py) (what may be searched, the OPR-026 field filter, scopes, inbox, fail-closed
paths), [normalise.py](normalise.py) (Arabic normalisation: alef forms, ta marbuta, diacritics, alef maqsura, digits,
optional leading ال) and [memory.py](memory.py) (the backend contract).

- Search is a filtered list: an entity is searched only through its generated `<entity>.list` tool, on that tool's
  string filter fields minus fields hidden from any of the caller's roles and minus salary, identity, bank and access
  (credential) fields; payroll and identity documents are never searched. Rows come back only inside the caller's role
  scope. The caller's roles on a tool must share one scope; differing scopes leave the entity out (RM-015).
  Unreadable hidden-field metadata on a tool the caller holds refuses the whole search.
- The backend port indexes nothing sensitive: salary, identity, bank and access fields get no normalised column and
  payroll or identity documents are refused at write time (`tests/search/backend_conformance.py`).
- The inbox holds only the caller's approvals still pending. It is left out for a caller with a narrower scope than the
  company or from whom the plan hides anything, as the tool calls refuse `approval.list_mine` to them (ADR-0153 item 7):
  a summary is free text and may name a hidden total.
- Every entity row the backend returns goes through `privacy.fields.filter_result` (OPR-026); an inbox row keeps
  only the fixed allow-list of id, summary and status instead. Every row is matched again on the permitted fields, so a backend that matched a hidden column reveals nothing; sensitive fields are dropped again and
  bidi and zero-width controls removed from returned values. No totals; a backend answering more than the limit fails
  the search; limit after the check.
- Results are ordered by whole-word term matches, then id, in the backend before the limit (so an exact match is
  not lost behind prefix-only rows), then by rank, source order and id here.
- One-letter fragments are dropped from a query (`INV-2026-1`, `a@b.com`, `أحمد و سارة` search on their longer
  words); a query with nothing left, only the article, a word over 64 letters or more than 8 words is refused.
- Cost: one backend query per entity the caller holds a list tool for, per search; the caller debounces (no query per
  keystroke).
- The audit event holds counts, never the query text.

Not done in this row (stated, not hidden):
- No database adapter: Operate has no database connection yet, and no plan row covers the adapter yet (the founders
  add one; until then search cannot run against real data). An adapter stores the same normalised columns
  (`normalise.key`, with `NORMALISER_VERSION`), also indexes every form `normalise.words` yields for each stored word
  (the word without a leading ال, or without a leading وال، بال، كال، فال or لل; the query side does not strip them),
  supports `delete`, uses parameterised queries only and must pass `tests/search/backend_conformance.py`. Scope facts,
  inbox recipient/status and returned values must be current at query time: read live in the same query, or index
  written in the record's transaction; an index that can lag re-checks every hit and returns nothing it cannot
  re-check. With the engine's MariaDB the likely form is a FULLTEXT index in boolean mode (one group per term,
  `+(term* bare*)`, as `memory.py` builds it); its minimum token size and Arabic tokenising are UNVERIFIED.
- Not an agent tool: if Sesh is ever given search, it goes through the Tool API allow-list, and its hits through the
  OPR-026 masking and market gate (`privacy/gate.py`).
- Residual: the service re-checks tenant and, for the inbox, the recipient on every row, but cannot see where an
  entity row sits, so row scope is the backend's job (tested by the conformance suite).
- An approval `summary` is text written when the approval was created and names no record that could be checked. An
  approver with a branch or a hidden field finds approvals here again once the approval store makes the summary from what
  that person may see.

Tests: `python3 -m pytest services/operate/tests/search -q`.
