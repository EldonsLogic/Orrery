"""WEB-062: the figures of the practice company agree with its month. Expected totals are worked out here from the month's
own lines, not with the code under test."""
from __future__ import annotations

import json
import sys
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

import pytest

from studio_testlib import REPO

for _sub in ("services/discovery", "services/discovery/templates"):
    if str(REPO / _sub) not in sys.path:
        sys.path.append(str(REPO / _sub))

from jsonschema import Draft202012Validator  # noqa: E402

from services.datasets.plan_month import sample_month  # noqa: E402
from services.studio.practice import PracticeError, figures as figures_mod  # noqa: E402
from test_practice import digest_of, plan as any_plan, practise, release, small_month  # noqa: E402
from services.studio.server import ENGINE_NAME  # noqa: E402
from instantiate import instantiate  # noqa: E402
from interview.apply_answers import apply_answers  # noqa: E402

TEMPLATE = REPO / "services/discovery/templates/trading-distribution/blueprint.template.json"
SCHEMA = json.loads((REPO / "contracts/report-routes.schema.json").read_text(encoding="utf-8"))
COMPANIES = [("ae", "AED", False), ("ae", "AED", True), ("sa", "SAR", False), ("sa", "SAR", True),
             ("eg", "EGP", False), ("eg", "EGP", True), ("qa", "QAR", False)]   # VAT in Qatar is not modelled


@lru_cache(maxsize=None)
def _made(country, currency, vat, answers=()):
    company = {"name_en": "Al Noor Trading", "name_ar": "النور للتجارة", "country": country, "currency": currency,
               "branches": 2, "vat_registered": vat}
    if country == "sa" and vat:
        company["vat_number"] = "300000000000003"
    done = apply_answers(instantiate(TEMPLATE, company, now="2026-12-24T00:00:00Z"),
                         {"q_sales_order_threshold": "75000", "q_sales_approver": "owner", **dict(answers)})
    return json.dumps(done.blueprint), json.dumps(sample_month(done.blueprint))


def made(*args):
    plan, month = _made(*args)
    return json.loads(plan), json.loads(month)


def cents(value, currency) -> Decimal:
    """Rounded once, in the smallest coin of the books: 0.001 in four currencies, 0.01 in the others."""
    return value.quantize(Decimal("0.001" if currency in ("KWD", "BHD", "OMR", "JOD") else "0.01"), rounding=ROUND_HALF_UP)


def totals(month, kind) -> dict:
    """id -> (net, vat) of one kind of invoice, from its lines."""
    rate, included = Decimal(month["tax"]["rate"]), month["prices_include_vat"]
    out = {}
    for doc in month["documents"][kind]:
        total = sum(Decimal(ln["quantity"]) * Decimal(ln["unit_price"]) for ln in doc["lines"])
        tax = cents(total - total / (1 + rate) if included else total * rate, month["currency"])
        out[doc["id"]] = (total - tax, tax) if included else (total, tax)
    return out


def expected(month, waiting: set) -> dict:
    sales, bills = totals(month, "sales_invoice"), totals(month, "purchase_invoice")
    entered = {i: t for i, t in sales.items() if i not in waiting}

    def paid(invoices):
        return sum((Decimal(p["amount"]) for p in month["documents"]["payment"] if p["id"] not in waiting and p["against"] in invoices), Decimal(0))
    return {"input_vat": sum((v for i, (_, v) in bills.items() if i not in waiting), Decimal(0)),
            "sales": sum((n for n, _ in entered.values()), Decimal(0)),
            "sales_waiting": sum((n for i, (n, _) in sales.items() if i in waiting), Decimal(0)),
            "sales_all": sum(n for n, _ in sales.values()),
            "output_vat": sum((v for _, v in entered.values()), Decimal(0)),
            "receivables": sum((n + v for n, v in entered.values()), Decimal(0)) - paid(entered),
            "purchases": sum((n for i, (n, _) in bills.items() if i not in waiting), Decimal(0)),
            "purchases_all": sum(n for n, _ in bills.values()),
            "payables": sum((n + v for i, (n, v) in bills.items() if i not in waiting), Decimal(0)) - paid(bills)}


def figures(plan, month, released=()):
    return figures_mod.figures(plan, month, released, approved_digest=digest_of(plan))


