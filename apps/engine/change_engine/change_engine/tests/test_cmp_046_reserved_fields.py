"""CMP-046 slice 2 (ADR-0142, review B-H1): a Blueprint never reaches the UAE tax invoice fields.

The engine app installs them as ``custom_uae_*`` fields on Sales Invoice. A Blueprint id that becomes
such a name would be taken for a quarantined field and restored, hidden, or given a default or
options, so the engine adapter refuses every step that names one: at plan for ``field.add``, and at
execute for every kind, before a site session opens. Offline: the engine is never reached.
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

from change_engine.adapter.frappe_backend import (
    FrappeBackendError,
    FrappeRuntimeBackend,
    FrappeSiteResolver,
    names_reserved_field,
)
from change_engine.print_formats.uae_invoice_facts import INSTALLED_FIELDS, STAMP_FIELD

TENANT = "t_cmp046_reserved"


class _SessionOpened(Exception):
    pass


def _no_engine():
    raise _SessionOpened("the step reached the engine")


def _backend() -> FrappeRuntimeBackend:
    # In "test" the adapter accepts every step kind, so each refusal below is this one; in production
    # the option kinds are refused earlier as unsupported, which also writes nothing.
    with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"}):
        return FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TENANT: "cmp046.localhost"}),
                                    frappe_factory=_no_engine)


def _steps(field_id: str) -> list[dict]:
    """One step of each kind that can name a field, all pointing at Sales Invoice."""
    parents = [{"id": "sales_invoice"}]
    field = f"/entities/sales_invoice/fields/{field_id}"
    return [
        {"kind": "field.add", "pointer": field, "subject": {"id": field_id, "parents": parents},
         "params": {"definition": {"id": field_id, "type": "string", "default": "No"}}},
        # slice 4 (#966): a relation step's pointer is /entities/<e>/relations/<f>, or it is refused as malformed
        {"kind": "relation.add", "pointer": f"/entities/sales_invoice/relations/{field_id}",
         "subject": {"id": field_id, "parents": parents},
         "params": {"definition": {"id": field_id, "target": "customer"}}},
        {"kind": "field.set_property", "pointer": field, "subject": {"id": field_id, "parents": parents},
         "params": {"property": "/default", "after": "Today"}},
        {"kind": "field.quarantine", "pointer": field, "subject": {"id": field_id, "parents": parents}, "params": {}},
        {"kind": "option.add", "pointer": f"{field}/options/maybe", "subject": {"id": "maybe"},
         "params": {"definition": {"value": "Maybe"}}},
        {"kind": "entity.add", "pointer": "/entities/sales_invoice", "subject": {"id": "sales_invoice"},
         "params": {"definition": {"fields": [{"id": "title", "type": "string"},
                                              {"id": field_id, "type": "string"}]}}},
        *(_role_step(key, field_id) for key in ("hiddenFields", "readOnlyFields")),
    ]


def _role_step(key: str, field_id: str) -> dict:
    """A role that would move the field to a permission level, which the engine resets before posting checks."""
    perms = [{"entity": "customer", "actions": ["read"]},
             {"entity": "sales_invoice", "actions": ["read", "create"], key: ["title", field_id]}]
    return {"kind": "role.upsert", "pointer": "/roles/clerk", "subject": {"id": "clerk"},
            "params": {"definition": {"id": "clerk", "permissions": perms}}}


class TestReservedUaeFields(unittest.TestCase):
    def test_every_installed_field_is_reserved(self):
        self.assertIn(STAMP_FIELD, INSTALLED_FIELDS)  # the rules stamp (ADR-0177) and the hidden source too
        for fieldname in INSTALLED_FIELDS:
            with self.subTest(fieldname=fieldname):
                self.assertTrue(fieldname.startswith("custom_uae_"))

    def test_execute_refuses_every_kind_before_a_session_opens(self):
        backend = _backend()
        # Each id becomes custom_uae_* once sanitised: lower case, any other character an underscore.
        for field_id in ("uae_supply_date", "UAE-Reverse Charge", "__uae_x", "uae_anything", "uae_rules_stamp"):
            for step in _steps(field_id):
                with self.subTest(field_id=field_id, kind=step["kind"]):
                    with self.assertRaises(FrappeBackendError) as caught:
                        backend.execute_step(TENANT, step)
                    error = caught.exception
                    self.assertEqual((error.code, error.details, error.side_effect_free),
                                     ("plan_rejected", {"reasonCode": "protected_subject"}, True))

    def test_plan_blocks_a_reserved_field_add_also_when_retained(self):
        backend = _backend()
        step = _steps("uae_supply_date")[0]
        for retained in (False, True):
            with self.subTest(retained=retained):
                self.assertEqual(backend.inspect_step_plan(TENANT, step, retained), ("blocked", "protected_subject"))

    def test_plan_blocks_a_role_that_hides_or_locks_a_reserved_field(self):
        backend = _backend()
        for key in ("hiddenFields", "readOnlyFields"):
            with self.subTest(key=key):
                self.assertEqual(backend.inspect_step_plan(TENANT, _role_step(key, "uae_reverse_charge"), False),
                                 ("blocked", "protected_subject"))

    def test_a_malformed_role_is_left_to_the_role_checks(self):
        for defn in (None, {}, {"permissions": "x"}, {"permissions": [None, {"hiddenFields": "uae_x"}]}):
            with self.subTest(defn=defn):
                self.assertFalse(names_reserved_field("role.upsert", {"id": "clerk"}, {"definition": defn}, []))

    def test_other_ids_are_not_refused_here(self):
        backend = _backend()
        for field_id in ("emirate", "supply_date", "custom_uae_supply_date", "my_uae_note"):
            for step in _steps(field_id):
                with self.subTest(field_id=field_id, kind=step["kind"]):
                    self.assertFalse(names_reserved_field(step["kind"], step["subject"], step["params"],
                                                          step["pointer"].split("/")[1:]))
                    with self.assertRaises(_SessionOpened):
                        backend.execute_step(TENANT, step)

    def test_an_option_value_is_not_a_field_name(self):
        step = {"kind": "option.add", "subject": {"id": "uae_value"}, "params": {}}
        self.assertFalse(names_reserved_field(step["kind"], step["subject"], step["params"],
                                              ["entities", "sales_invoice", "fields", "status", "options", "uae_value"]))


if __name__ == "__main__":
    unittest.main()
