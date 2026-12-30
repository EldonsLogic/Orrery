"""OPR-025: search for a verified caller, with the OPR-026 field filter, scopes, inbox and fail-closed paths."""
import copy
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from search.memory import InMemoryBackend, Meta
from search.service import INBOX, Found, Scope, SearchError, SearchService
from toolapi import generate_tool_api

FIXTURE = Path(__file__).resolve().parents[3] / "blueprint/fixtures/trading-distribution.blueprint.json"
FILTER_FIELDS = ["department", "employee_name", "iqama_number", "bank_account_no", "basic_salary", "private_note",
                 "salary_band"]
ROW = {"type": "object", "properties": {
    "id": {"type": "string"}, "version": {"type": "integer"}, "employee_name": {"type": "string"},
    "department": {"type": "string"}, "basic_salary": {"type": "number"}, "salary_band": {"type": "string"},
    "iqama_number": {"type": "string"}, "bank_account_no": {"type": "string"}, "private_note": {"type": "string"}}}
for _field in ROW["properties"].values():
    _field["x-made-of"] = []  # typed by a person, as a generated tool says
EMPLOYEE_LIST = {
    "name": "employee.list", "kind": "read", "entity": "employee",
    "requires": {"roles": ["hr", "manager", "rep"], "scopes_by_role": {
        "hr": {"type": "company"}, "manager": {"type": "department", "values": ["sales"]}, "rep": {"type": "own_records"}}},
    "input_schema": {"type": "object", "properties": {"filter": {"type": "array", "items": {"type": "object",
                     "properties": {"field": {"type": "string", "enum": FILTER_FIELDS}}}}}},
    "output_schema": {"type": "object", "properties": {"rows": {"type": "array", "items": ROW},
                                                      "next_cursor": {"type": ["string", "null"]}}},
    "field_access": {"hidden_by_role": {"manager": ["department", "private_note"], "hr": ["private_note"],
                                        "rep": ["private_note"]}, "read_only_by_role": {}}}
