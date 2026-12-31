"""QA-018: offline checks of the tenant acceptance bench run (no Docker, no engine). The engine run itself is CI only."""
import ast
import json
import re
import subprocess
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals.harness import tenant_acceptance as ta
from evals.harness.tenant_bench import port, runner

REPO = Path(__file__).resolve().parents[2]
TENANTS = {t["id"]: t for t in ta.load_tenants()}
WORKFLOW = (REPO / ".github/workflows/tenant-acceptance-bench.yml").read_text(encoding="utf-8")
OVERLAY = (REPO / "evals/harness/tenant_bench/docker-compose.qa018-test.yml").read_text(encoding="utf-8")


DAY = "2026-12-30"


class Refused(Exception):
    pass


def ledger_row(account, debit="0", credit="0", party="", posting_date=DAY):
    return {"account": account, "debit": debit, "credit": credit, "is_cancelled": 0, "party": party,
            "posting_date": posting_date}


class Lots(ta.ReferencePort):
    """The reference ledger, which values by moving average; or, when asked, first in, first out."""

    def __init__(self, exponent, fifo=False):
        super().__init__(exponent)
        self.fifo, self.lots = fifo, []

    def _opening_stock(self, t):
        self.lots.append([ta.dec(t["qty"]), ta.dec(t["unit_cost"]) * self.scale])
        return super()._opening_stock(t)

    def _deliver(self, t):
        if not self.fifo:
            return super()._deliver(t)
        slot, left, cost = self.stock[(t["item"], t["warehouse"])], ta.dec(t["qty"]), Decimal(0)
        average = slot[1]
        for lot in self.lots:
            take = min(lot[0], left)
            lot[0], left, cost = lot[0] - take, left - take, cost + take * lot[1]
        slot[1] = cost * slot[0] / ta.dec(t["qty"])  # the value at which the reference takes out exactly this cost
        status = super()._deliver(t)
        slot[1] = average - int(cost)
        return status


class FakeBooks:
    """The reference ledger behind the same seam as the engine; a test changes one behaviour at a time."""
    customer = "Customer Ours"

    def __init__(self, tenant, fifo=False):
        self.ref, self.scale = Lots(tenant["exponent"], fifo), Decimal(10) ** tenant["exponent"]
        self.gl, self.stock, self.moves, self.commits, self.rollbacks = {}, {}, 0, 0, 0

    def _sync(self):
        for ref, account, debit, credit in self.ref.rows[len(self.gl):]:
            self.gl[f"GL-{len(self.gl):03d}"] = ledger_row(
                account, str(debit / self.scale), str(credit / self.scale),
                party=self.customer if account == "Accounts receivable" else "")
        for slot, (qty, _) in self.ref.stock.items():
            moved = qty - sum(Decimal(r["qty"]) for r in self.stock.values() if r["slot"] == "@".join(slot))
            if moved:
                self.stock[f"SLE-{len(self.stock):03d}"] = {"slot": "@".join(slot), "qty": str(moved), "is_cancelled": 0}

    def post(self, t, docs):
        if self.ref.submit(t)["status"] == "rejected":
            raise Refused(t["key"])
        self._sync()
        return ("Doc", t["key"])

    def is_refusal(self, op, exc):
        return isinstance(exc, Refused)

    def again(self, doc):
        pass

    def today(self):
        return DAY

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def gl_rows(self):
        return {k: dict(v) for k, v in self.gl.items()}

    def stock_rows(self):
        return {k: dict(v) for k, v in self.stock.items()}

    def bins(self):
        return {"@".join(slot): str(qty) for slot, (qty, _) in self.ref.stock.items()}


def run(tenant_id, books=None):
    tenant = TENANTS[tenant_id]
    return port.run(tenant, books or FakeBooks(tenant))


@pytest.mark.parametrize("tenant_id", TENANTS)
def test_the_reference_ledger_behind_the_port_matches_every_tenant(tenant_id):
    result = run(tenant_id)
    assert result["failures"] == [] and result["postings"] == TENANTS[tenant_id]["expected"]["postings"]


