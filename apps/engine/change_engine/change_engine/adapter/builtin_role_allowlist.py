"""ERP-008 S4 (ADR-0039 items 1, 9, 15 and 24; ADR-0191): the reviewed list of what built-in and automatic engine roles
may still hold. Everything else they hold on any document type is taken away (`FrappeRuntimeBackend._strip_automatic_roles`).

Each entry: (document type, role, level, rights, reason). Rights are read-only (`select`, `read`) unless the entry carries
a `justification`; a reviewer of a different model or a founder reviews every change to this file. The list is empty:
on the pinned engine no call of ours needs a right of these roles (measured on a bench, ADR-0191). No entry may name a
compliance table (ADR-0042) or a locked ledger or audit type, for any role; `All` and `Guest` take no entry at all
(DENY-45, the narrower rule of ADR-0039 items 9 and 15 under item 24).
"""
from __future__ import annotations

from typing import Any, NamedTuple

from change_engine.guarded_apply.safety_guardrails import is_locked_doctype

VERSION = 1
# ADR-0039 item 1: the automatic roles the engine attaches to users (All, Guest; Desk User for a system user) and the
# built-in role item 1 names. Administrator is not here: it is never held by an engine user of a company and the engine
# lets it pass every rule check anyway.
AUTOMATIC_ROLES = ("All", "Desk User", "Guest", "Website Manager")
READ_ONLY_RIGHTS = frozenset({"select", "read"})
# ADR-0042 records named so far (`ZATCA Submission`). The hash chain, the unit records and the outbox have no engine
# names yet (ADR-0191 open point); once named they join this set.
COMPLIANCE_DOCTYPES = frozenset({"ZATCA Submission"})


class Entry(NamedTuple):
    doctype: str
    role: str
    permlevel: int
    rights: frozenset
    reason: str
    justification: str = ""


ALLOWLIST: tuple[Entry, ...] = ()


def is_compliance_doctype(doctype: Any) -> bool:
    return is_locked_doctype(doctype, COMPLIANCE_DOCTYPES)


def entry_refusals(entries: Any, rights_known: frozenset) -> list[str]:
    """DENY-45: why each entry cannot stand (empty when all can). `rights_known` are the engine's flag columns."""
    out: list[str] = []
    seen: set[tuple[str, str, int]] = set()
    for i, e in enumerate(entries):
        if not isinstance(e, Entry):
            out.append(f"{i}: not an entry")
            continue
        key = (e.doctype, e.role, e.permlevel)
        if not isinstance(e.doctype, str) or not e.doctype.strip():
            out.append(f"{i}: no document type")
        elif is_compliance_doctype(e.doctype):
            out.append(f"{i}: a compliance, ledger or audit type")
        if e.role not in AUTOMATIC_ROLES:
            out.append(f"{i}: not a built-in or automatic role")
        elif e.role in ("All", "Guest"):
            out.append(f"{i}: All and Guest take no entry")
        if type(e.permlevel) is not int or not 0 <= e.permlevel <= 9:
            out.append(f"{i}: level outside 0 to 9")
        if not isinstance(e.rights, frozenset) or not e.rights or not e.rights <= rights_known:
            out.append(f"{i}: rights unknown or empty")
        elif not e.rights <= READ_ONLY_RIGHTS and not (isinstance(e.justification, str) and e.justification.strip()):
            out.append(f"{i}: more than read without a justification")
        if not isinstance(e.reason, str) or not e.reason.strip():
            out.append(f"{i}: no reason")
        if key in seen:
            out.append(f"{i}: twice")
        seen.add(key)
    return out


def allowed_rights(entries: Any, doctype: str, role: str, permlevel: int) -> frozenset:
    for e in entries:
        if (e.doctype, e.role, e.permlevel) == (doctype, role, permlevel):
            return e.rights
    return frozenset()
