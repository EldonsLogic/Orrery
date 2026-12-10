"""Contract tests every search backend must pass (OPR-025). Run each of `CASES` with `factory`, where `factory()`
returns a new empty backend with the `put(tenant_id, source, row, meta=None, recipient="")` and
`delete(tenant_id, source, id)` methods of memory.py. The re-put and delete cases prove the port can express a change;
that a real adapter stays in step with the record is the contract rule in memory.py, not something a test can show."""
import pytest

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
    for text in ("تجار", "التجارة"):  # stored side: للتجارة also counts without its prefixed article
        assert _ids(b.find(_q(text=text))) == ["C1"], text
    for text in ("جارة", "ركة", "حمد"):
        assert _ids(b.find(_q(text=text))) == [], text  # prefix of a word, not any substring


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
    b.put("t1", "customer", {"id": "C4", "customer_name": "احمد"}, Meta(assignees=("",)))  # owner "" too
    assert _ids(b.find(_q(scopes=(Scope("own_records"), Scope("assigned_records")), user=""))) == []


def inbox_is_keyed_on_user(factory):
    b = factory()
    b.put("t1", INBOX, {"id": "A1", "summary": "خصم احمد", "status": "pending"}, recipient="u1")
    b.put("t1", INBOX, {"id": "A2", "summary": "خصم احمد", "status": "pending"}, recipient="u2")
    assert _ids(b.find(_q(source=INBOX, fields=("summary",), scopes=()))) == ["A1"]
    assert _ids(b.find(_q(source=INBOX, fields=("summary",), scopes=(), user=""))) == []
    for status in ("approved", "rejected"):
        b.put("t1", INBOX, {"id": f"A-{status}", "summary": "خصم احمد", "status": status}, recipient="u1")
    assert _ids(b.find(_q(source=INBOX, fields=("summary",), scopes=()))) == ["A1"]  # decided ones: not waiting


def limit(factory):
    b = factory()
    for i in range(5):
        b.put("t1", "customer", {"id": f"C{i}", "customer_name": "احمد"})
    assert len(b.find(_q(limit=2))) == 2


def sensitive_fields_and_documents_are_never_indexed(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "Noor", "api_key": "احمد", "password": "احمد",
                             "iqama_number": "احمد", "bank_account_no": "احمد", "basic_salary": "احمد"})
    for f in ("api_key", "password", "iqama_number", "bank_account_no", "basic_salary"):
        assert _ids(b.find(_q(fields=(f,)))) == [], f  # even a query that names the field finds nothing
    for source in ("salary_slip", "payroll_entry"):
        with pytest.raises(ValueError):
            b.put("t1", source, {"id": "S1", "employee_name": "احمد"})


def article_terms_keep_the_original(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "إلغاء الطلب"})
    for text in ("إلغاء", "الغاء", "الطلب", "طلب"):
        assert _ids(b.find(_q(text=text))) == ["C1"], text


def reassigned_rows_move_scope(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "احمد"}, Meta(owner="u1", locations={"branch": "jeddah"}))
    b.put("t1", "customer", {"id": "C1", "customer_name": "احمد"}, Meta(owner="u2", assignees=("u3",),
                                                                        locations={"branch": "riyadh"}))
    for old in (Scope("own_records"), Scope("branch", ("jeddah",))):
        assert _ids(b.find(_q(scopes=(old,)))) == [], old  # the old scope finds nothing
    assert _ids(b.find(_q(scopes=(Scope("own_records"),), user="u2"))) == ["C1"]
    assert _ids(b.find(_q(scopes=(Scope("assigned_records"),), user="u3"))) == ["C1"]
    assert _ids(b.find(_q(scopes=(Scope("branch", ("riyadh",)),)))) == ["C1"]
    b.put("t1", "customer", {"id": "C1", "customer_name": "Noor"}, Meta(owner="u2"))
    assert _ids(b.find(_q(scopes=(Scope("own_records"),), user="u2"))) == []  # returned values are the current ones
    assert [f.row["customer_name"] for f in b.find(_q(scopes=(Scope("own_records"),), user="u2", text="noor"))] == \
        ["Noor"]


def deleted_rows_are_never_found(factory):
    b = factory()
    b.put("t1", "customer", {"id": "C1", "customer_name": "احمد"})
    b.put("t1", "customer", {"id": "C2", "customer_name": "احمد"})
    b.put("t1", INBOX, {"id": "A1", "summary": "احمد", "status": "pending"}, recipient="u1")
    b.delete("t1", "customer", "C1")
    b.delete("t1", INBOX, "A1")
    b.delete("t1", "customer", "missing")  # deleting what is not there is no error
    assert _ids(b.find(_q())) == ["C2"]
    assert _ids(b.find(_q(source=INBOX, fields=("summary",), scopes=()))) == []


def reput_approvals_follow_recipient_and_status(factory):
    b = factory()
    b.put("t1", INBOX, {"id": "A1", "summary": "احمد", "status": "pending"}, recipient="u1")
    b.put("t1", INBOX, {"id": "A1", "summary": "احمد", "status": "pending"}, recipient="u2")  # re-routed
    inbox = dict(source=INBOX, fields=("summary",), scopes=())
    assert _ids(b.find(_q(**inbox))) == [] and _ids(b.find(_q(**inbox, user="u2"))) == ["A1"]
    b.put("t1", INBOX, {"id": "A1", "summary": "احمد", "status": "approved"}, recipient="u2")  # decided
    assert _ids(b.find(_q(**inbox, user="u2"))) == []


def whole_word_matches_come_before_prefix_only_ones(factory):
    b = factory()
    for i in range(25):
        b.put("t1", "customer", {"id": f"C{i:02}", "customer_name": "سارتون"})
    b.put("t1", "customer", {"id": "Z1", "customer_name": "سار"})
    b.put("t1", "customer", {"id": "Z2", "customer_name": "سارتون", "note": "سار"})  # whole word in an unqueried field
    found = _ids(b.find(_q(text="سار", limit=20)))
    assert found[0] == "Z1" and found[1:] == [f"C{i:02}" for i in range(19)]  # then id order
    b.put("t1", "customer", {"id": "X8", "customer_name": "سارتون نورا"})   # no whole-word term
    b.put("t1", "customer", {"id": "X9", "customer_name": "سارتون نور"})    # one
    b.put("t1", "customer", {"id": "Y1", "customer_name": "سار نور"})       # two
    assert _ids(b.find(_q(text="سار نور", limit=3))) == ["Y1", "X9", "X8"]  # more whole-word terms first


CASES = (tenant_and_source_isolation, only_query_fields_match, arabic_variants_and_prefix, scopes,
         inbox_is_keyed_on_user, limit, sensitive_fields_and_documents_are_never_indexed, article_terms_keep_the_original,
         reassigned_rows_move_scope, deleted_rows_are_never_found, reput_approvals_follow_recipient_and_status,
         whole_word_matches_come_before_prefix_only_ones)