GOODS = {"part_delivered", "delivered", "received", "invoiced"}   # what an order can be past its approval


def by_metric(rows) -> dict:
    return {r["metric_id"]: r["value"] for r in rows}


def check_agreement(plan, month, released):
    out = figures(plan, month, released)
    shown = practise(plan, month) if not released else release(plan, month, list(released))
    rows = {r["metric"]: r for r in shown["month"]["rows"]}
    waiting = {h["id"] for h in shown["held"]}
    want = expected(month, waiting)
    homes = out["departments"]["homes"]
    sales, purchasing, accounting = (by_metric(homes[d]["figures"]) for d in ("sales", "purchasing", "accounting"))
    metric = "sales.revenue_net" if out["vatRegistered"] else "sales.revenue"
    kpis = {k["id"]: k["value"] for k in out["home"]["kpis"]}

    assert out["waiting"] == len(shown["held"]) == kpis["awaiting_approval"]["count"] == len(out["home"]["approvals"])
    assert sum(a["count"] for h in homes.values() for a in h["attention"]) == len(shown["held"])
    # sales: Home = sales department = report = entered invoices; with the waiting ones it is the month's row
    assert Decimal(kpis["sales_month"]["amount"]) == want["sales"] == Decimal(sales[metric])
    assert Decimal(sales.get("sales.waiting", "0")) == want["sales_waiting"]
    home_waiting = next(k for k in out["home"]["kpis"] if k["id"] == "sales_month").get("waiting", {"amount": "0"})
    assert Decimal(home_waiting["amount"]) == want["sales_waiting"]
    assert Decimal(kpis["sales_month"]["amount"]) + Decimal(home_waiting["amount"]) == Decimal(rows["sales_net"]["expected"])
    for home in homes.values():   # which state a document has is worked out in test_practice_progress.py
        for record in home["recent"]:
            order = record["entity"] in ("sales_order", "purchase_order")
            assert (record["state"] == "waiting") is (record["id"] in waiting)
            assert record["state"] in ({"waiting", "approved", "no_approval", *GOODS} if order else {"waiting", "submitted", "recorded", "part_paid", "paid"})
            assert record["state"] != "approved" or record["id"] in released
    assert want["sales"] + want["sales_waiting"] == want["sales_all"] == Decimal(rows["sales_net"]["expected"])
    overview = by_metric(out["reports"]["results"]["sales_overview"]["rows"])
    assert overview[metric] == sales[metric] and overview["sales.order_count"] == sales["sales.order_count"]
    # what customers owe = invoices less payments
    assert Decimal(kpis["receivables"]["amount"]) == want["receivables"] == Decimal(accounting["finance.receivables_outstanding"])
    aging = by_metric(out["reports"]["results"]["receivables_aging"]["rows"])
    assert aging["finance.receivables_total"] == accounting["finance.receivables_outstanding"]
    # purchases and what is owed to suppliers
    assert Decimal(purchasing["purchasing.spend"]) == want["purchases"]
    assert want["purchases"] + Decimal(purchasing.get("purchasing.waiting", "0")) == want["purchases_all"]
    assert want["purchases_all"] == Decimal(rows["purchases_net"]["expected"])
    assert purchasing["finance.payables_outstanding"] == accounting["finance.payables_outstanding"]
    assert Decimal(accounting["finance.payables_outstanding"]) == want["payables"]
    if out["vatRegistered"]:
        assert Decimal(accounting["vat.output_vat"]) == want["output_vat"]
        vat = {k: Decimal(v) for k, v in by_metric(out["reports"]["results"]["vat_summary"]["rows"]).items()}
        assert vat == {"vat.output_vat": want["output_vat"], "vat.input_vat": want["input_vat"], "vat.net_payable": want["output_vat"] - want["input_vat"]}
    # what waits has a figure only while something waits
    assert ("sales.waiting" in sales, "purchasing.waiting" in purchasing) == (want["sales_waiting"] > 0, want["purchases"] < want["purchases_all"])
    # once nothing of a kind waits, the entered figure is the month's own "actual"
    kinds = {h["kind"] for h in shown["held"]}
    if "sales_invoice" not in kinds:
        assert Decimal(rows["sales_net"]["actual"]) == want["sales"]
    if not kinds & {"sales_invoice", "payment_in"}:
        assert Decimal(rows["receivables"]["actual"]) == want["receivables"]
    if not kinds & {"purchase_invoice", "payment_out"}:
        assert Decimal(rows["payables"]["actual"]) == want["payables"]
    if out["vatRegistered"] and "sales_invoice" not in kinds:
        assert Decimal(rows["vat_output"]["actual"]) == want["output_vat"]
    return out, shown


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_figures_agree_with_the_month_before_and_after_release(country, currency, vat):
    plan, month = made(country, currency, vat)
    out, shown = check_agreement(plan, month, [])
    assert out["currency"] == currency and out["vatRegistered"] is vat
    held = [h["id"] for h in shown["held"]]
    check_agreement(plan, month, [h["id"] for h in shown["held"] if h["kind"] in ("sales_invoice", "purchase_invoice")][:3])
    after, _ = check_agreement(plan, month, held)
    assert after["waiting"] == 0 and after["home"]["approvals"] == []
    assert not any(h["attention"] for h in after["departments"]["homes"].values())


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_shapes_are_those_of_the_read_routes(country, currency, vat):
    out = figures(*made(country, currency, vat))

    def valid(name, value):
        Draft202012Validator({"$ref": f"#/$defs/{name}", "$defs": SCHEMA["$defs"]}).validate(value)

    valid("reportsList", {"reports": out["reports"]["reports"]})
    for result in out["reports"]["results"].values():
        valid("runResult", result)
    valid("departmentsList", {"departments": out["departments"]["departments"]})
    for home in out["departments"]["homes"].values():
        valid("departmentHome", home)
    assert ("vat_summary" in out["reports"]["results"]) is vat
    assert any(k.startswith("vat.") for k in by_metric(out["departments"]["homes"]["accounting"]["figures"])) is vat
    assert out["standIn"] is True and out["realSystemBuilt"] is False


