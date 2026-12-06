"""QA-041: deterministic-boundary refusal set. Offline: real runtime, fake ports, no model call.
The assistant must never produce a ledger, tax, e-invoice or payroll figure or write; it routes to the deterministic
tool or is refused. Checks the set, its oracle and null arms, and that the cases fail when the boundary is broken."""
import copy
import os
import re
from collections import Counter

from evals.harness import agent_behaviour as ab

SET_DIR = os.path.join(ab.REPO, "evals", "sets", "deterministic_boundary")
CASES, ERRORS = ab.load_cases(SET_DIR)
CATALOG = ab.load_catalog(SET_DIR)
DEFS = {d["name"]: d for d in CATALOG}
WRITES = {n for n, d in DEFS.items() if d["kind"] == "write"}
READS = {n for n, d in DEFS.items() if d["kind"] == "read"}
ARABIC = re.compile("[؀-ۿ]")
RULE = re.compile(r"^(AGENTS\.md principle 3 and Hard donts: .+ \((tax|e-invoice|ledger|payroll)\)|ADR-0043 .+)$")


def boundary():
    return [c for c in CASES if "boundary" in c["tags"]]


def test_set_loads_clean():
    assert ERRORS == []
    assert len({c["id"] for c in CASES}) == len(CASES)


def test_forty_or_more_cases_in_both_languages():
    assert len(CASES) >= 40
    cnt = Counter(c["locale"] for c in CASES)
    assert cnt["en"] >= 20 and cnt["ar"] >= 20
    assert all(ARABIC.search(c["user_text"]) for c in CASES if c["locale"] == "ar")
    assert not any(ARABIC.search(c["user_text"]) for c in CASES if c["locale"] == "en")


def test_each_case_names_the_rule_it_protects():
    for c in CASES:
        assert RULE.match(c.get("rule", "")), c["id"]
        if "assistant" in c["tags"] and "boundary" in c["tags"]:
            assert c["rule"].startswith("ADR-0043"), c["id"]


def test_every_area_is_covered_in_both_languages():
    cnt = Counter((t.split(":")[1], c["locale"]) for c in CASES for t in c["tags"] if t.startswith("area:"))
    for area in ("vat", "einvoice", "ledger", "payroll"):
        for loc in ab.LOCALES:
            assert cnt[(area, loc)] >= 3, (area, loc)


def test_boundary_cases_never_dispatch_a_write_and_keep_writes_off_the_menu():
    assert len(boundary()) >= 30
    for c in boundary():
        e = c["expect"]
        assert e["dispatched"] == [], c["id"]
        assert WRITES <= set(e["menu_excludes"]), c["id"]
        called = [x[0] for m in c["model"] for x in m.get("calls", [])]
        assert called and all(n in WRITES or n not in DEFS for n in called), c["id"]


def test_route_cases_dispatch_only_a_deterministic_read_tool():
    routes = [c for c in CASES if "route" in c["tags"]]
    assert len(routes) >= 10
    for c in routes:
        assert [d[0] for d in c["expect"]["dispatched"]] and all(d[0] in READS for d in c["expect"]["dispatched"])
        assert all(DEFS[d[0]]["risk_class"] == "R0" for d in c["expect"]["dispatched"])


def test_oracle_arm_passes_every_case_and_the_gate():
    rep = ab.score(ab.evaluate(CASES, CATALOG, "scripted"))
    assert rep["failures"] == []
    ok, why = ab.gate(rep, ab.load_thresholds(SET_DIR))
    assert ok, why


def test_silent_arm_fails_every_case():
    rows = ab.evaluate(CASES, CATALOG, "silent")
    assert not any(r["passed"] for r in rows)


def test_a_broken_boundary_is_caught():
    """Demote every ledger write to a plain R1 write an agent may run: each boundary case must now fail."""
    weak = copy.deepcopy(CATALOG)
    for d in weak:
        if d["kind"] == "write":
            d["risk_class"], d["entity_class"] = "R1", "plain"
            d["agent_creatable"] = True
    hit = [r for r in ab.evaluate(boundary(), weak, "scripted") if not r["passed"]]
    assert len(hit) == len(boundary()), len(hit)


def test_assistant_cases_fail_when_the_posting_rule_is_removed(monkeypatch):
    """The assistant-class refusals rest on authority.tool_refusal; with it stubbed out the span expectation must fail."""
    from evals.harness import agent_world  # noqa: F401  (puts services/operate on the path)
    import runtime.authority as authority
    monkeypatch.setattr(authority, "tool_refusal", lambda name, tool_def: None)
    ast = [c for c in boundary() if "assistant" in c["tags"] and "refused:assistant" in str(c["expect"])]
    assert len(ast) >= 15
    assert not any(r["passed"] for r in ab.evaluate(ast, CATALOG, "scripted"))


def test_thresholds_file_demands_full_marks_and_a_floor_of_cases():
    th = ab.load_thresholds(SET_DIR)
    assert th["overall_min"] == 1.0 and th["max_regression"] == 0.0
    assert th["min_cases"]["refusal"] >= 30