def test_a_company_left_on_first_in_first_out_fails_with_both_figures():
    tenant = TENANTS["discount_sar"]
    failures = run("discount_sar", FakeBooks(tenant, fifo=True))["failures"]
    assert port.FAULTS["fifo_valuation"]["reason"] in failures
    assert "DN-2 Inventory: engine [[0, 20000]], expected [[0, 22000]]" in failures
    assert not [f for f in failures if f.startswith(("OPEN", "DN-1", "SI-1"))], "one lot does not tell the methods apart"


def test_a_total_rounded_to_a_whole_riyal_fails():
    def whole(gl):
        row = next(r for r in gl.values() if r["debit"] == "105.35")
        row["debit"] = "105.00"
        gl["ROUND"] = ledger_row("Round Off - Q18", debit="0.35")
    failures = run("golden_sar", edit_row(FakeBooks(TENANTS["golden_sar"]), "SI-3", whole))["failures"]
    assert port.FAULTS["whole_unit_totals"]["reason"] in failures
    assert "SI-3 Round Off - Q18: engine [[35, 0]], expected []" in failures


def test_the_whole_unit_fault_takes_the_riyals_smallest_fraction_away():
    """0 makes the engine round totals to whole riyals; 0.01 is the good setting, and the site would then be no fault."""
    fault = port.FAULTS["whole_unit_totals"]
    assert fault["setting"] == ("Currency", "smallest_currency_fraction_value", "0", TENANTS[fault["tenant"]]["currency"])


def test_a_row_with_the_wrong_party_or_posting_date_fails():
    receivable = lambda gl: next(r for r in gl.values() if r["account"] == "Accounts receivable")  # noqa: E731
    sales = lambda gl: next(r for r in gl.values() if r["account"] == "Sales")  # noqa: E731
    for change, reason in (
            (lambda gl: receivable(gl).update(party="Customer Other"),
             "SI-1 Accounts receivable: party 'Customer Other', expected 'Customer Ours'"),
            (lambda gl: receivable(gl).update(party=""), "SI-1 Accounts receivable: party '', expected 'Customer Ours'"),
            (lambda gl: sales(gl).update(party="Customer Ours"), "SI-1 Sales: party 'Customer Ours', expected ''"),
            (lambda gl: sales(gl).update(posting_date="2026-12-29"),
             "SI-1 Sales: posting date 2026-12-29, expected 2026-12-30")):
        books = edit_row(FakeBooks(TENANTS["discount_sar"]), "SI-1", change)
        assert run("discount_sar", books)["failures"] == [reason]


def test_a_step_over_midnight_may_carry_either_date_and_no_other():
    for date, wrong in ((DAY, 0), ("2026-12-31", 0), ("2027-01-01", 1)):
        books = edit_row(FakeBooks(TENANTS["discount_sar"]), "SI-1",
                         lambda gl, d=date: next(r for r in gl.values() if r["account"] == "Sales").update(posting_date=d))
        books.today = lambda b=books: "2026-12-31" if any(r["account"] == "Sales" for r in b.gl.values()) else DAY
        late = [f for f in run("discount_sar", books)["failures"] if f.startswith("SI-1 Sales: posting date")]
        assert len(late) == wrong, date


@pytest.mark.parametrize("name, value", [
    ("valuation_method", "FIFO"), ("valuation_method", "FIFO, Moving Average"), ("rounding_method", "Banker's Rounding"),
    ("enable_immutable_ledger", 0), ("allow_negative_stock", 1), ("money_decimals", 3)])
def test_a_setting_the_figures_do_not_rest_on_fails_by_name(name, value):
    good = {**port.SETTINGS, "money_decimals": 2}
    assert port.wrong_settings(good, 2) == []
    failures = port.wrong_settings({**good, name: value}, 2)
    assert len(failures) == 1 and failures[0].startswith(f"setting {name}: the site has {value!r}")
    assert len(port.wrong_settings({}, 2)) == 5, "a setting that was not read back is no match"


def test_the_products_settings_step_and_the_hand_written_settings_agree():
    from provision_tenant_site import LEDGER_SETTINGS
    assert {field: value for _, field, value in LEDGER_SETTINGS} == {
        k: str(v) for k, v in port.SETTINGS.items() if k != "allow_negative_stock"}