SLIP_LIST = {**copy.deepcopy(EMPLOYEE_LIST), "name": "salary_slip.list", "entity": "salary_slip"}
INBOX_DEF = {"name": "approval.list_mine", "kind": "read", "entity": None,
             "requires": {"roles": ["hr", "manager"], "scopes_by_role": {"hr": {"type": "company"}, "manager": {"type": "company"}}},
             "output_schema": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object"}}}}}
SARA = {"id": "EMP-7", "version": 1, "employee_name": "سارة أحمد", "department": "Sales", "basic_salary": 18500,
        "salary_band": "Gold", "iqama_number": "2345678901", "bank_account_no": "SA0380000000608010167519",
        "private_note": "CANARY", "undeclared": "CANARY2"}


@dataclass(frozen=True)
class P:
    tenant_id: str = "t1"
    subject: str = "u1"
    role_ids: tuple = ("hr",)


def _backend():
    b = InMemoryBackend()
    b.put("t1", "employee", SARA, Meta(owner="u9", locations={"department": "sales"}))
    b.put("t1", "employee", {**SARA, "id": "EMP-8", "employee_name": "Omar", "department": "Ops"},
          Meta(owner="u1", locations={"department": "ops"}))
    b.put("t1", INBOX, {"id": "APR-1", "summary": "خصم سارة", "status": "pending",
                        "record": {"private_note": "CANARY"}}, recipient="u1")
    b.put("t1", INBOX, {"id": "APR-2", "summary": "خصم سارة", "status": "pending"}, recipient="u2")
    b.put("t2", "employee", {**SARA, "id": "EMP-X"}, Meta())
    return b


class Recording:
    """Wraps a backend and records every query; `lie=True` ignores the fields, terms and scopes and answers every
    stored row of the tenant and source (the inbox: the caller's own approvals), as a broken or hostile backend might."""

    def __init__(self, inner, lie=False):
        self.inner, self.lie, self.queries = inner, lie, []

    def find(self, q):
        self.queries.append(q)
        if not self.lie:
            return self.inner.find(q)
        stored = self.inner._rows.get((q.tenant_id, q.source), {}).values()
        return [Found(q.tenant_id, dict(row), meta.owner if q.source == INBOX else "") for row, meta, _, _ in stored
                if q.source != INBOX or meta.owner == q.user_id][:q.limit]


def _svc(backend=None, defs=(EMPLOYEE_LIST, SLIP_LIST, INBOX_DEF), audit=None, **kw):
    return SearchService("t1", list(defs), backend or _backend(), audit=audit, **kw)


def test_arabic_variants_find_the_record():
    for q in ("ساره", "سارة احمد", "أحمد", "سَارَة", "إحمد"):
        assert [h.id for h in _svc(sources={"hr": ("employee",)}).search(P(), q, sources=["hr"])] == ["EMP-7"], q
    hits = _svc(sources={"hr": ("employee",)}).search(P(), "ساره احمد", sources=["hr"])
    assert [(h.source, h.id) for h in hits] == [("employee", "EMP-7")]
    assert hits[0].matched == ("employee_name",)


def test_only_permitted_fields_are_searched_and_returned():
    rec = Recording(_backend())
    svc = _svc(rec)
    hits = svc.search(P(), "sara Gold sales", limit=5) + svc.search(P(), "ساره")
    fields = rec.queries[0].fields
    assert fields == ("department", "employee_name")  # salary_band, iqama, bank, salary, hidden note left out
    assert all("CANARY" not in json.dumps(h.fields, ensure_ascii=False) for h in hits)
    assert hits and all(set(h.fields) <= {"id", "version", "employee_name", "department", "summary", "status"}
                        for h in hits)  # salary_band is a salary field: never returned


@pytest.mark.parametrize("query", ["CANARY", "2345678901", "SA0380000000608010167519", "Gold", "CANARY2"])
def test_a_backend_matching_hidden_or_excluded_columns_gives_nothing(query):
    rec = Recording(_backend(), lie=True)
    assert _svc(rec).search(P(), query) == []
    assert rec.queries  # the backend was asked and answered rows; the service dropped them


def test_hidden_from_any_caller_role_is_not_searched():
    d = copy.deepcopy(EMPLOYEE_LIST)
    d["requires"]["scopes_by_role"]["manager"] = {"type": "company"}  # one shared scope, so the entity stays in
    rec = Recording(_backend(), lie=True)
    assert _svc(rec, defs=(d,)).search(P(role_ids=("hr", "manager")), "sales") == []  # department hidden from manager
    assert rec.queries[0].fields == ("employee_name",)
    assert [h.id for h in _svc().search(P(), "sales")] == ["EMP-7"]


def test_a_value_that_may_be_made_of_what_another_record_hides_is_not_searched_or_shown():
    """The plan does not say what the department is made of, and hides the amount of a budget from this role."""
    d = copy.deepcopy(EMPLOYEE_LIST)
    d["field_access"]["hidden_by_role"] = {}
    d["output_schema"]["properties"]["rows"]["items"]["properties"]["department"]["x-made-of"] = ["*"]
    other = {"name": "budget.get", "kind": "read", "entity": "budget", "requires": {"roles": ["hr"]},
             "output_schema": {"properties": {"amount": {"type": "number", "x-made-of": []}}},
             "field_access": {"hidden_by_role": {"hr": ["amount"]}, "read_only_by_role": {}, "unread_by_role": {}}}
    rec = Recording(_backend(), lie=True)
    assert _svc(rec, defs=(d, other)).search(P(), "sales") == [] and "department" not in rec.queries[0].fields
    assert all("department" not in h.fields for h in _svc(defs=(d, other)).search(P(), "omar"))
    assert [h.fields["department"] for h in _svc(defs=(d,)).search(P(), "omar")] == ["Ops"]


def test_search_follows_two_links_to_a_hidden_field():
    """The department's name is made of its budget, and the budget of a plan whose amount this role may not see."""
    def get(entity, **props):
        return {"name": f"{entity}.get", "kind": "read", "entity": entity, "requires": {"roles": ["hr"]},
                "field_access": {"hidden_by_role": {}, "read_only_by_role": {}, "unread_by_role": {}},
                "output_schema": {"properties": props}}
    d = copy.deepcopy(EMPLOYEE_LIST)
    d["field_access"]["hidden_by_role"] = {}
    link = {"type": "string", "x-made-of": []}
    d["output_schema"]["properties"]["rows"]["items"]["properties"].update(
        team={**link, "x-entity-ref": "team"}, department={"type": "string", "x-made-of": ["team"]})
    team = get("team", plan={**link, "x-entity-ref": "budget"}, title={"type": "string", "x-made-of": ["plan"]})
    budget = get("budget", amount={"type": "number", "x-made-of": []})
    assert [h.fields["department"] for h in _svc(defs=(d, team, budget)).search(P(), "omar")] == ["Ops"]
    budget["field_access"]["hidden_by_role"] = {"hr": ["amount"]}
    rec = Recording(_backend(), lie=True)
    assert _svc(rec, defs=(d, team, budget)).search(P(), "sales") == [] and "department" not in rec.queries[0].fields
    assert all("department" not in h.fields for h in _svc(defs=(d, team, budget)).search(P(), "omar"))


def test_roles_with_differing_scopes_on_one_tool_leave_the_entity_out():
    rec = Recording(_backend(), lie=True)  # RM-015: a union of differing scopes would fail open
    assert [h.source for h in _svc(rec).search(P(role_ids=("hr", "rep")), "omar")] == []
    assert {q.source for q in rec.queries} == {INBOX}  # employee was never queried
    d = copy.deepcopy(EMPLOYEE_LIST)
    d["requires"]["scopes_by_role"]["hr"] = {"type": "own_records"}
    rec = Recording(_backend())
    assert [h.id for h in _svc(rec, defs=(d,)).search(P(role_ids=("hr", "rep")), "omar")] == ["EMP-8"]
    assert rec.queries[0].scopes == (Scope("own_records"),)  # identical scopes: searched, once
    d["requires"]["scopes_by_role"].update(hr={"type": "department", "values": ["sales", "ops"]},
                                           rep={"type": "department", "values": ["ops", "sales", "ops"]})
    assert [h.id for h in _svc(defs=(d,)).search(P(role_ids=("hr", "rep")), "omar")] == ["EMP-8"]  # same values set
    d["requires"]["scopes_by_role"]["rep"] = {"type": "department", "values": ["ops"]}
    assert _svc(defs=(d,)).search(P(role_ids=("hr", "rep")), "omar") == []  # branch-A plus branch-B: left out


def test_payroll_and_identity_documents_are_never_queried():
    rec = Recording(_backend(), lie=True)
    _svc(rec).search(P(), "ساره")
    assert "salary_slip" not in {q.source for q in rec.queries}


def test_scope_bounds_rows_and_is_passed_from_the_roles():
    rec = Recording(_backend())
    svc = _svc(rec)
    assert [h.id for h in svc.search(P(role_ids=("rep",)), "omar")] == ["EMP-8"]  # own record only
    assert svc.search(P(role_ids=("rep",)), "ساره") == []
    assert [h.id for h in svc.search(P(role_ids=("manager",)), "ساره") if h.source == "employee"] == ["EMP-7"]
    assert rec.queries[-2].scopes == (Scope("department", ("sales",)),)  # [-1] is the manager's inbox query


@pytest.mark.parametrize("bad", [None, {"type": "everything"}, {"type": "branch"}, {"type": "company", "values": ["x"]},
                                 {"type": "branch", "values": []}, {"type": "company", "extra": 1}])
def test_unknown_scope_shape_leaves_the_entity_out(bad):
    d = copy.deepcopy(EMPLOYEE_LIST)
    d["requires"]["scopes_by_role"]["hr"] = bad
    rec = Recording(_backend())
    assert _svc(rec, defs=(d,)).search(P(), "ساره") == [] and rec.queries == []


def test_caller_without_a_list_role_searches_nothing():
    rec = Recording(_backend(), lie=True)
    assert _svc(rec).search(P(role_ids=("driver",)), "ساره") == [] and rec.queries == []



@pytest.mark.parametrize("field_access", [None, {}, {"hidden_by_role": {"hr": ["private_note", 5]}},
                                          {"hidden_by_role": {"hr": "private_note"}}, {"hidden_by_role": []}])
def test_unreadable_hidden_field_metadata_refuses_the_whole_search(field_access):
    d = copy.deepcopy(EMPLOYEE_LIST)
    if field_access is None:
        del d["field_access"]
    else:
        d["field_access"] = field_access
    rec, events = Recording(_backend()), []
    with pytest.raises(SearchError) as e:
        _svc(rec, defs=(d, INBOX_DEF), audit=events.append).search(P(), "ساره")
    assert e.value.reason == "definition_invalid" and rec.queries == []
    assert events == [{"type": "search.refused", "tenant_id": "t1", "user_id": "u1", "reason": "definition_invalid"}]


def test_access_fields_are_never_searched_or_returned():
    d = copy.deepcopy(EMPLOYEE_LIST)
    d["input_schema"]["properties"]["filter"]["items"]["properties"]["field"]["enum"] += ["api_key", "password"]
    d["output_schema"]["properties"]["rows"]["items"]["properties"].update(api_key={"type": "string"},
                                                                          password={"type": "string"})
    b = _backend()
    b.put("t1", "employee", {**SARA, "id": "EMP-9", "api_key": "sk_live_abc", "password": "hunter22"}, Meta())
    rec = Recording(b)
    assert _svc(rec, defs=(d,)).search(P(), "sk_live") == [] and _svc(rec, defs=(d,)).search(P(), "hunter") == []
    assert all(not {"api_key", "password"} & set(q.fields) for q in rec.queries)
    hits = _svc(Recording(b, lie=True), defs=(d,)).search(P(), "ساره")
    assert hits and all(not {"api_key", "password"} & set(h.fields) for h in hits)


def test_the_service_drops_sensitive_fields_even_if_the_filter_lets_them_through(monkeypatch):
    import search.service as svc_mod
    monkeypatch.setattr(svc_mod, "filter_result", lambda tool, roles, result, tools: result)  # a filter that keeps all
    b = _backend()
    b.put("t1", "employee", {**SARA, "id": "EMP-9", "api_key": "sk_live_abc", "password": "hunter22"}, Meta())
    hits = _svc(b, defs=(EMPLOYEE_LIST,)).search(P(), "ساره")
    leaked = {"api_key", "password", "iqama_number", "bank_account_no", "basic_salary", "salary_band"}
    assert hits and all(not leaked & set(h.fields) for h in hits)


def test_controls_are_removed_from_returned_values():
    b = _backend()
    b.put("t1", "employee", {**SARA, "id": "EMP-5", "employee_name": "سارة\u202e evil\u200b"}, Meta())
    hit = next(h for h in _svc(b).search(P(), "ساره evil") if h.id == "EMP-5")
    assert hit.fields["employee_name"] == "سارة evil"


def test_inbox_is_the_callers_own_and_drops_nested_payloads():
    hits = _svc(Recording(_backend(), lie=True)).search(P(), "خصم")
    assert [(h.source, h.id) for h in hits] == [(INBOX, "APR-1")]
    assert hits[0].fields == {"id": "APR-1", "summary": "خصم سارة", "status": "pending"}
    assert _svc().search(P(), "خصم", sources=[]) == []


def test_sources_filter_by_group():
    svc = _svc(sources={"records": ("employee",)})
    assert {h.source for h in svc.search(P(), "ساره")} == {"employee", INBOX}
    assert {h.source for h in svc.search(P(), "ساره", sources=["records"])} == {"employee"}
    assert {h.source for h in svc.search(P(), "ساره", sources=["inbox"])} == {INBOX}
    with pytest.raises(SearchError):
        svc.search(P(), "ساره", sources="records")


def test_tenant_comes_from_the_principal_and_foreign_rows_fail_closed():
    assert "EMP-X" not in {h.id for h in _svc().search(P(), "ساره")}

    class Foreign:
        def find(self, q):
            return [Found("t2", dict(SARA))]
    with pytest.raises(SearchError) as e:  # entity only, so only the tenant check can catch it
        _svc(Foreign(), defs=(EMPLOYEE_LIST,)).search(P(), "ساره")
    assert e.value.reason == "backend_failed"

    class ForeignInbox:
        def find(self, q):
            return [Found("t2", {"id": "APR-9", "summary": "ساره", "status": "pending"}, q.user_id)]
    with pytest.raises(SearchError) as e:  # right recipient, wrong tenant
        _svc(ForeignInbox(), defs=(INBOX_DEF,)).search(P(), "ساره")
    assert e.value.reason == "backend_failed"


@pytest.mark.parametrize("answer", [RuntimeError("db down"), [{"id": "x"}], [Found("t1", "not a row")]])
def test_backend_faults_fail_closed(answer):
    class Bad:
        def find(self, q):
            if isinstance(answer, Exception):
                raise answer
            return answer
    with pytest.raises(SearchError) as e:
        _svc(Bad()).search(P(), "ساره")
    assert e.value.reason == "backend_failed"


@pytest.mark.parametrize("query,limit", [("", 5), ("a", 5), ("x" * 201, 5), ("ساره", 0), ("ساره", 51),
                                         ("ساره", True), (None, 5), ("ال", 5), ("أل", 5), ("الال", 5)])
def test_invalid_queries_are_refused(query, limit):
    with pytest.raises(SearchError) as e:
        _svc().search(P(), query, limit=limit)
    assert e.value.reason == "query_invalid"


@pytest.mark.parametrize("principal", [P(tenant_id=""), P(subject=""), P(role_ids=["hr"]), P(role_ids=("",)),
                                       P(role_ids=()), P(role_ids=("hr", "")), object()])
def test_invalid_callers_are_refused(principal):
    with pytest.raises(SearchError) as e:
        _svc().search(principal, "ساره")
    assert e.value.reason == "caller_invalid"


def test_limit_after_check_no_totals_and_audit_without_query_text():
    events = []
    b = _backend()
    for i in range(10):
        b.put("t1", "employee", {**SARA, "id": f"EMP-{20 + i}"}, Meta())
    hits = _svc(b, audit=events.append).search(P(), "ساره", limit=3)
    assert len(hits) == 3 and isinstance(hits, list)
    assert events == [{"type": "search.run", "tenant_id": "t1", "user_id": "u1", "sources": ["employee", INBOX],
                       "terms": 1, "query_chars": 4, "hits": 3}]
    assert "ساره" not in json.dumps(events, ensure_ascii=False)


def test_ranking_prefers_whole_words_then_source_then_id():
    b = _backend()
    b.put("t1", "employee", {**SARA, "id": "EMP-1", "employee_name": "سارتون"}, Meta())
    hits = _svc(b).search(P(), "سار")
    assert [h.id for h in hits] == ["EMP-1", "EMP-7", "APR-1"] and all(h.rank == 0 for h in hits)
    hits = _svc(b).search(P(), "ساره")
    assert [h.id for h in hits] == ["EMP-7", "APR-1"]


def test_generated_tool_definitions_from_the_blueprint():
    defs = generate_tool_api(json.loads(FIXTURE.read_text())).tools
    b = InMemoryBackend()
    b.put("t1", "customer", {"id": "C1", "version": 1, "customer_name": "مؤسسة النور", "city": "جدة",
                             "credit_limit": {"amount": "5", "currency": "SAR"}}, Meta(owner="u1"))
    rec = Recording(b)
    hits = SearchService("t1", defs, rec).search(P(role_ids=("sales_rep",)), "النور جده")
    assert [h.id for h in hits] == ["C1"] and "credit_limit" not in hits[0].fields
    q = next(q for q in rec.queries if q.source == "customer")
    assert q.scopes == (Scope("own_records"),) and "credit_limit" not in q.fields


def test_every_role_of_the_blueprint_fixture_can_search():
    bp = json.loads(FIXTURE.read_text())
    defs = generate_tool_api(bp).tools
    roles = sorted({r["id"] for r in bp["roles"]})
    assert roles
    for role in roles:  # generated definitions are readable: no role is refused as definition_invalid
        assert isinstance(SearchService("t1", defs, InMemoryBackend()).search(P(role_ids=(role,)), "النور"), list), role


def test_an_entity_named_inbox_is_not_searched_as_the_inbox():
    d = copy.deepcopy(EMPLOYEE_LIST)
    d.update(name="inbox.list", entity="inbox")
    b = _backend()
    b.put("t1", "inbox", {**SARA, "id": "X-1", "summary": "ساره"}, recipient="u1")
    rec = Recording(b)
    assert _svc(rec, defs=(d,)).search(P(), "ساره") == [] and rec.queries == []


@pytest.mark.parametrize("sources", [5, None.__class__, {"records": 1}.items(), b"records"])
def test_a_malformed_sources_filter_is_refused_and_audited(sources):
    events = []
    with pytest.raises(SearchError) as e:
        _svc(audit=events.append, sources={"records": ("employee",)}).search(P(), "ساره", sources=sources)
    assert e.value.reason == "query_invalid"
    assert events == [{"type": "search.refused", "tenant_id": "t1", "user_id": "u1", "reason": "query_invalid"}]


def test_a_backend_answering_more_than_the_limit_fails_closed():
    class Flood:
        def find(self, q):
            i = 0
            while True:  # unbounded: the service reads at most limit + 1
                i += 1
                yield Found("t1", {**SARA, "id": f"EMP-{i}"})
    with pytest.raises(SearchError) as e:
        _svc(Flood(), defs=(EMPLOYEE_LIST,)).search(P(), "ساره", limit=3)
    assert e.value.reason == "backend_failed"


def test_decided_approvals_are_dropped_and_only_a_read_tool_with_no_entity_is_the_inbox():
    class Decided:
        def find(self, q):
            return [Found("t1", {"id": f"APR-{s}", "summary": "ساره", "status": s}, q.user_id)
                    for s in ("approved", "rejected", "pending")]
    assert [h.id for h in _svc(Decided(), defs=(INBOX_DEF,)).search(P(), "ساره")] == ["APR-pending"]
    write = {**INBOX_DEF, "kind": "write"}
    no_entity_key = {k: v for k, v in INBOX_DEF.items() if k != "entity"}
    for d in (write, no_entity_key):
        rec = Recording(_backend())
        assert _svc(rec, defs=(d,)).search(P(), "خصم") == [] and rec.queries == []


def test_an_approval_for_another_user_fails_closed():
    class Wrong:
        def find(self, q):
            return [Found("t1", {"id": "APR-2", "summary": "ساره", "status": "pending"}, "u2")] \
                if q.source == INBOX else []
    with pytest.raises(SearchError) as e:
        _svc(Wrong()).search(P(), "ساره")
    assert e.value.reason == "backend_failed"


def test_refused_searches_are_audited_without_the_query():
    events = []
    with pytest.raises(SearchError):
        _svc(audit=events.append).search(P(), "a")
    assert events == [{"type": "search.refused", "tenant_id": "t1", "user_id": "u1", "reason": "query_invalid"}]


def test_a_refusal_for_a_caller_without_a_user_id_is_audited_with_none():
    events = []
    with pytest.raises(SearchError):
        _svc(audit=events.append).search(P(subject=""), "ساره")
    assert events[0]["user_id"] is None and "ساره" not in str(events)


def test_a_principal_of_another_tenant_is_refused_before_the_backend():
    events, rec = [], Recording(_backend(), lie=True)
    with pytest.raises(SearchError) as e:
        _svc(rec, audit=events.append).search(P(tenant_id="t2"), "ساره")
    assert e.value.reason == "caller_invalid" and rec.queries == []
    assert events == [{"type": "search.refused", "tenant_id": "t2", "user_id": "u1", "reason": "caller_invalid"}]


@pytest.mark.parametrize("tenant", [None, "", 5])
def test_the_service_is_built_for_one_named_tenant(tenant):
    with pytest.raises(ValueError):
        SearchService(tenant, [EMPLOYEE_LIST], InMemoryBackend())


def test_duplicate_tool_names_are_refused_and_definitions_are_frozen_at_construction():
    with pytest.raises(SearchError) as e:
        SearchService("t1", [EMPLOYEE_LIST, copy.deepcopy(EMPLOYEE_LIST)], InMemoryBackend())
    assert e.value.reason == "definition_invalid"
    d = copy.deepcopy(EMPLOYEE_LIST)
    svc = SearchService("t1", [d], _backend())
    d["field_access"]["hidden_by_role"]["hr"] = []  # a later change to the caller's dicts is not seen
    assert "private_note" not in svc.search(P(), "ساره")[0].fields
