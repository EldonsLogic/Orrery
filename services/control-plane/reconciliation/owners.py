"""Record-owner table as data (ADR-0076 item 7, PLT-038): each fact of docs/architecture/record-ownership.md
section 2 with its one writer and the reconciliation jobs that check its copies. The doc is the source; a test
keeps the ids and jobs here equal to it. A fact with no row has no writer and may not be written."""
from __future__ import annotations

import re

UNASSIGNED = "unassigned"  # a row whose writer is not chosen yet: nobody may write it

# fact id -> (writer, reconciliation jobs that check it)
FACTS: dict[str, tuple[str, frozenset[str]]] = {k: (w, frozenset(j)) for k, (w, j) in {
    "E1": ("engine", ()), "E2": ("engine", ("R-MAP",)), "E3": ("engine", ("R-CAT",)),
    "E4": ("engine", ("R-STOCK",)), "E4a": ("engine", ("R-STOCK",)),
    "E5": ("engine", ("R-EINV", "R-PAY", "R-POS")), "E6": ("engine", ("R-PAY", "R-BANK")),
    "E7": ("engine", ()), "E8": ("engine", ("R-STOCK",)),
    "P1": ("payment_gateway", ("R-PAY",)), "P2": ("payment_gateway", ("R-PAY",)),
    "P2a": ("payment_gateway", ("R-PAY",)), "P3": ("payment_gateway", ("R-PAY", "R-BANK")),
    "P4": ("payment_gateway", ("R-PAY",)), "P5": ("courier", ("R-SHIP",)),
    "P6": ("messaging_provider", ("R-MSG",)), "P7": ("pos_vendor", ("R-POS",)), "P8": ("bank", ("R-BANK",)),
    "P9": ("wps_channel", ("R-WPS",)),
    "A1": ("tax_authority", ("R-EINV",)), "A2": ("tax_authority", ()),
    "S1": ("seshna.consent", ()), "S2": ("seshna.approvals", ()), "S3": ("seshna.operate", ("R-WF",)),
    "S4": ("seshna.mappings", ("R-MAP",)), "S5": ("seshna.submission_service", ()),
    "S6": ("seshna.storefront", ("R-STOCK",)), "S6b": ("seshna.storefront_read_model", ("R-STOCK", "R-SHIP")),
    "S7": ("change_engine.guarded_apply", ("ERP-029",)), "S8": ("event_store", ("R-OUTBOX",)),
    "H1": (UNASSIGNED, ()),  # no production writer chosen until ADR-0076 item 8's conditions hold
    "H2": ("seshna.payroll", ("R-WPS", "R-POST")), "H3": ("seshna.tax", ()),
}.items()}

JOBS = frozenset({"R-PAY", "R-BANK", "R-EINV", "R-POS", "R-SHIP", "R-MSG", "R-WPS", "R-STOCK", "R-CAT", "R-MAP",
                  "R-WF", "R-POST", "R-OUTBOX", "ERP-029"})


# A person who acts is named by the id identity gives them, in alerts, journals and the audit log: never by a name, an
# address or free text.
_PERSON = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


def person_ok(person_id: object) -> bool:
    return isinstance(person_id, str) and bool(_PERSON.fullmatch(person_id))


class NotOwner(Exception):
    """A system tried to write a fact it does not own, or a fact with no row."""


def writer_of(fact_id: str) -> str:
    row = FACTS.get(fact_id)
    if row is None:
        raise NotOwner(f"fact {fact_id!r} has no row, so no writer")
    return row[0]


def check_write(fact_id: str, system: str) -> None:
    """Guard for every write: only the fact's one writer passes. A reader that finds its copy differs raises a
    reconciliation item instead (section 2)."""
    writer = writer_of(fact_id)
    if writer == UNASSIGNED or writer != system:
        raise NotOwner(f"{system!r} may not write {fact_id!r}")


def validate_table() -> list[str]:
    """Problems in the table; empty when sound. Each fact has exactly one non-empty writer by construction."""
    problems = [f"{f}: empty writer" for f, (w, _) in FACTS.items() if not w]
    problems += [f"{f}: unknown job {j}" for f, (_, js) in FACTS.items() for j in sorted(js - JOBS)]
    return problems