@pytest.mark.parametrize("vat", [True, False])
def test_every_amount_has_a_name_that_says_which_side_of_vat_it_is_on(vat):
    words = [json.loads((REPO / f"web/app/messages/{lang}.json").read_text(encoding="utf-8"))["practiceHome"]["metrics"] for lang in ("en", "ar")]
    out, seen = figures(*made("ae", "AED", vat)), {}
    for part in (*(h["figures"] for h in out["departments"]["homes"].values()), *(r["rows"] for r in out["reports"]["results"].values())):
        seen.update({r["metric_id"]: r["label_key"].split(".")[1:] for r in part})
    said = [{metric: names[group][name] for metric, (group, name) in seen.items()} for names in words]
    both = {"sales.waiting", "purchasing.spend", "purchasing.waiting", "finance.receivables_outstanding", "finance.payables_outstanding",
            "finance.receivables_total", "finance.payables_total"}
    assert both < set(seen)
    assert {m for m, text in said[0].items() if "VAT" in text} == ({*both, "sales.revenue_net", *(m for m in seen if m.startswith("vat."))} if vat else set())
    assert {m for m, text in said[1].items() if "ضريبة" in text} == {m for m, text in said[0].items() if "VAT" in text}


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_what_waits_stands_beside_vat_and_the_amounts_owed(country, currency, vat):
    plan, month = made(country, currency, vat)
    held = [h["id"] for h in practise(plan, month)["held"]]
    for released in ([], ["INV-0003", "BILL-0002"], held):
        out, waiting = figures(plan, month, released), set(held) - set(released)
        sales, bills = ([t for i, t in totals(month, kind).items() if i in waiting] for kind in ("sales_invoice", "purchase_invoice"))
        owed = {"receivables": sum((n + v for n, v in sales), Decimal(0)), "payables": sum((n + v for n, v in bills), Decimal(0))}
        want = {**{f"finance.{k}_{end}": n for k, n in owed.items() for end in ("outstanding", "total")},
                "vat.output_vat": sum((v for _, v in sales), Decimal(0)), "vat.input_vat": sum((v for _, v in bills), Decimal(0))}
        want = {k: n for k, n in want.items() if n}
        seen = {}
        for part, shown in ((out["departments"], {d: h["figures"] for d, h in out["departments"]["homes"].items()}),
                            (out["reports"], {i: r["rows"] for i, r in out["reports"]["results"].items()})):
            for place, beside in part["waiting"].items():
                assert beside and set(beside) <= {f["metric_id"] for f in shown[place]}   # only beside a figure that is there
                assert {k: Decimal(v) for k, v in beside.items()} == {k: want[k] for k in beside}
                seen.update(beside)
        assert set(seen) == set(want)
        assert "vat.net_payable" not in seen
        kpi = next(k for k in out["home"]["kpis"] if k["id"] == "receivables")
        assert Decimal(kpi.get("waiting", {"amount": 0})["amount"]) == owed["receivables"] and ("waiting" in kpi) is bool(owed["receivables"])


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_home_and_the_practice_page_say_by_one_sum_what_customers_owe_in_the_end(country, currency, vat):
    plan, month = made(country, currency, vat)
    held = [h["id"] for h in practise(plan, month)["held"]]
    payments = {p["id"]: Decimal(p["amount"]) for p in month["documents"]["payment"] if p["against"] in totals(month, "sales_invoice")}
    invoices = sum(n + v for n, v in totals(month, "sales_invoice").values())
    seen = set()
    for released in ([], [i for i in held if i not in payments], [i for i in held if i != "PAY-0001"], held):
        month_page, home = release(plan, month, released)["month"], figures(plan, month, released)["home"]
        kpi = next(k for k in home["kpis"] if k["id"] == "receivables")
        waits = sum(a for i, a in payments.items() if i not in released)
        assert kpi.get("after") == month_page.get("owed") and ("after" in kpi) is bool(waits)   # nothing to explain once no payment waits
        if waits:
            said = {k: Decimal(v) for k, v in kpi["after"].items()}
            shown = Decimal(kpi["value"]["amount"]) + Decimal(kpi.get("waiting", {"amount": "0"})["amount"])
            assert said == {"sum": shown, "less": waits, "rest": invoices - sum(payments.values())} and shown - waits == said["rest"]
            assert said["rest"] == next(Decimal(r["expected"]) for r in month_page["rows"] if r["metric"] == "receivables")
            assert Decimal(home["cash"]["waiting"]["in"]["amount"]) == waits if "cash" in home else True
        seen.add(bool(waits))
    assert seen == {True, False} and "PAY-0001" in payments