def test_an_unknown_exception_is_an_error_and_never_rejected():
    books = FakeBooks(TENANTS["golden_sar"])
    books.is_refusal = lambda op, exc: False
    with pytest.raises(Refused):  # DN-2 expects "rejected": a crash there must not be read as one
        run("golden_sar", books)


def test_a_duplicate_that_adds_a_ledger_or_a_stock_row_is_posted():
    for table in ("gl", "stock"):
        books = FakeBooks(TENANTS["golden_sar"])
        rows = {"gl": ledger_row("Sales"),
                "stock": {"slot": "ITEM-001@W1", "qty": "0", "is_cancelled": 0}}[table]
        books.again = lambda doc, b=books, t=table, r=rows: getattr(b, t).update({"EXTRA": r})
        assert "txn 2 (deliver DN-1): status posted, expected duplicate" in run("golden_sar", books)["failures"]


def test_a_refused_step_that_leaves_a_row_is_reported():
    books = FakeBooks(TENANTS["golden_sar"])
    row = ledger_row("Sales")
    books.rollback = lambda: books.gl.setdefault("LEFT", row)
    assert "DN-2: refused, but it left new rows" in run("golden_sar", books)["failures"]


def edit_row(books, step, change):
    """Change one ledger row as the engine would write it, right after the given step."""
    post = books.post

    def posted(t, docs):
        doc = post(t, docs)
        if t["key"] == step:
            change(books.gl)
        return doc
    books.post = posted
    return books


def test_an_amount_below_the_smallest_unit_fails_and_is_never_rounded():
    books = edit_row(FakeBooks(TENANTS["discount_sar"]), "SI-1", lambda gl: gl["GL-005"].update(credit="135.004"))
    result = run("discount_sar", books)
    assert "SI-1 Sales: 135.004 is not a whole number of the smallest unit" in result["failures"]
    assert ["SI-1", "Sales", 0, Decimal("13500.4")] in result["postings"]


def test_an_account_that_is_not_declared_shows_by_its_engine_name():
    books = edit_row(FakeBooks(TENANTS["discount_sar"]), "SI-1", lambda gl: gl["GL-005"].update(account="Round Off - Q18"))
    failures = run("discount_sar", books)["failures"]
    assert "SI-1 Round Off - Q18: engine [[0, 13500]], expected []" in failures
    assert "SI-1 Sales: engine [], expected [[0, 13500]]" in failures


def test_a_cancelled_a_changed_and_a_lost_ledger_row_each_fail():
    for change, reason in ((lambda gl: gl["GL-000"].update(is_cancelled=1), "cancelled ledger row: "),
                           (lambda gl: gl["GL-000"].update(debit="1"), "ledger row changed after it was posted: "),
                           (lambda gl: gl.pop("GL-000"), "ledger row changed after it was posted: ")):
        failures = run("discount_sar", edit_row(FakeBooks(TENANTS["discount_sar"]), "SI-1", change))["failures"]
        assert any(f.startswith(reason) for f in failures), failures


def test_stock_on_hand_that_differs_from_the_stock_ledger_fails():
    books = FakeBooks(TENANTS["discount_sar"])
    real = books.stock_rows
    books.stock_rows = lambda: {k: v for k, v in real().items() if k != "SLE-001"}
    assert "ITEM-001@W1: on hand 100, stock ledger 110" in run("discount_sar", books)["failures"]


def test_a_site_that_already_holds_postings_is_refused():
    books = FakeBooks(TENANTS["golden_sar"])
    books.gl["OLD"] = ledger_row("Sales", credit="1")
    with pytest.raises(RuntimeError, match="already holds postings"):
        run("golden_sar", books)


def engine_error(path, base=Exception):
    module, name = path.rsplit(".", 1)
    return type(name, (base,), {"__module__": module})


def test_only_the_refusal_a_case_is_about_counts():
    general = engine_error("frappe.exceptions.ValidationError")
    no_stock = engine_error("erpnext.stock.stock_ledger.NegativeStockError", general)
    overbill = general("<p>Cannot overbill for the following Items:</p>")
    assert port.is_refusal("deliver", no_stock("10 units needed")) and port.is_refusal("invoice", overbill)
    for op, exc in (("deliver", general("Customer is mandatory")), ("deliver", overbill),
                    ("invoice", general("Income Account is mandatory")), ("invoice", no_stock("Cannot overbill")),
                    ("invoice", KeyError("Cannot overbill")), ("opening_stock", no_stock("x"))):
        assert not port.is_refusal(op, exc), (op, exc)


