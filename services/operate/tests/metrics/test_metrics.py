import pytest

from metric_people import reads_all
from metrics import MetricError, MetricService, Principal, default_registry

T = "t_abc"
OWNER = reads_all(T, "u1", "owner")
CLERK = reads_all(T, "u2", "warehouse")


def ev(seq, typ, when, **data):
    return {"event_id": f"E{seq:04d}", "type": typ, "tenant_id": T, "sequence": seq,
            "occurred_at": when, "data": {"posting_date": when[:10], **data}}


def inv(seq, when, total, doc="invoice", cur="SAR"):
    return ev(seq, "document.issued", when, document_id=f"INV-{seq}", document_type=doc,
              total=total, currency=cur, einvoice_status="cleared")


def pay(seq, when, invoice, amount, cur="SAR"):
    return ev(seq, "payment.created", when, invoice_id=invoice, amount=amount, currency=cur)


EVENTS = [
    inv(1, "2026-10-30T10:00:00Z", "100.00"),
    inv(2, "2026-11-02T10:00:00Z", "115.005"),
    inv(3, "2026-11-10T10:00:00Z", "50.00"),
    inv(4, "2026-11-11T10:00:00Z", "10.00", doc="credit_note"),
    pay(5, "2026-11-12T10:00:00Z", "INV-1", "100.00"),
    inv(6, "2026-12-01T00:00:00Z", "999.00"),
]


def svc(events=EVENTS):
    return MetricService(default_registry(), lambda tenant: list(events))


def test_sales_revenue_month_half_up_and_credit_note():
    r = svc().get(OWNER, "sales.revenue", {"period": "2026-11", "currency": "SAR"})
    assert r["value"] == "155.01"  # 115.005 + 50 - 10 = 155.005, half-up
    assert r["currency"] == "SAR" and r["unit"] == "money"


def test_invoice_count_excludes_credit_notes_and_other_months():
    r = svc().get(OWNER, "sales.order_count", {"period": "2026-11"})
    assert r["value"] == 2 and r["unit"] == "count"


def test_receivables_as_of():
    r = svc().get(OWNER, "finance.receivables_outstanding", {"as_of": "2026-11-30", "currency": "SAR"})
    assert r["value"] == "155.01"  # 100+115.005+50-10-100
    r = svc().get(OWNER, "finance.receivables_outstanding", {"as_of": "2026-11-11", "currency": "SAR"})
    assert r["value"] == "255.01"  # payment not yet made