def test_vat_in_the_price_is_taken_out_of_sales():
    plan, month = made("ae", "AED", True, (("q_prices_include_vat", True),))
    assert month["prices_include_vat"] is True
    check_agreement(plan, month, [h["id"] for h in practise(plan, month)["held"]])


def test_a_company_without_quotes_has_the_same_figures():
    """The one "no" of the interview that leaves a type of record out of this plan. Plans without the others are cut by hand."""
    def released(*answers):
        plan, month = made("ae", "AED", False, answers)
        out = figures(plan, month, [h["id"] for h in release(plan, month, [])["held"]])
        return {e["id"] for e in plan["entities"]}, {k: out[k] for k in ("home", "reports", "departments")}
    (every, before), (fewer, after) = released(), released(("q_quotes", False))
    assert every - fewer == {"sales_quote", "sales_quote_line"} and before == after


@pytest.mark.parametrize("gone,absent", [
    (("sales_order",), "sales.order_count"), (("purchase_order",), "purchasing.order_count"),
    (("purchase_invoice",), "purchasing.spend"), (("payment",), "finance.money_received")])
def test_a_part_the_plan_leaves_out_is_absent_never_zero(gone, absent):
    """The module's own parts, on a plan cut by hand: `release` is not asked, so the cut needs no consistent plan."""
    from services.studio.practice import figures as module

    plan, month = made("ae", "AED", False)
    plan["entities"] = [e for e in plan["entities"] if e["id"] not in gone]
    books = module._Books(*[made("ae", "AED", False)[0], month, {"held": []}])
    books.has = {e["id"] for e in plan["entities"]}
    metrics = {r["metric_id"] for found in module._department_figures(books).values() for r in found}
    assert absent not in metrics
    assert all(r["metric_id"] != absent for report in module._reports(books, plan)["results"].values() for r in report["rows"])


