"""Search in the names of the practice company, as one role of the approved plan (WEB-062, slice E2). The product's own search service
(OPR-025) decides what a role may find: it reads the rights, the hidden fields and the sensitive fields from the plan's tool list.
The words are used for this one search. They are not kept, not logged and not sent back, and no error names them."""
from __future__ import annotations

import copy
import sys
from types import SimpleNamespace

from .. import _paths as P
from . import approved_plan, closed
from .build import STAND_IN, PracticeError, checked_output, make_tools
from .tool_list import company_name

if str(P.REPO / "services" / "operate") not in sys.path:   # as apphost.py does: the search service imports its neighbours from there
    sys.path.append(str(P.REPO / "services" / "operate"))
from search import normalise  # noqa: E402
from search.memory import InMemoryBackend  # noqa: E402
from search.service import SearchError, SearchService  # noqa: E402

ROLES = {"owner": "owner", "accountant": "accountant", "purchasing": "purchasing_officer"}   # the page's word -> the plan's role
KINDS = ("customer", "supplier", "item")
SHORTEST, LONGEST, MOST = 2, 60, 20
SPACE = "practice"   # one search space for one request; nothing outlives it
REFUSED = {
    "role": {"en": "Search can't be shown for this role. Choose a role from the list.", "ar": "لا يمكن عرض البحث لهذا الدور. اختر دورًا من القائمة."},
    "text": {"en": f"Type part of a name, {SHORTEST} to {LONGEST} characters long, with letters or digits.",
             "ar": f"اكتب جزءًا من اسم، من {SHORTEST} إلى {LONGEST} حرفًا، بحروف أو أرقام."},
}


class SearchRefused(PracticeError):
    """A role or a text that can't be searched with. `where` says which; the message says what to do."""

    def __init__(self, where: str):
        super().__init__("PRACTICE-SEARCH", where)

    def body(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": dict(REFUSED[self.where])}}


def _row(entity: dict, record: dict) -> dict:
    """The name of a record, both languages as one text. Nothing else of the record is searched."""
    name = record.get(f"{entity['id']}_name")
    return {"id": record["id"], **({f"{entity['id']}_name": f"{name['en']} {name['ar']}"} if name else {})}


def _names_only(tools: list) -> list:
    """The plan's tools, with each list tool of these types searching the name alone. The rights stay the tool's own."""
    tools = copy.deepcopy(tools)
    for tool in tools:
        kind = tool["name"].removesuffix(".list")
        if kind in KINDS and tool["name"] != kind:
            field = tool["input_schema"]["properties"]["filter"]["items"]["properties"]["field"]
            field["enum"] = [f for f in field["enum"] if f == f"{kind}_name"]
    return tools


def find(blueprint: dict, records: dict, *, role: str, text: str, approved_digest: str) -> dict:
    """`records` is what `company_records` gave for this plan. Raises PracticeError."""
    plan, _ = approved_plan(blueprint, approved_digest)
    with closed():   # records of a wrong shape leave as a plain refusal
        return _search(plan, records, role, text, approved_digest)


def _search(plan: dict, records: dict, role: str, text: str, approved_digest: str) -> dict:
    if records.get("planDigest") != approved_digest:
        raise PracticeError("PRACTICE-PLAN", "records: of another plan")
    if records.get("standIn") is not True or records.get("realSystemBuilt") is not False:   # made-up data only: the visitor picks the role
        raise PracticeError("PRACTICE-PLAN", "records: not a stand-in")
    labels = {r["id"]: r["labels"] for r in plan["roles"]}
    offered = {word: labels[i] for word, i in ROLES.items() if i in labels}
    if not isinstance(role, str) or role not in offered:
        raise SearchRefused("role")
    if not isinstance(text, str) or not SHORTEST <= len(text.strip()) <= LONGEST:
        raise SearchRefused("text")
    entities = {e["id"]: e for e in plan["entities"] if e["id"] in KINDS}
    backend, seen = InMemoryBackend(), []
    for kind, entity in entities.items():
        for record in records["rows"].get(kind, []):
            backend.put(SPACE, kind, _row(entity, record))
    service = SearchService(SPACE, _names_only(make_tools(plan)["tools"]), backend, audit=seen.append, sources={"names": tuple(entities)})
    try:
        hits = service.search(SimpleNamespace(tenant_id=SPACE, subject=SPACE, role_ids=(ROLES[role],)), text.strip(), ["names"], MOST)
    except SearchError as exc:
        raise SearchRefused("text") if exc.reason == "query_invalid" else PracticeError("PRACTICE-PLAN", f"search: {exc.reason}") from None
    named = {(kind, r["id"]): r[f"{kind}_name"] for kind in entities for r in records["rows"].get(kind, [])}
    fields = {(kind, f["id"]): f["labels"] for kind, e in entities.items() for f in e["fields"]}
    return checked_output({
        **STAND_IN, "company": company_name(plan), "role": role, "roles": [{"role": w, "label": label} for w, label in offered.items()],
        "sees": [entities[kind]["pluralLabels"] for kind in seen[0]["sources"]],
        "hits": [{"kind": h.source, "type": entities[h.source]["labels"], "id": h.id, "name": normalise.clean(named[h.source, h.id]),
                  "matched": [fields[h.source, m] for m in h.matched]} for h in hits if f"{h.source}_name" in h.fields]})