def test_permission_checked_from_caller_roles():
    with pytest.raises(MetricError) as e:
        svc().get(CLERK, "sales.revenue", {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "MET-001"  # OPR-038: unreadable looks like unknown


@pytest.mark.parametrize("principal,mid,params", [
    (OWNER, "nope.x", {"period": "2026-11", "currency": "SAR"}),            # unknown
    (OWNER, None, {}),                                                      # not an id
    (CLERK, "sales.revenue", {"period": "2026-11", "currency": "SAR"}),     # unreadable, good params
    (CLERK, "sales.revenue", {"period": "2026-13", "x": 1}),                # unreadable, bad params
    (OWNER, "nope.x", {"period": "2026-13", "x": 1}),                       # unknown, bad params
])
def test_get_unknown_and_unreadable_refuse_alike(principal, mid, params):
    """OPR-038: no oracle on metric ids; the same code, no event read, whatever the params."""
    loads = []
    s = MetricService(default_registry(), lambda t: loads.append(t) or [])
    with pytest.raises(MetricError) as e:
        s.get(principal, mid, params)
    assert (e.value.code, e.value.reason, loads) == ("MET-001", "unknown_metric", [])


def test_unknown_metric_and_bad_params():
    for mid, params, code in [
        ("nope.x", {}, "MET-001"),
        ("sales.revenue", {"period": "2026-13", "currency": "SAR"}, "MET-003"),
        ("sales.revenue", {"period": "2026-11"}, "MET-003"),
        ("sales.revenue", {"period": "2026-11", "currency": "USD"}, "MET-003"),
        ("sales.revenue", {"period": "2026-11", "currency": "SAR", "x": 1}, "MET-003"),
        ("finance.receivables_outstanding", {"as_of": "2026-11-3", "currency": "SAR"}, "MET-003"),
    ]:
        with pytest.raises(MetricError) as e:
            svc().get(OWNER, mid, params)
        assert e.value.code == code


def test_foreign_tenant_event_refused():
    bad = dict(EVENTS[1], tenant_id="t_other")
    with pytest.raises(MetricError) as e:
        svc([bad]).get(OWNER, "sales.order_count", {"period": "2026-11"})
    assert e.value.code == "MET-004"


def test_mixed_currency_and_bad_amount_refused():
    with pytest.raises(MetricError) as e:
        svc([inv(1, "2026-11-02T10:00:00Z", "5.00", cur="AED")]).get(
            OWNER, "sales.revenue", {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "MET-005"
    with pytest.raises(MetricError) as e:
        svc([inv(1, "2026-11-02T10:00:00Z", "1e3")]).get(
            OWNER, "sales.revenue", {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "MET-006"


def test_duplicate_event_ids_counted_once():
    r = svc(EVENTS + [EVENTS[1]]).get(OWNER, "sales.order_count", {"period": "2026-11"})
    assert r["value"] == 2


def test_missing_principal_fails_closed():
    with pytest.raises(MetricError) as e:
        svc().get(None, "sales.order_count", {"period": "2026-11"})
    assert e.value.code == "MET-007"


def test_cache_invalidated_by_new_events_and_permission_rechecked():
    store = {"events": list(EVENTS)}
    s = MetricService(default_registry(), lambda tenant: list(store["events"]))
    p = {"period": "2026-11"}
    assert s.get(OWNER, "sales.order_count", p)["cached"] is False
    assert s.get(OWNER, "sales.order_count", p)["cached"] is True
    store["events"].append(inv(7, "2026-11-20T10:00:00Z", "1.00"))
    r = s.get(OWNER, "sales.order_count", p)
    assert r["value"] == 3 and r["cached"] is False
    with pytest.raises(MetricError):
        s.get(CLERK, "sales.order_count", p)


def test_cache_does_not_cross_tenants():
    s = MetricService(default_registry(), lambda t: [dict(e, tenant_id=t) for e in EVENTS])
    other = reads_all("t_two", "u9", "owner")
    s.get(OWNER, "sales.order_count", {"period": "2026-11"})
    assert s.get(other, "sales.order_count", {"period": "2026-11"})["cached"] is False


def test_catalog_lists_only_permitted():
    assert svc().catalog(CLERK) == []
    assert len(svc().catalog(OWNER)) == 4


# --- slice 4: dimensions (customer_id, branch_id) and net revenue ---
def sliced(seq, when, total, tax, cust, branch, doc="invoice"):
    return ev(seq, "document.issued", when, document_id=f"INV-{seq}", document_type=doc, total=total,
              tax_total=tax, currency="SAR", customer_id=cust, branch_id=branch)


SLICED = [
    sliced(1, "2026-11-02T10:00:00Z", "115.00", "15.00", "C1", "B1"),
    sliced(2, "2026-11-03T10:00:00Z", "230.00", "30.00", "C2", "B1"),
    sliced(3, "2026-11-04T10:00:00Z", "57.50", "7.50", "C1", "B2"),
    sliced(4, "2026-11-05T10:00:00Z", "11.50", "1.50", "C1", "B1", doc="credit_note"),
    inv(5, "2026-11-06T10:00:00Z", "40.00"),  # no customer, branch or tax data
]
P = {"period": "2026-11", "currency": "SAR"}


def test_revenue_tax_inclusive_stays_default():
    assert svc(SLICED).get(OWNER, "sales.revenue", P)["value"] == "431.00"  # 115+230+57.5-11.5+40


def test_net_revenue_excludes_tax_and_credit_note_tax():
    ok = SLICED[:4]
    assert svc(ok).get(OWNER, "sales.revenue_net", P)["value"] == "340.00"  # 100+200+50-10


def test_net_revenue_missing_tax_total_refused():
    with pytest.raises(MetricError) as e:
        svc(SLICED).get(OWNER, "sales.revenue_net", P)
    assert e.value.code == "MET-006"


def test_net_revenue_tax_greater_than_total_refused():
    bad = [sliced(1, "2026-11-02T10:00:00Z", "10.00", "11.00", "C1", "B1")]
    with pytest.raises(MetricError) as e:
        svc(bad).get(OWNER, "sales.revenue_net", P)
    assert e.value.code == "MET-006"


def test_filter_by_customer_and_branch():
    s = svc(SLICED)
    assert s.get(OWNER, "sales.revenue", dict(P, customer_id="C1"))["value"] == "161.00"  # 115+57.5-11.5
    assert s.get(OWNER, "sales.revenue", dict(P, branch_id="B1"))["value"] == "333.50"  # 115+230-11.5
    r = s.get(OWNER, "sales.revenue", dict(P, customer_id="C1", branch_id="B1"))
    assert r["value"] == "103.50" and r["params"]["customer_id"] == "C1"
    assert s.get(OWNER, "sales.order_count", dict({"period": "2026-11"}, customer_id="C1"))["value"] == 2
    assert s.get(OWNER, "sales.revenue_net", dict(P, branch_id="B2"))["value"] == "50.00"


def test_filtered_events_without_the_dimension_are_excluded_and_unknown_value_is_zero():
    s = svc(SLICED[:4] + [inv(5, "2026-11-06T10:00:00Z", "40.00")])
    assert s.get(OWNER, "sales.revenue", dict(P, customer_id="C9"))["value"] == "0.00"
    assert s.get(OWNER, "sales.order_count", {"period": "2026-11", "branch_id": "B1"})["value"] == 2


def test_bad_dimension_values_and_undeclared_dimensions_refused():
    for mid, params in [
        ("sales.revenue", dict(P, customer_id="")),
        ("sales.revenue", dict(P, customer_id=5)),
        ("sales.revenue", dict(P, branch_id="x" * 65)),
        ("sales.revenue", dict(P, branch_id="B 1")),
        ("finance.receivables_outstanding", {"as_of": "2026-11-30", "currency": "SAR", "customer_id": "C1"}),
    ]:
        with pytest.raises(MetricError) as e:
            svc(SLICED).get(OWNER, mid, params)
        assert e.value.code == "MET-003"


def test_cache_key_includes_dimension_filters():
    s = svc(SLICED)
    a = s.get(OWNER, "sales.revenue", dict(P, customer_id="C1"))
    b = s.get(OWNER, "sales.revenue", dict(P, customer_id="C2"))
    assert a["value"] != b["value"] and b["cached"] is False


def test_catalog_declares_dimensions():
    c = {m["id"]: m for m in svc().catalog(OWNER)}
    assert c["sales.revenue"]["dimensions"] == ["customer_id", "branch_id"]
    assert c["finance.receivables_outstanding"]["dimensions"] == []
    assert len(c) == 4


def test_filtered_query_refuses_credit_note_without_the_dimension():
    # An unattributed credit note cannot be dropped: filtered revenue would be overstated (fail closed).
    cn = ev(6, "document.issued", "2026-11-07T10:00:00Z", document_id="CN-6", document_type="credit_note",
            total="11.50", tax_total="1.50", currency="SAR")
    s = svc(SLICED[:4] + [cn])
    for metric, params in (("sales.revenue", dict(P, customer_id="C1")),
                           ("sales.revenue_net", dict(P, branch_id="B1")),
                           ("sales.revenue", dict(P, customer_id="C1", branch_id="B1"))):
        with pytest.raises(MetricError) as e:
            s.get(OWNER, metric, params)
        assert e.value.code == "MET-006"
    assert s.get(OWNER, "sales.revenue", P)["value"] == "379.50"  # unfiltered still answers


def test_filtered_query_ignores_credit_note_outside_the_window():
    cn = ev(6, "document.issued", "2026-10-07T10:00:00Z", document_id="CN-6", document_type="credit_note",
            total="11.50", currency="SAR")
    s = svc(SLICED[:4] + [cn])
    assert s.get(OWNER, "sales.revenue", dict(P, customer_id="C1"))["value"] == "161.00"


@pytest.mark.parametrize("bad", [None, "", 5, ["C1"], "bad value!"])
@pytest.mark.parametrize("field,key", [("customer_id", "customer_id"), ("branch_id", "branch_id")])
def test_filtered_query_refuses_credit_note_with_unusable_dimension_value(bad, field, key):
    # Present-but-null, empty or non-string must not be dropped by the equality match (fail closed).
    extra = {"customer_id": "C1", "branch_id": "B1", field: bad}
    cn = ev(6, "document.issued", "2026-11-07T10:00:00Z", document_id="CN-6", document_type="credit_note",
            total="11.50", tax_total="1.50", currency="SAR", **extra)
    s = svc(SLICED[:4] + [cn])
    for metric in ("sales.revenue", "sales.revenue_net"):
        with pytest.raises(MetricError) as e:
            s.get(OWNER, metric, dict(P, **{key: "C1" if key == "customer_id" else "B1"}))
        assert e.value.code == "MET-006"


def test_order_count_ignores_unattributed_credit_note():
    cn = ev(6, "document.issued", "2026-11-07T10:00:00Z", document_id="CN-6", document_type="credit_note",
            total="11.50", currency="SAR")
    s = svc(SLICED[:4] + [cn])
    q = {"period": "2026-11", "customer_id": "C1"}
    assert s.get(OWNER, "sales.order_count", q)["value"] == \
        svc(SLICED[:4]).get(OWNER, "sales.order_count", q)["value"]


def test_negative_total_refuses():
    s = svc([inv(1, "2026-11-02T10:00:00Z", "100.00"),
             inv(2, "2026-11-03T10:00:00Z", "-100.00", doc="credit_note")])
    with pytest.raises(MetricError) as e:
        s.get(OWNER, "sales.revenue", {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "MET-006"


@pytest.mark.parametrize("filters", [{"customer_id": "C1"}, {"customer_id": "C1", "branch_id": "B1"}])
@pytest.mark.parametrize("field,bad", [("customer_id", "C1\n"), ("branch_id", "B1\n")])
def test_credit_note_dimension_with_trailing_newline_refuses(filters, field, bad):
    # `$` lets "C1\n" through `match`; the guard must use fullmatch or the credit note is dropped silently.
    if field not in filters:
        filters = dict(filters, **{field: field[0].upper() + "1"})
    extra = {"customer_id": "C1", "branch_id": "B1", field: bad}
    cn = ev(6, "document.issued", "2026-11-07T10:00:00Z", document_id="CN-6", document_type="credit_note",
            total="11.50", tax_total="1.50", currency="SAR", **extra)
    s = svc(SLICED[:4] + [cn])
    for metric in ("sales.revenue", "sales.revenue_net"):
        with pytest.raises(MetricError) as e:
            s.get(OWNER, metric, dict(P, **filters))
        assert e.value.code == "MET-006"


@pytest.mark.parametrize("params", [dict(P, customer_id="C1\n"), dict(P, branch_id="B1\n"),
                                    {"period": "2026-11\n", "currency": "SAR"}])
def test_params_with_trailing_newline_refused(params):
    with pytest.raises(MetricError) as e:
        svc(SLICED).get(OWNER, "sales.revenue", params)
    assert e.value.code == "MET-003"


def test_as_of_and_amount_with_trailing_newline_refused():
    with pytest.raises(MetricError) as e:
        svc().get(OWNER, "finance.receivables_outstanding", {"as_of": "2026-11-30\n", "currency": "SAR"})
    assert e.value.code == "MET-003"
    with pytest.raises(MetricError) as e:
        svc([inv(1, "2026-11-02T10:00:00Z", "100.00\n")]).get(
            OWNER, "sales.revenue", {"period": "2026-11", "currency": "SAR"})
    assert e.value.code == "MET-006"


def test_zero_result_is_never_negative_zero():
    s = svc([inv(1, "2026-11-02T10:00:00Z", "1.00"),
             inv(2, "2026-11-03T10:00:00Z", "1.004", doc="credit_note")])
    assert s.get(OWNER, "sales.revenue", {"period": "2026-11", "currency": "SAR"})["value"] == "0.00"




def test_definition_public_accessor_is_permission_checked_and_read_only():
    d = svc().definition(OWNER, "sales.revenue")
    assert d["id"] == "sales.revenue" and d["unit"] == "money" and d["grain"] == "month"
    assert d["roles"] == frozenset({"owner", "accountant"}) and d["dimensions"] == ("customer_id", "branch_id")
    assert "formula" not in d and "sources" not in d
    d["roles"] = frozenset({"x"})  # a copy: the registry is untouched
    assert svc().definition(OWNER, "sales.revenue")["roles"] == frozenset({"owner", "accountant"})


@pytest.mark.parametrize("who,mid,code", [
    (OWNER, "nope.x", "MET-001"),
    (OWNER, None, "MET-001"),
    (CLERK, "sales.revenue", "MET-001"),  # unreadable looks like unknown: no oracle on metric ids
    (None, "sales.revenue", "MET-007"),
])
def test_definition_refusals(who, mid, code):
    with pytest.raises(MetricError) as e:
        svc().definition(who, mid)
    assert e.value.code == code


def test_a_person_whose_rights_nobody_asked_gets_no_figure():
    """A new way to a figure that forgets `with_rights` finds nothing: no list, no figure, no definition."""
    bare, s = Principal(tenant_id=T, user_id="u1", role_ids=frozenset({"owner", "accountant"})), svc()
    assert s.catalog(bare) == []
    for ask in (lambda m: s.get(bare, m, {"period": "2026-11"}), lambda m: s.definition(bare, m)):
        for metric in default_registry():
            with pytest.raises(MetricError) as e:
                ask(metric)
            assert e.value.code == "MET-001"


def test_the_definition_goes_only_to_a_role_that_may_read_every_record_the_figure_counts():
    invoices = Principal(T, "u1", frozenset({"owner"}), frozenset({("owner", "sales_invoice")}))
    assert svc().definition(invoices, "sales.order_count")["id"] == "sales.order_count"
    with pytest.raises(MetricError) as e:
        svc().definition(invoices, "sales.revenue")
    assert e.value.code == "MET-001"