@pytest.mark.parametrize("gone,vat", [((), {"output_vat", "input_vat", "net_payable"}), (("purchase_invoice",), {"output_vat"}),
                                      (("sales_invoice",), {"input_vat"}), (("sales_invoice", "purchase_invoice"), set())])
def test_departments_and_the_vat_report_show_vat_by_one_rule(gone, vat):
    plan, month = made("ae", "AED", True)
    books = figures_mod._Books(plan, month, {"held": []})
    books.has = books.has - set(gone)
    report = by_metric(figures_mod._reports(books, plan)["results"].get("vat_summary", {"rows": []})["rows"])
    accounting = by_metric(figures_mod._department_figures(books).get("accounting", []))
    assert set(report) == {"vat." + v for v in vat}
    assert {k: v for k, v in accounting.items() if k.startswith("vat.")} == {k: v for k, v in report.items() if k != "vat.net_payable"}


def test_the_plan_and_the_month_are_read_once(monkeypatch):
    """Whoever changes them while the answer is made changes nothing in it, and the digest that goes out is the approved one."""
    from services.studio import practice
    plan, month = made("ae", "AED", True)
    digest, want = digest_of(plan), figures(plan, month, ["INV-0003"])
    real = practice.run_month

    def meanwhile(*args):
        out = real(*args)
        plan["company"]["legalName"]["en"], month["documents"]["sales_invoice"][0]["lines"][0]["quantity"] = "Another", "999"
        return out
    for module in (practice, figures_mod):
        monkeypatch.setattr(module, "run_month", meanwhile, raising=False)
    assert figures_mod.figures(plan, month, (i for i in ["INV-0003"]), approved_digest=digest) == want
    assert want["planDigest"] == digest


def test_released_may_be_given_once():
    plan, month = made("ae", "AED", False)
    waiting = [h["id"] for h in practise(plan, month)["held"]]
    out = figures(plan, month, iter(waiting))
    assert out == figures(plan, month, waiting) and "approved" in json.dumps(out["departments"])


@pytest.mark.parametrize("amount,refused", [("1200.00", False), ("1200.01", True)])
def test_an_invoice_paid_with_more_than_it_is_refused(amount, refused):
    """INV-1 is 1,200.00. One cent more would show as money the company owes its customer."""
    plan, month = any_plan(), small_month()
    for invoice in month["documents"]["sales_invoice"]:
        invoice["branch"] = "hq"
    month["documents"]["payment"][0]["amount"] = amount
    if not refused:
        assert figures(plan, month, ["INV-1", "PAY-1"])["waiting"] == 4
        return
    with pytest.raises(PracticeError) as stopped:
        figures(plan, month, ["INV-1", "PAY-1"])
    assert (stopped.value.code, stopped.value.where) == ("PRACTICE-MONTH", "month: more paid than owed")


def test_no_figure_the_month_cannot_give():
    plan, month = made("ae", "AED", False)
    out = figures(plan, month)
    text = json.dumps(out)
    for never in ("trend", "change", "overdue", "revenue_by", "order_list"):
        assert never not in text


def test_the_same_input_gives_the_same_answer_and_changes_nothing():
    plan, month = made("sa", "SAR", True)
    before = json.dumps([plan, month])
    assert figures(plan, month) == figures(plan, month)
    assert json.dumps([plan, month]) == before


def test_an_id_that_does_not_wait_is_refused():
    plan, month = made("ae", "AED", False)
    with pytest.raises(PracticeError) as stopped:
        figures(plan, month, ["INV-9999"])
    assert stopped.value.code == "PRACTICE-RELEASE"


def test_no_engine_name_and_amounts_are_text():
    out = figures(*made("eg", "EGP", True))
    assert not ENGINE_NAME.search(json.dumps(out, ensure_ascii=False))
    for kpi in out["home"]["kpis"]:
        assert "count" in kpi["value"] or isinstance(kpi["value"]["amount"], str)


def test_figures_of_a_plan_that_is_not_the_approved_one_are_refused():
    plan, month = made("ae", "AED", False)
    for digest in (digest_of(any_plan()), None, ""):
        with pytest.raises(PracticeError, match="PRACTICE-PLAN"):
            figures_mod.figures(plan, month, approved_digest=digest)
    with pytest.raises(TypeError):
        figures_mod.figures(plan, month)
