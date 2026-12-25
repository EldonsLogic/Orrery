"""A saved report of one branch on the report screens (OPR-008, ADR-0168 item 12, route contract 0.3.0): the figures are
that branch's, the answer names it, and a report whose branch is not known is not listed."""
import json

import pytest
from rr_support import REPORT, call, inv, make_deps, world  # noqa: F401
from test_contract import check

RIYADH = {"ar": "الرياض", "en": "Riyadh"}
PLACES = [{"id": "riyadh", "kind": "branch", "labels": RIYADH}]
SAVED = {**REPORT, "id": "riyadh_sales", "filters": [{"field": "branch_id", "type": "select", "default": "riyadh"}]}
RUN = {"report_id": "riyadh_sales", "period": "2026-11", "as_of": "2026-11-21"}


@pytest.fixture
def held(world):  # noqa: F811
    first, second = inv(1, total="70.00"), inv(2, total="30.00")
    first["data"]["branch_id"], second["data"]["branch_id"] = "riyadh", "jeddah"
    world.events["t_acme"], world.reports["t_acme"] = [first, second], [REPORT, SAVED]
    world.setup["t_acme"]["locations"] = PLACES
    return world


def ids(res):
    return [r["id"] for r in json.loads(res.body)["reports"]]


def run(deps, body=RUN):
    return call(deps, "POST", "/v1/reports/run", body=json.dumps(body).encode())


def test_the_screen_gets_the_figures_of_the_branch_and_its_name(make_deps, held):  # noqa: F811
    deps = make_deps()
    listed = call(deps)
    assert ids(listed) == ["monthly_sales", "riyadh_sales"]
    check(json.loads(listed.body), "reportsList")
    got = json.loads(run(deps).body)
    check(got, "runResult")
    assert got["branch"] == RIYADH and [r["value"] for r in got["rows"]] == ["70.00", 1]
    assert "branch_id" not in json.dumps(got)
    whole = json.loads(run(deps, {**RUN, "report_id": "monthly_sales"}).body)
    assert "branch" not in whole and whole["rows"][0]["value"] == "100.00"


@pytest.mark.parametrize("places", [None, [], [{**PLACES[0], "id": "jeddah"}], [{**PLACES[0], "kind": "warehouse"}]])
def test_a_report_whose_branch_is_not_known_is_not_listed_and_not_run(make_deps, held, places):  # noqa: F811
    held.setup["t_acme"]["locations"] = places
    deps = make_deps()
    assert ids(call(deps)) == ["monthly_sales"]
    res = run(deps)
    assert res.status == 403 and json.loads(res.body) == {"code": "RPT-005"} and held.loads == 0


def test_a_branch_that_leaves_the_setup_during_the_call_gives_no_figure(make_deps, held):  # noqa: F811
    """Whenever it leaves: the setup is read for the rights, for the list, for the name and for the figures."""
    with_it, reads = held.setup["t_acme"], []
    without = {**with_it, "locations": []}
    for gone in ({2, 3, 4}, {3, 4}, {4}, {3}):  # the last one: it was back when the figures were made
        reads.clear()
        res = run(make_deps(blueprint=lambda t: reads.append(t) or (without if len(reads) in gone else with_it)))
        assert res.status == 403 and json.loads(res.body) == {"code": "RPT-005"}, gone
    assert run(make_deps(blueprint=lambda t: with_it)).status == 200


def test_a_report_with_a_figure_that_is_not_counted_per_branch_is_not_listed(make_deps, held):  # noqa: F811
    held.reports["t_acme"] = [{**SAVED, "metrics": [{"ref": "sales.revenue"}, {"ref": "finance.receivables_outstanding"}]}]
    assert ids(call(make_deps())) == []


@pytest.mark.parametrize("other", [{"visibleToRoles": ["accountant"]}, {"metrics": [{"ref": "sales.pipeline"}]}])
def test_branches_that_cannot_be_read_refuse_the_call_only_where_a_report_needs_them(make_deps, held, other):  # noqa: F811
    """A report that is not open to the person does not show itself by an error either."""
    held.setup["t_acme"]["locations"] = [{"id": "riyadh", "kind": "branch"}]  # without a name
    deps = make_deps()
    assert call(deps).status == 500 and run(deps).status == 500
    for reports in ([REPORT], [REPORT, {**SAVED, **other}]):
        held.reports["t_acme"] = reports
        assert ids(call(deps)) == ["monthly_sales"]
    assert run(deps).status == 403
