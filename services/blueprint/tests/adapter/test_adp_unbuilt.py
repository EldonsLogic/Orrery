"""ADP-C-078 (since 0.4.2, Q-968): a step the adapter cannot build in full is blocked with `unsupported_value_type` and
applying it has no effect; a step it applies, it holds in full. Shown on one case: an inline list on the example's sales
order that no engine mapping names. Two outcomes pass (5.4): blocked, or applied with the export listing the relation's
`id`, `target` and `kind` as the step gave them. The fake and the in-memory adapter keep such a list in
their own record and take the second. A green run proves nothing about a write on an engine: an adapter whose export
reads its own record passes the second outcome while writing nothing there. The engine adapter on code without the engine
part of BPL-033 does exactly that (it answers applied, writes nothing for the list, and its export lists it); with that
part it blocks the list, which apps/engine tests (test_bpl_033_mapped_relations.py). The suite runs this case whatever
contract version the adapter lists."""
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
    assert {k: rel.get(k) for k in ("id", "target", "kind")} == {
        k: INVENTED[k] for k in ("id", "target", "kind")}, rel
    assert rel == {k: INVENTED[k] for k in rel}, rel
