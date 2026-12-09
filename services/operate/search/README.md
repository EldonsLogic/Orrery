# Search across CRM, inbox and records (OPR-025)

Owner: eldon. Status: service and reference backend; no database adapter yet.

`SearchService(tool_defs, backend, audit=None, sources=None).search(principal, query, sources=None, limit=20)` returns
hits for one verified caller (tenant, user and roles from the principal only). Design and rules are in the module
docstrings: [service.py](service.py) (what may be searched, the OPR-026 field filter, scopes, inbox, fail-closed
paths), [normalise.py](normalise.py) (Arabic normalisation: alef forms, ta marbuta, diacritics, alef maqsura, digits,
optional leading ال) and [memory.py](memory.py) (the backend contract).

- Search is a filtered list: an entity is searched only through its generated `<entity>.list` tool, on that tool's
  string filter fields minus fields hidden from any of the caller's roles and minus salary, identity, bank and access
  (credential) fields; payroll and identity documents are never searched. Rows come back only inside the caller's role
  scopes. Unreadable hidden-field metadata on a tool the caller holds refuses the whole search.
- The backend port indexes nothing sensitive: salary, identity, bank and access fields get no normalised column and
  payroll or identity documents are refused at write time (`tests/search/backend_conformance.py`).
- The inbox holds only the caller's approvals still pending.
- Every row the backend returns goes through `privacy.fields.filter_result` (OPR-026) and is matched again on the
  permitted fields, so a backend that matched a hidden column reveals nothing; sensitive fields are dropped again and
  bidi and zero-width controls removed from returned values. No totals; a backend answering more than the limit fails
  the search; limit after the check.
- The audit event holds counts, never the query text.

Not done in this row (stated, not hidden):
- No database adapter: Operate has no database connection yet. An adapter stores the same normalised columns
  (`normalise.key`, with `NORMALISER_VERSION`), uses parameterised queries only and must pass
  `tests/search/backend_conformance.py`. With the engine's MariaDB the likely form is a FULLTEXT index in boolean mode
  (one group per term, `+(term* bare*)`, as `memory.py` builds it); its minimum token size and Arabic tokenising are UNVERIFIED.
- Not an agent tool: if Sesh is ever given search, it goes through the Tool API allow-list, and its hits through the
  OPR-026 masking and market gate (`privacy/gate.py`).
- Residual: the service re-checks tenant and, for the inbox, the recipient on every row, but cannot see where an
  entity row sits, so row scope is the backend's job (tested by the conformance suite).
- Residual: an approval `summary` is text written when the approval was created; if it quotes a field hidden from the
  approver, search returns it as the inbox already shows it.

Tests: `python3 -m pytest services/operate/tests/search -q`.