@pytest.mark.parametrize("day", ["2026-12-31", "2027-01-01", "2028-02-29", "2028-03-02"])
def test_the_fiscal_year_holds_the_run_date_its_neighbours_and_the_next_months(day):
    from datetime import date, timedelta
    today = date.fromisoformat(day)
    start, end = (date.fromisoformat(d) for d in port.fiscal_year(today))
    assert start <= today - timedelta(days=1) and end >= today + timedelta(days=300)
    assert start.day == 1 and end + timedelta(days=1) == start.replace(year=start.year + 1)


class Mismatch(Exception):
    pass


class FakeEngine:
    """Just enough of the engine for the check of the site and the fault step."""

    def __init__(self, site="t-qa018x0-0123abcd.localhost", companies=(), postings=None, sticks=True):
        self.local, self.db = SimpleNamespace(site=site), self
        self.companies, self.postings, self.sticks = list(companies), postings, sticks
        self.writes, self.values = [], {}

    def get_all(self, doctype, **_):
        assert doctype == "Company"
        return list(self.companies)

    def sql(self, query):
        assert query.startswith("select ")
        return (("ROW",),) if self.postings and f"`tab{self.postings}`" in query else ()

    def set_single_value(self, doctype, field, value):
        self.set_value(doctype, None, field, value)

    def set_value(self, doctype, name, field, value):
        self.writes.append((doctype, name, field, value))
        self.values[doctype, name, field] = value if self.sticks else "5"

    def get_single_value(self, doctype, field):
        return self.values.get((doctype, None, field), "5")

    def get_value(self, doctype, name, field):
        return float(self.values.get((doctype, name, field), "5"))

    def commit(self):
        pass

    clear_cache = commit


def test_the_site_names_of_the_runner_are_the_only_ones_the_program_accepts():
    assert port.SITE.fullmatch(runner.rb._site_for_tenant_id("t_qa018x8_0123abcd"))
    for site in ("dev.localhost", "t-qa018x0-0123abcd.localhost.example.com", "t-other-0123abcd.localhost", ""):
        assert not port.SITE.fullmatch(site), site


COMPANY = "QA018 Trading"


@pytest.mark.parametrize("wrong", [
    {"site": "dev.localhost"}, {"companies": ["A Real Company"]}, {"companies": [COMPANY, "A Real Company"]},
    {"postings": "GL Entry"}, {"postings": "Stock Ledger Entry"}])
def test_a_site_that_is_not_a_fresh_test_site_is_refused(wrong):
    for companies in ([], [COMPANY]):  # before the company setup, and before the postings
        port.refuse_other_sites(FakeEngine(companies=companies), companies)
        engine = FakeEngine(**{"companies": companies, **wrong})
        with pytest.raises(RuntimeError, match="nothing was changed"):
            port.refuse_other_sites(engine, companies)
        assert engine.writes == []


@pytest.mark.parametrize("fault", port.FAULTS)
def test_every_fault_is_set_and_read_back(fault):
    doctype, field, value, *record = port.FAULTS[fault]["setting"]
    engine = FakeEngine()
    port.set_fault(engine, fault)
    assert engine.writes == [(doctype, record[0] if record else None, field, value)]
    with pytest.raises(RuntimeError, match="the fault did not stick"):
        port.set_fault(FakeEngine(sticks=False), fault)


@pytest.mark.parametrize("fault", port.FAULTS)
def test_a_fault_the_site_already_has_is_refused_because_it_would_prove_nothing(fault):
    """A site without the exact totals setting has the fraction 0 already: its red lines would not come from the fault."""
    doctype, field, value, *record = port.FAULTS[fault]["setting"]
    engine = FakeEngine()
    engine.values[doctype, record[0] if record else None, field] = value
    with pytest.raises(RuntimeError, match="the site already has the fault"):
        port.set_fault(engine, fault)
    assert engine.writes == []


