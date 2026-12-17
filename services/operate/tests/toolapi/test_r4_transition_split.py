"""Q-104 (OPR-021, ADR-0128): each R4 transition is its own tool `<entity>.transition_<id>`, so one R4 move no longer
raises the shared `<entity>.transition` tool to R4. The checker refuses a set that bundles them again."""
import copy

from toolapi import check_tool_api, generate_tool_api
from toolapi.result import hash_tools


def tools(res):
    return {t["name"]: t for t in res.tools}


def ids(t):
    return [x["id"] for x in t["transitions"]]


def enum(t):
    return t["input_schema"]["properties"]["transition_id"]["enum"]


def codes(d):
    d["contentHash"] = hash_tools(d["tools"])
    return {i.code for i in check_tool_api(d)}


def test_r4_moves_get_their_own_tools(bp):
    res = generate_tool_api(bp)
    assert res.ok, res.errors
    t = tools(res)
    main = t["sales_invoice.transition"]
    assert ids(main) == enum(main) == ["submit_invoice", "cancel_invoice_draft"]
    assert main["risk_class"] == "R3" and main["agent_creatable"] is True
    for tid in ("mark_paid", "cancel_invoice"):
        s = t[f"sales_invoice.transition_{tid}"]
        assert ids(s) == enum(s) == [tid]
        assert s["risk_class"] == "R4" and s["agent_creatable"] is False
        assert s["requires"]["permission"] == {"entity": "sales_invoice", "action": "transition"}
        assert s["approval"]["agent_required"] is True and s["approval"]["per_transition"] is True
        assert s["requires"]["roles"] == s["transitions"][0]["allowed_roles"]
    assert t["stock_transfer.transition"]["risk_class"] == "R3"
    assert ids(t["stock_transfer.transition_receive_transfer"]) == ["receive_transfer"]
    assert not any(x["risk_class"] == "R4" for n, v in t.items() if n.endswith(".transition") for x in v["transitions"])
    assert check_tool_api(res.definition_set()) == []


def test_only_r4_moves_leave_no_shared_tool(bp):
    wf = next(w for w in bp["workflows"] if w["entity"] == "stock_transfer")
    wf["transitions"] = [x for x in wf["transitions"] if x["id"] == "receive_transfer"]
    t = tools(generate_tool_api(bp))
    assert "stock_transfer.transition" not in t and "stock_transfer.transition_receive_transfer" in t


def test_checker_refuses_r4_move_bundled_back(bp):
    d = generate_tool_api(bp).definition_set()
    t = {x["name"]: x for x in d["tools"]}
    main, s = t["sales_invoice.transition"], t["sales_invoice.transition_mark_paid"]
    main["transitions"].append(copy.deepcopy(s["transitions"][0]))
    main["input_schema"]["properties"]["transition_id"]["enum"].append("mark_paid")
    main["risk_class"], main["agent_creatable"] = "R4", False
    d["tools"].remove(s)
    assert "TAPI-TRANS-003" in codes(d)


def test_checker_refuses_enum_that_differs_from_transitions(bp):
    d = generate_tool_api(bp).definition_set()
    main = next(x for x in d["tools"] if x["name"] == "sales_invoice.transition")
    main["input_schema"]["properties"]["transition_id"]["enum"].append("mark_paid")  # R4 id smuggled into the enum
    assert "TAPI-TRANS-003" in codes(d)


def test_checker_refuses_split_tool_that_is_not_one_r4_move(bp):
    d = generate_tool_api(bp).definition_set()
    s = next(x for x in d["tools"] if x["name"] == "sales_invoice.transition_mark_paid")
    s["name"] = "sales_invoice.transition_cancel_invoice_x"  # name and its one transition id disagree
    assert "TAPI-TRANS-003" in codes(d)
    d = generate_tool_api(bp).definition_set()
    s = next(x for x in d["tools"] if x["name"] == "sales_invoice.transition_mark_paid")
    s["transitions"].append(dict(copy.deepcopy(s["transitions"][0]), id="mark_paid_again"))
    s["input_schema"]["properties"]["transition_id"]["enum"].append("mark_paid_again")  # enum agrees: only len fires
    assert "TAPI-TRANS-003" in codes(d)
    d = generate_tool_api(bp).definition_set()
    main = next(x for x in d["tools"] if x["name"] == "sales_invoice.transition")
    one = copy.deepcopy(main)
    one["name"] = "sales_invoice.transition_submit_invoice"  # an R3 move split out on its own
    one["transitions"] = [x for x in one["transitions"] if x["id"] == "submit_invoice"]
    one["input_schema"]["properties"]["transition_id"]["enum"] = ["submit_invoice"]
    d["tools"].append(one)
    assert "TAPI-TRANS-003" in codes(d)


