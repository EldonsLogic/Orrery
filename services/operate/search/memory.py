"""Reference search backend (OPR-025): in memory, normalised columns built with `normalise.key` at write time.

It defines the contract a database adapter must meet (the tests in `tests/search/backend_conformance.py` run against
any backend): rows of the query's tenant and source only; for the inbox, only approvals still `pending` and waiting
for `query.user_id`, each with `recipient` set to that user; for an entity, only rows inside at least one of
`query.scopes` (company: all; branch, warehouse, department: the row's location of that type is in `values`;
own_records: the row's owner is the user; assigned_records: the user is an assignee; an empty user id matches no own
or assigned row); a row matches when every term (one of its alternatives) is a prefix of a word (or of a word without
a leading ال) of the normalised columns of `query.fields` only; at most `query.limit` rows, ordered by id. Nothing
sensitive is indexed: a salary, identity, bank or access (credential) field (OPR-026 `field_class`, HR-only words
included) gets no normalised column, and a payroll or identity document (`entity_class`) is refused at write time, so
no query can match them, whatever fields it names. A database adapter stores the same normalised columns with
`NORMALISER_VERSION` and uses parameterised queries only; with the engine's MariaDB the likely form is a FULLTEXT
index on the normalised columns in boolean mode, one group per term with its alternatives (`+(term* bare*)`), minding
its minimum token size (UNVERIFIED until the adapter is built). No adapter ships in this row: Operate has no database connection yet."""
from __future__ import annotations

from dataclasses import dataclass, field

from privacy import policy as PP
from privacy.fields import entity_class, field_class

from . import normalise as N
from .service import INBOX, Found


@dataclass(frozen=True)
class Meta:
    """Where a row sits, for scope checks. Never searched, never returned."""
    owner: str = ""
    assignees: tuple = ()
    locations: dict = field(default_factory=dict)  # scope type -> location id, e.g. {"branch": "riyadh"}


class InMemoryBackend:
    def __init__(self):
        self._rows: dict = {}  # (tenant, source) -> {id: (row, meta, {field: key}, version)}

    def put(self, tenant_id: str, source: str, row: dict, meta: Meta | None = None, recipient: str = ""):
        """Store a record (an entity row) or, with source INBOX, an approval waiting for `recipient`. A payroll or
        identity document is refused (ValueError); sensitive fields are kept on the row but never indexed."""
        if source != INBOX and entity_class(source) is not None:
            raise ValueError("payroll and identity documents are not indexed")
        cols = {k: N.key(v) for k, v in row.items()
                if isinstance(v, str) and field_class(k) not in PP.EXCLUDED_BY_DEFAULT}
        meta = Meta(owner=recipient) if source == INBOX else (meta or Meta())
        self._rows.setdefault((tenant_id, source), {})[row["id"]] = (dict(row), meta, cols, N.NORMALISER_VERSION)

    def _in_scope(self, meta: Meta, q) -> bool:
        if q.source == INBOX:
            return bool(q.user_id) and meta.owner == q.user_id
        for s in q.scopes:
            if s.type == "company" or (s.type == "own_records" and q.user_id and meta.owner == q.user_id) or \
                    (s.type == "assigned_records" and q.user_id and q.user_id in meta.assignees) or \
                    (meta.locations.get(s.type) in s.values):
                return True
        return False

    def find(self, q):
        out = []
        for rid in sorted(self._rows.get((q.tenant_id, q.source), {})):
            row, meta, cols, ver = self._rows[(q.tenant_id, q.source)][rid]
            if ver != N.NORMALISER_VERSION or not self._in_scope(meta, q) or \
                    (q.source == INBOX and row.get("status") != "pending"):
                continue
            if N.matches(q.terms, " ".join(cols.get(f, "") for f in q.fields)):
                out.append(Found(q.tenant_id, dict(row), meta.owner if q.source == INBOX else ""))
            if len(out) >= q.limit:
                break
        return out