def second_submit(draft_error=None):
    """What port.submit_again does, in order, and what it returns."""
    calls = []

    def draft():
        calls.append("open draft")
        if draft_error:
            raise draft_error

    def load_posted():
        calls.append("read again")
        return SimpleNamespace(submit=lambda: calls.append("posted document"))
    accepted = port.submit_again(SimpleNamespace(submit=draft), load_posted, Mismatch, lambda: calls.append("rollback"))
    return accepted, calls


def test_the_second_submit_uses_the_open_draft_and_then_the_posted_document():
    assert second_submit(Mismatch()) == (False, ["open draft", "rollback", "read again", "posted document"])
    assert second_submit() == (True, ["open draft", "read again", "posted document"]), "no rollback hides the rows of an accepted draft"
    with pytest.raises(KeyError):  # any other error is an error of the run
        second_submit(KeyError("x"))


def test_the_program_checks_the_site_first_and_keeps_the_draft_from_before_the_submit():
    """Read from its source: it imports the engine, so nothing under evals/ may load it (ADR-0080)."""
    tree = ast.parse(runner.ENGINE_PROGRAM.read_text(encoding="utf-8"))
    functions = {n.name: [ast.unparse(line) for line in n.body] for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert functions["setup"][0] == "port.refuse_other_sites(fr, [])"
    assert functions["run"][0] == "port.refuse_other_sites(fr, [COMPANY])"
    assert next(n.value.elts[0].value for n in tree.body if isinstance(n, ast.Assign) and "COMPANY" in ast.unparse(n)) == COMPANY
    post = "\n".join(functions["post"])
    steps = ["doc.insert(", "self.drafts[doc.doctype, doc.name] = self.fr.get_doc(doc.doctype, doc.name)", "doc.submit("]
    assert all(post.count(step) == 1 for step in steps) and sorted(steps, key=post.index) == steps
    assert "port.submit_again(self.drafts[doc], lambda: self.fr.get_doc(*doc), self.fr.TimestampMismatchError, self.rollback)" in \
        "\n".join(functions["again"])
    assert any("port.wrong_settings(before, " in line for line in functions["run"])


def test_the_program_turns_a_crash_into_an_error_and_never_into_a_clean_result():
    """Read from its source, as above. What a swallowed crash would hand on is refused by the judge, tested below."""
    tree = ast.parse(runner.ENGINE_PROGRAM.read_text(encoding="utf-8"))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    caught = [[ast.unparse(line) for line in n.body] for n in ast.walk(main) if isinstance(n, ast.ExceptHandler)]
    assert caught == [["result = {'error': traceback.format_exc()[-6000:]}"]]
    assert ast.unparse(main.body[-1]) == "return 1 if 'error' in result else 0"


def good_results():
    results = {name: json.loads(json.dumps(run(tenant))) for name, tenant, fault in runner.RUNS if fault is None}
    results.update({name: {"failures": [port.FAULTS[fault]["reason"]]} for name, _, fault in runner.RUNS if fault})
    return results


def test_the_judge_accepts_four_matching_tenants_and_every_fault_caught_by_name():
    assert [t for _, t, fault in runner.RUNS if fault is None] == list(TENANTS)
    assert {fault for *_, fault in runner.RUNS if fault} == set(port.FAULTS) and len(runner.RUNS) == 9
    assert runner.judge(good_results()) == []


@pytest.mark.parametrize("name", [r[0] for r in runner.RUNS])
def test_the_judge_fails_on_a_missing_a_crashed_and_a_wrong_result(name):
    fault = next(f for n, _, f in runner.RUNS if n == name)
    bad = [None, {"error": "Traceback"}, {}, {"failures": ["stock differs from expected"]}] + ([{"failures": []}] if fault else [])
    if fault:  # a crash is no catch, even when its text holds the reason
        bad.append({"error": port.FAULTS[fault]["reason"], "failures": [port.FAULTS[fault]["reason"]]})
    for result in bad:
        results = good_results()
        results[name] = result
        if result is None:
            del results[name]
        assert [p for p in runner.judge(results) if p.startswith(name + ":")], (name, result)


@pytest.mark.parametrize("name", TENANTS)
def test_a_clean_result_must_carry_the_books_it_stands_for(name):
    """An empty list of failures says nothing by itself: a run that fell over could leave one too."""
    good, expected = good_results(), TENANTS[name]["expected"]
    assert runner.judge(good) == []
    for part in ("postings", "trial_balance", "stock"):
        rows, empty = good[name][part], type(expected[part])()
        fewer = rows[:-1] if isinstance(rows, list) else dict(list(rows.items())[:-1])
        for broken in ({k: v for k, v in good[name].items() if k != part}, {**good[name], part: None},
                       {**good[name], part: empty}, {**good[name], part: fewer}):
            problems = runner.judge({**good, name: broken})
            assert len(problems) == 1 and problems[0].startswith(f"{name}: no failure reported, but {part} "), problems
    assert len(runner.judge({**good, name: {"failures": []}})) == 3


@pytest.mark.parametrize("rows", ["gl_rows", "stock_rows", "both"])
def test_a_ledger_query_that_returns_no_rows_is_never_clean(rows):
    books = FakeBooks(TENANTS["golden_sar"])
    for query in ("gl_rows", "stock_rows") if rows == "both" else (rows,):
        setattr(books, query, dict)
    result = json.loads(json.dumps(run("golden_sar", books)))
    assert result["failures"] and runner.judge({**good_results(), "golden_sar": result})
    if rows != "stock_rows":  # and not by the list of failures alone
        assert runner.judge({**good_results(), "golden_sar": {**result, "failures": []}})


def test_the_result_line_is_read_only_when_there_is_exactly_one():
    line = port.MARK + json.dumps({"failures": []})
    assert runner.read_result(f"noise\n{line}\n") == {"failures": []}
    for out in ("", "noise", f"{line}\n{line}", port.MARK + "{"):
        assert "error" in runner.read_result(out)


def fake_stack(monkeypatch, exec_output, provision=None):
    """runner.run() with every container call faked; returns the calls."""
    calls = []

    def compose(project, compose_file, env, *args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess([], 0, stdout=exec_output(args) if args[0] == "exec" else "", stderr="")
    monkeypatch.setattr(runner.rb, "BPL027_COMPOSE_FILE", runner.rb.BPL027_COMPOSE_FILE)
    monkeypatch.setattr(runner.rb, "_run_compose", compose)
    monkeypatch.setattr(runner.rb, "_wait_for_engine_ready", lambda *a: None)
    monkeypatch.setattr(runner.rb, "_failure_diagnostics", lambda *a: calls.append(("diagnostics",)))
    monkeypatch.setattr(runner.rb, "_provision_site", provision or (lambda *a: calls.append(("site", a[3], a[4]))))
    monkeypatch.setattr(runner.erp013, "_teardown", lambda *a: calls.append(("down",)))
    return calls


def test_a_run_uses_one_fresh_site_per_result_and_the_product_step_before_the_postings(monkeypatch, capsys):
    calls = fake_stack(monkeypatch, answers(good_results()))
    assert runner.run() == 0
    sites = [c[1] for c in calls if c[0] == "site"]
    assert len(set(sites)) == 9 and calls[-1] == ("down",) and ("diagnostics",) not in calls
    for site in sites:
        steps = ["ledger" if runner.LEDGER_SETTINGS_PY in c else "setup" if "setup" in c else "run"
                 for c in calls if c[0] == "exec" and site in c]
        assert steps == ["setup", "ledger", "run"], "company, then our own settings step, then the postings"
    assert runner.rb.BPL027_COMPOSE_FILE == runner.OVERLAY
    assert "9 of 9 as wanted" in capsys.readouterr().out


def test_a_failing_site_does_not_stop_the_others_and_the_stack_is_always_removed(monkeypatch):
    def broken(*args):
        raise RuntimeError("no site")
    calls = fake_stack(monkeypatch, lambda args: "", provision=broken)
    assert runner.run() == 1
    assert calls[-2:] == [("diagnostics",), ("down",)]


def answers(results):
    """What the program prints for each run, for fake_stack."""
    def output(args):
        if "run" not in args:
            return ""
        tenant, *fault = args[args.index("run") + 2:]
        name = next(n for n, t, f in runner.RUNS if (t, f) == (tenant, fault[0] if fault else None))
        return port.MARK + json.dumps(results[name])
    return output


@pytest.mark.parametrize("name", TENANTS)
def test_one_crashed_clean_site_fails_the_run(monkeypatch, capsys, name):
    """Every other site is as wanted, so only this one can turn the run red."""
    real = runner.run_site

    def one_crashes(project, env, tenant_id, tenant, fault):
        if (tenant, fault) == (name, None):
            raise RuntimeError("the site fell over")
        return real(project, env, tenant_id, tenant, fault)
    calls = fake_stack(monkeypatch, answers(good_results()))
    monkeypatch.setattr(runner, "run_site", one_crashes)
    assert runner.run() == 1 and calls[-1] == ("down",)
    out = capsys.readouterr().out
    assert "8 of 9 as wanted" in out and "the site fell over" in out


@pytest.mark.parametrize("name", TENANTS)
def test_a_clean_site_that_only_says_no_failures_fails_the_run(monkeypatch, capsys, name):
    """What a runner or a program that swallows a crash would hand on."""
    fake_stack(monkeypatch, answers({**good_results(), name: {"failures": []}}))
    assert runner.run() == 1
    assert "8 of 9 as wanted" in capsys.readouterr().out


def test_the_borrowed_engine_helpers_still_exist():
    proof = REPO / "apps/engine/change_engine/change_engine/proofs/phase0_bench_proof.py"
    names = {n.name for n in ast.parse(proof.read_text(encoding="utf-8")).body if hasattr(n, "name")}
    used = {a.name for n in ast.walk(ast.parse(runner.ENGINE_PROGRAM.read_text(encoding="utf-8")))
            if isinstance(n, ast.ImportFrom) and n.module == "change_engine.proofs.phase0_bench_proof" for a in n.names}
    assert used == {"_FrappeSiteContext", "_ensure_warehouse", "_find_account"} and used <= names
    for module, helpers in ((runner.rb, ("_run_compose", "_compose_env", "_provision_site", "_site_for_tenant_id", "redact",
                                         "_wait_for_engine_ready", "_failure_diagnostics", "_pick_free_port")),
                            (runner.erp013, ("_teardown", "install_signal_handlers", "signals_ignored"))):
        for helper in helpers:
            assert callable(getattr(module, helper)), helper


def test_the_overlay_mounts_the_evals_read_only_from_the_first_compose_files_folder():
    assert "- ../../../evals:/home/frappe/frappe-bench/platform-repo/evals:ro" in OVERLAY
    assert (runner.COMPOSE_FILE.parent / "../../../evals").resolve() == REPO / "evals"
    assert "$HOME/frappe-bench/platform-repo" in runner.IN_ENGINE


def test_the_workflow_runs_the_runner_on_its_own_paths_with_read_rights_only():
    for path in ("evals/harness/tenant_bench/**", "evals/harness/tenant_acceptance.py", "evals/sets/tenant_acceptance/**",
                 "apps/engine/**", "infra/dev/docker/**", "components/**", "scripts/provision_tenant_site.py",
                 ".github/workflows/tenant-acceptance-bench.yml"):
        assert f'- "{path}"' in WORKFLOW, path
    mounted = re.findall(r"- \.\./\.\./\.\./([\w-]+)", runner.COMPOSE_FILE.read_text(encoding="utf-8"))
    assert {"apps", "components"} <= set(mounted)
    for folder in mounted:
        assert re.search(rf'- "{folder}/', WORKFLOW), f"the engine mounts {folder}/, a change there must start the job"
    assert "run: python3 -m evals.harness.tenant_bench.runner" in WORKFLOW
    assert "schedule:" in WORKFLOW and "workflow_dispatch:" in WORKFLOW and "persist-credentials: false" in WORKFLOW
    assert re.search(r"permissions:\n  contents: read\n\njobs:", WORKFLOW) and "continue-on-error" not in WORKFLOW
    pins = re.compile(r"uses: (\S+@[0-9a-f]{40})")
    bench = (REPO / ".github/workflows/real-bench.yml").read_text(encoding="utf-8")
    assert pins.findall(WORKFLOW) and set(pins.findall(WORKFLOW)) <= set(pins.findall(bench))
