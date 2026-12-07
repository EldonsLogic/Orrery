"""OPR-026 line-by-line review fixes (items 8, 9, 12): fail closed on roles and definitions, HR-only words."""
import pytest

from privacy.fields import WITHHELD, field_class, filter_result

ROW = {"type": "object", "properties": {"id": {"type": "string"}, "total": {"type": "string"},
                                        "tax_deduction": {"type": "string"}, "residence_country": {"type": "string"},
                                        "eid_holiday": {"type": "string"}, "vat_id_number": {"type": "string"},
                                        "bonus_points": {"type": "string"}, "end_of_service": {"type": "string"},
                                        "nationality": {"type": "string"}}}
VALUES = {"id": "C1", "total": "10.00", "tax_deduction": "5.00", "residence_country": "SA", "eid_holiday": "yes",
          "vat_id_number": "300000000000003", "bonus_points": "40", "end_of_service": "9000", "nationality": "EG"}


def _def(entity):
    return {"name": f"{entity}.get", "entity": entity, "output_schema": ROW,
            "field_access": {"hidden_by_role": {}, "read_only_by_role": {}}}


# item 8: missing or malformed roles hide nothing today; now they show nothing
@pytest.mark.parametrize("roles", [(), [], None, (None,), ("",), "owner", ("owner", 5)])
def test_missing_or_malformed_roles_are_withheld(roles):
    assert filter_result(_def("customer"), roles, dict(VALUES)) == WITHHELD
    assert filter_result({"name": "metric.query", "entity": None}, roles, {"value": "1"}) == WITHHELD


# item 9: only reviewed entity-less tools take the key-only filter
def test_definition_without_entity_key_is_withheld():
    leak = {"password": "hunter2", "api_key": "k-123", "total": "10.00"}
    assert filter_result({"name": "customer.get"}, ("owner",), leak) == WITHHELD
    assert filter_result({"name": "custom.tool", "entity": None}, ("owner",), leak) == WITHHELD


def test_key_only_filter_drops_access_keys_and_array_rows():
    out = filter_result({"name": "report.run", "entity": None}, ("owner",),
                        {"rows": [{"customer": "Acme", "password": "x", "api_key": "y", "admin": True}]})
    assert out == {"rows": [{"customer": "Acme"}]}
    arr = {"columns": ["employee", "basic_salary"], "rows": [["Sara", 18500]]}
    assert filter_result({"name": "report.run", "entity": None}, ("owner",), arr) == WITHHELD


# item 12: ambiguous words apply only to HR entities; always-on words everywhere
def test_ordinary_fields_survive_on_non_hr_entities():
    out = filter_result(_def("sales_invoice"), ("owner",), dict(VALUES))
    assert out == {k: v for k, v in VALUES.items() if k not in ("end_of_service", "nationality")}


def test_hr_entities_drop_the_ambiguous_words():
    out = filter_result(_def("employee"), ("hr",), dict(VALUES))
    assert out == {"id": "C1", "total": "10.00"}


@pytest.mark.parametrize("name,entity,cls", [
    ("tax_deduction", "sales_invoice", None), ("bonus_points", "customer", None), ("visa_card", "payment", None),
    ("overtime_hours", "project_task", None), ("discount_allowance", "price_list", None),
    ("residence_country", "customer", None), ("eid_holiday", "holiday_list", None), ("birth_place", "customer", None),
    ("vat_id_number", "customer", None), ("sales_commission", "sales_invoice", None),
    ("tax_deduction", "employee", "salary"), ("overtime_hours", "staff_timesheet", "salary"),
    ("visa_expiry", "employee", "identity_document"), ("id_number", "employee_dependent", "identity_document"),
    ("end_of_service", "customer", "salary"), ("end_of_service_benefit", "employee", "salary"),
    ("nationality", "customer", "identity_document"), ("ctc", "job_offer", "salary"),
    ("date_of_birth", "customer", "identity_document"), ("basic_salary", "customer", "salary"),
    ("iqama_number", "sales_order", "identity_document"), ("deduction", None, "salary"),
])
def test_each_name(name, entity, cls):
    assert field_class(name, None, entity) == cls
