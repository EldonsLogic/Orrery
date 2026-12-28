"""ADP-C-078 (since 0.4.2, Q-968): a step the adapter cannot build in full is blocked with `unsupported_value_type` and
applying it has no effect; a step it applies, it builds in full. Shown on an inline list on the example's sales order that
no engine mapping names. The fake and the in-memory adapter hold such a list in their own record and export it; the real
adapter cannot build it and blocks it. The suite cannot see an engine, so the real adapter's engine side is proven in
apps/engine (test_bpl_033_mapped_relations.py)."""
from adapter import testkit as t
from conftest import assert_no_effect

FAILED = ["blueprint.apply_failed"]  # the one event of an apply rejected in inspect (8.2)
INVENTED = {"id": "extra_lines", "target": "item", "cardinality": "many", "kind": "child_table",
            "labels": {"ar": "بنود إضافية", "en": "Extra lines"}}


def test_adp_c_078_a_list_no_mapping_names_is_blocked_or_held_in_full(h):
    assert t.provision(h)["ok"]
    bp = t.blueprint()
    order = next(e for e in bp["entities"] if e["id"] == "sales_order")
    order["relations"] = order["relations"] + [INVENTED]
    build = t.initial_build(bp)
    seq = next(s["seq"] for s in build["steps"] if s["pointer"] == "/entities/sales_order")
    planned = t.plan(h, build)
    assert planned["ok"], planned
    step = next(s for s in planned["result"]["steps"] if s["seq"] == seq)
    if step["disposition"] == "blocked":
        assert step["reasonCode"] == "unsupported_value_type" and planned["result"]["verdict"] == "rejected"
        before, ev = t.snapshot(h), len(h.events())
        resp = h.call("apply", t.ctx(), {"idempotencyKey": t.key(), "artifact": build,
                                         "planToken": planned["result"]["planToken"],
                                         "approvals": {"changeApproved": t.ulid()}})
        err = t.rejected_error(resp)
        assert err["code"] == "plan_rejected" and err["details"]["reasonCode"] == "unsupported_value_type", err
        assert_no_effect(h, "t_alpha", before, ev, expect=FAILED)
        return
    out = t.apply_artifact(h, build)
    assert out["ok"] and out["result"]["status"] == "applied", out
    held = next(e for e in t.export(h)["export"]["sections"]["entities"] if e["id"] == "sales_order")
    rel = next(r for r in held["relations"] if r["id"] == INVENTED["id"])  # as its exportedProperties list it (5.1)
    assert rel == {k: INVENTED[k] for k in rel}, rel