def test_split_tool_is_still_treated_as_a_transition_by_consumers(bp):
    from runtime.allowlist import Allowlist
    from runtime.schedule import Scheduler
    from toolapi import calls
    name = "sales_invoice.transition_mark_paid"
    s = tools(generate_tool_api(bp))[name]
    human = calls.CallRequest(name, {}, None, "t", "u", agent_class=False, tainted=False)
    assert calls._gate(human, s) is True  # R4 and transitions: always gated, even for a clean human call
    assert Scheduler._draft_only_refusal(name, s, s["risk_class"]) is True  # never scheduled
    d = Allowlist(frozenset(s["requires"]["roles"]), defs={name: s}).classify(name, {"transition_id": "mark_paid"}, False)
    assert d.kind == "refused"  # R4 is never agent-creatable
    # the `transitions` key alone gates it: the same tool made R1, plain, ungated and effect-free is still refused
    low = copy.deepcopy(s)
    low.update(risk_class="R1", agent_creatable=True, entity_class="plain",
               effects={k: False for k in s["effects"]},
               approval=dict(s["approval"], required=False, conditional=False, rules=[], rule=None, agent_required=False))
    assert calls._gate(human, low) is True
    assert Scheduler._draft_only_refusal(name, low, "R1") is True


def test_trailing_newline_in_an_id_or_name_is_refused(bp):
    wf = next(w for w in bp["workflows"] if w["entity"] == "sales_invoice")
    wf["transitions"].append(dict(next(x for x in wf["transitions"] if x["id"] == "mark_paid"), id="mark_paid\n"))
    res = generate_tool_api(bp)
    assert not res.ok and "TAPI-NAME-004" in {e.code for e in res.errors}
    d = generate_tool_api(json_copy(bp, drop="mark_paid\n")).definition_set()
    s = next(x for x in d["tools"] if x["name"] == "sales_invoice.transition_mark_paid")
    s["name"] = "sales_invoice.transition_mark_paid\n"
    assert "TAPI-NAME-004" in codes(d)


def test_names_unique_after_normalisation_and_capped_at_64(bp):
    d = generate_tool_api(bp).definition_set()
    twin = copy.deepcopy(next(x for x in d["tools"] if x["name"] == "sales_invoice.transition_mark_paid"))
    twin["name"] = "sales_invoice.transition_mark_paid "
    d["tools"].append(twin)
    assert {"TAPI-NAME-001", "TAPI-NAME-004"} <= codes(d)
    d = generate_tool_api(bp).definition_set()
    s = next(x for x in d["tools"] if x["name"] == "sales_invoice.transition_mark_paid")
    s["name"] = "sales_invoice.transition_" + "m" * 40  # 65 characters
    assert "TAPI-NAME-004" in codes(d)
    wf = next(w for w in bp["workflows"] if w["entity"] == "sales_invoice")
    tid = "mark_paid_" + "x" * 30  # the split tool name would be 65 characters
    next(x for x in wf["transitions"] if x["id"] == "mark_paid")["id"] = tid
    res = generate_tool_api(bp)
    assert not res.ok and "TAPI-NAME-004" in {e.code for e in res.errors}


def json_copy(bp, drop):
    b = copy.deepcopy(bp)
    wf = next(w for w in b["workflows"] if w["entity"] == "sales_invoice")
    wf["transitions"] = [x for x in wf["transitions"] if x["id"] != drop]
    return b


def _as_policy_rates(tr, cls="ledger"):
    """Make a stored transition agree with what the checker recomputes from its own (edited) fields."""
    import toolapi.classify as C
    kind, forbidden = C.transition_kind(tr["id"], cls, tr["from_state_kind"], tr["to"], tr["to_state_kind"],
                                        tr["approval_step"], tr["declared_kind"])
    tr["kind"], tr["risk_class"] = kind, C.transition_risk(cls, kind, True, tr["id"], tr["to"])
    tr["agent_creatable"] = tr["risk_class"] != "R4" and not forbidden


def test_checker_refuses_state_relabelled_across_shared_and_split_tools(bp):
    wf = next(w for w in bp["workflows"] if w["entity"] == "sales_invoice")
    wf["states"].append({"id": "archived", "labels": {"en": "Archived"}, "kind": "normal"})
    wf["transitions"].append({"id": "archive_invoice", "from": "paid", "to": "archived", "actionLabels": {"en": "x"},
                              "allowedRoles": ["accountant"]})
    d = generate_tool_api(bp).definition_set()
    assert check_tool_api(d) == []
    t = {x["name"]: x for x in d["tools"]}
    main, s = t["sales_invoice.transition"], t["sales_invoice.transition_archive_invoice"]
    tr = copy.deepcopy(s["transitions"][0])
    tr["from_state_kind"] = "initial"  # `paid` is final in the mark_paid split tool
    _as_policy_rates(tr)
    assert tr["risk_class"] == "R3" and tr["agent_creatable"] is True
    main["transitions"].append(tr)
    main["input_schema"]["properties"]["transition_id"]["enum"].append(tr["id"])
    d["tools"].remove(s)
    assert "TAPI-TRANS-002" in codes(d)


def test_checker_refuses_same_transition_id_in_shared_and_split_tools(bp):
    d = generate_tool_api(bp).definition_set()
    t = {x["name"]: x for x in d["tools"]}
    main, s = t["sales_invoice.transition"], t["sales_invoice.transition_cancel_invoice"]
    tr = copy.deepcopy(s["transitions"][0])
    tr["from_state_kind"], tr["from"] = "initial", "draft"  # an R3-rated copy of the R4 id beside its split tool
    _as_policy_rates(tr)
    assert tr["risk_class"] != "R4"
    main["transitions"].append(tr)
    main["input_schema"]["properties"]["transition_id"]["enum"].append(tr["id"])
    assert "TAPI-TRANS-002" in codes(d)
