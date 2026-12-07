"""Contract tests every search backend must pass (OPR-025). Call `run_all(factory)`, where `factory()` returns a new
empty backend with the `put(tenant_id, source, row, meta=None, recipient="")` loading method of memory.py."""
from search.memory import Meta
from search.normalise import terms
from search.service import INBOX, Found, Query, Scope

COMPANY = (Scope("company"),)


def _q(source="customer", fields=("customer_name",), scopes=COMPANY, text="احمد", tenant="t1", user="u1", limit=10):
    return Query(tenant, user, source, fields, scopes, terms(text), limit)


def _ids(found):
    assert all(isinstance(f, Found) for f in found)
    return [f.row["id"] for f in found]


def tenant_and_source_isolation(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "أحمد"})
    b.put("t2", "customer", {"id": "C2", "customer_name": "أحمد"})
    b.put("t1", "supplier", {"id": "S1", "customer_name": "أحمد"})
    assert _ids(b.find(_q())) == ["C1"] and all(f.tenant_id == "t1" for f in b.find(_q()))


def only_query_fields_match(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "Noor", "note": "احمد"})
    assert _ids(b.find(_q())) == []
    assert _ids(b.find(_q(fields=("customer_name", "note")))) == ["C1"]


def arabic_variants_and_prefix(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "شركة أَحْمَد للتجارة"})
    for text in ("احمد", "إحمد", "شركه", "الشركة", "اح"):
        assert _ids(b.find(_q(text=text))) == ["C1"], text
    assert _ids(b.find(_q(text="تجار"))) == []


def scopes(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "احمد"}, Meta(owner="u1"))
    b.put("t1", "customer", {"id": "C2", "customer_name": "احمد"}, Meta(owner="u2", assignees=("u1",)))
    b.put("t1", "customer", {"id": "C3", "customer_name": "احمد"}, Meta(locations={"branch": "jeddah"}))
    assert _ids(b.find(_q(scopes=(Scope("own_records"),)))) == ["C1"]
    assert _ids(b.find(_q(scopes=(Scope("assigned_records"),)))) == ["C2"]
    assert _ids(b.find(_q(scopes=(Scope("branch", ("jeddah",)),)))) == ["C3"]
    assert _ids(b.find(_q(scopes=(Scope("branch", ("riyadh",)),)))) == []
    assert _ids(b.find(_q(scopes=(Scope("own_records"), Scope("branch", ("jeddah",)))))) == ["C1", "C3"]
    assert _ids(b.find(_q(scopes=()))) == []  # no scope: nothing
    assert _ids(b.find(_q())) == ["C1", "C2", "C3"]


def inbox_is_keyed_on_user(factory):
    b = factory()
    b.put("t1", INBOX, {"id": "A1", "summary": "خصم احمد", "status": "pending"}, recipient="u1")
    b.put("t1", INBOX, {"id": "A2", "summary": "خصم احمد", "status": "pending"}, recipient="u2")
    assert _ids(b.find(_q(source=INBOX, fields=("summary",), scopes=()))) == ["A1"]
    assert _ids(b.find(_q(source=INBOX, fields=("summary",), scopes=(), user=""))) == []


def limit(factory):
    b = factory()
    for i in range(5):
        b.put("t1", "customer", {"id": f"C{i}", "customer_name": "احمد"})
    assert len(b.find(_q(limit=2))) == 2


CASES = (tenant_and_source_isolation, only_query_fields_match, arabic_variants_and_prefix, scopes,
         inbox_is_keyed_on_user, limit)
