"""OPR-004, a file in a call and the one role of an agent together: the refusal of a file reads the same for a person and for
the agent of that person. What either of the two is refused before the file is the answer instead. Made-up data."""
import dataclasses
import itertools

import pytest
from authz_world import args_for
from test_authorize_agent_role import AGENT, TASK
from test_authorize_agent_view import PLACES, bare, first_no, world
from test_authorize_files import rows, update  # noqa: F401 (a fixture)

FILE = ("invalid_arguments", {"fields": ["/invoice_scan"], "reason": "file"}, "file_unproven")


@pytest.fixture
def w(bp, tmp_path):
    """The accountant edits purchase invoices. Of the others one hides the file field, one the page of a paper, and one may
    edit them in a branch only."""
    bp = bare(bp)
    may = {r["id"]: r["permissions"] for r in bp["roles"]}
    next(p for p in may["purchasing_officer"] if p["entity"] == "purchase_invoice")["hiddenFields"] = ["invoice_scan"]
    may["branch_sales_manager"].append({"entity": "purchase_invoice", "actions": ["read", "create", "update"]})
    return world(bp, tmp_path / "w", "accountant", agent="accountant")


@pytest.fixture
def papers(rows):  # noqa: F811
    """`rows` of test_authorize_files.py on this file's plan; the auditor may not see the page of a paper."""
    for tools in (rows.tools, rows.plans["t-a"].tools):
        for tool in tools:
            if tool["entity"] == "purchase_invoice":
                tool["field_access"]["hidden_by_role"]["auditor"] = ["papers.page"]
    rows.service = rows.make_service(rows.tools)
    return rows


def heard(w, verb, args, **kw):
    """What the caller hears of a refusal, and the word for the audit."""
    r = w.call("rep", f"purchase_invoice.{verb}", args, **kw)
    return r["error"]["code"], r["error"]["details"], w.audit.records[-1]["denied_by"]


def calls(w):
    new = args_for(w.tool("purchase_invoice.create"), PLACES)
    yield "create", {**new, "invoice_scan": "FILE-1"}
    yield "create", {**new, "papers": [{"scan": "FILE-1"}]}
    yield "update", update(invoice_scan="FILE-1")
    for sent in ([{"scan": "FILE-1", "page": 2}], [{"page": 2}], [{}], []):
        yield "update", update(papers=sent)
    yield "update", {**update(invoice_scan="FILE-1"), "id": "NOPE"}


def test_for_every_pair_of_roles_the_refusal_of_a_file_reads_as_for_the_person(papers):
    w, seen = papers, set()
    for mine, other in itertools.permutations([r["id"] for r in w.bp["roles"]], 2):
        w.access._agent_task = lambda *a, role=mine: dataclasses.replace(TASK, role=role)
        for verb, args in calls(w):
            w.member("rep", mine)
            alone = heard(w, verb, args)
            w.member("rep", mine, other)
            person, agent = heard(w, verb, args), heard(w, verb, args, **AGENT)
            assert agent == (alone, person)[first_no(alone[2], person[2])], (mine, other, verb, args)
            seen |= {(alone[2], person[2])}
    assert w.data.calls == []
    assert {("file_unproven", x) for x in ("file_unproven", "field_hidden", "rows_incomplete", "scope_conflict")} <= seen
    assert {("role", "file_unproven"), ("record", "record")} <= seen


def test_the_agent_hears_of_the_file_what_its_person_hears(w):
    edit = update(invoice_scan="FILE-1")
    assert heard(w, "update", edit) == heard(w, "update", edit, **AGENT) == FILE


def test_a_file_field_that_another_role_of_the_person_hides_is_not_named_to_the_agent(w):
    w.member("rep", "accountant", "purchasing_officer")
    edit = update(invoice_scan="FILE-1")
    person, agent = heard(w, "update", edit), heard(w, "update", edit, **AGENT)
    assert agent == person and "reason" not in agent[1] and "invoice_scan" not in str(agent)


def test_a_role_that_may_not_edit_says_nothing_of_the_file(w):
    w.member("rep", "sales_rep", "accountant")
    w.access._agent_task = lambda *a: TASK
    edit = update(invoice_scan="FILE-1")
    assert heard(w, "update", edit) == FILE
    assert heard(w, "update", edit, **AGENT) == ("permission_denied", {}, "role")
