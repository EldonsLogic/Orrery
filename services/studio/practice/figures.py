"""The figures of the practice company (WEB-062): what Home, Reports and Departments show for an approved plan.

Code only, from the same month and the same release as the practice page. A document counts once it is entered in the books
(an order: once it no longer waits); what waits for a person is given separately. Amounts are exact decimals as text, in the
plan's currency. The report and department parts have the shapes of contracts/report-routes.md, the home part those of the
web home port. What those shapes have no place for travels beside them: `tables` (columns, each with its unit, and rows; a cell of
the unit "name" is an id of `names`), `without`, the plan's reports that have no figures, and `waiting`, what waits for a person beside
a figure. A part the plan leaves out is absent. Every figure comes along for every role: any use outside the demo must filter by role
(`visibleToRoles`).
The only words here come from the plan and the month; the rest are keys the web app translates."""
from __future__ import annotations

from functools import cached_property

from . import approved_plan, closed
from .bank import WORDS, count_money, money_table
from .build import STAND_IN, checked_output, make_tools
from .month import ORDERS, _need, check_month, owed_after, run_month
from .splits import LIST, branch_names, late_count, split_tables
from .stock import count_stock, low_table, stock_table
from simulator.money import minor_to_str  # type: ignore  # noqa: E402

DEPARTMENT_ROLES = {"sales": ("owner", "general_manager", "branch_sales_manager", "sales_rep", "accountant"),
                    "purchasing": ("owner", "general_manager", "purchasing_officer", "accountant"),
                    "inventory": ("owner", "general_manager", "warehouse_keeper", "purchasing_officer"),
                    "accounting": ("owner", "general_manager", "accountant")}
DEPARTMENT_OF = {"sales_order": "sales", "sales_invoice": "sales", "purchase_order": "purchasing",
                 "purchase_invoice": "purchasing", "payment_in": "accounting", "payment_out": "accounting"}
QUEUE = {"sales_order": "orders_to_approve", "sales_invoice": "sales_invoices_waiting", "purchase_order": "pos_to_approve",
         "purchase_invoice": "bills_waiting", "payment_in": "receipts_waiting", "payment_out": "payments_waiting"}
STOCK_ENTITIES = ("stock_transfer", "delivery_note", "purchase_receipt")   # any of them: the plan keeps stock
RECENT = 5
# Money that is before VAT, or includes it: in a company with VAT its name says which.
SAYS_VAT = {"sales.waiting", "purchasing.spend", "purchasing.waiting", "finance.receivables_outstanding", "finance.payables_outstanding",
            "finance.receivables_total", "finance.payables_total"}


class _Books:
    """One month after a release: every document with whether it is entered."""

    def __init__(self, plan: dict, month: dict, result: dict):
        sample = check_month(month, plan)
        self.docs, self.currency, self.period = sample.docs, sample.currency, sample.period
        self.held = result["held"]
        waiting = {h["id"] for h in self.held}
        self.entered = {i for i in self.docs if i not in waiting}
        self.has = {e["id"] for e in plan["entities"]}
        self.vat = plan["compliance"]["vat"]["registered"] is True
        self.released = set(result.get("released", ()))
        self.source = plan, sample.month, sample, waiting

    @cached_property
    def stock(self):
        """What lies in the warehouses; None when the month keeps no stock."""
        plan, month, sample, waiting = self.source
        return count_stock(month, sample, waiting, make_tools(plan))

    @cached_property
    def money(self):
        """What is in the bank and the cash box; None when the month has none."""
        return count_money(*self.source)

    def text(self, minor: int) -> str:
        return minor_to_str(minor, self.currency)

    def of(self, kind: str, entered: bool = True) -> list:
        return [(i, d) for i, d in self.docs.items() if d["kind"] == kind and (i in self.entered) == entered]

    def net(self, kind: str, entered: bool = True) -> int:
        return sum(d["total"] - d["vat"] for _, d in self.of(kind, entered))

    def tax(self, kind: str) -> int:
        return sum(d["vat"] for _, d in self.of(kind))

    def open(self, invoice_kind: str, payment_kind: str) -> dict:
        """Entered invoice -> what is still owed on it: less the entered payments against it. A payment lowers what is owed once its
        invoice is entered."""
        left = {i: d["total"] for i, d in self.of(invoice_kind)}
        for _, d in self.of(payment_kind):
            if d["against"] in left:
                left[d["against"]] -= d["total"]
        _need(min(left.values(), default=0) >= 0, "more paid than owed")
        return left

    def owed(self, invoice_kind: str, payment_kind: str) -> int:
        return sum(self.open(invoice_kind, payment_kind).values())


def _money(books: _Books, metric: str, minor: int, month_figure: bool = True) -> dict:
    basis = {"period": books.period[1][:7]} if month_figure else {"as_of": books.period[1]}
    label = "metrics." + metric + ("_vat" if books.vat and metric in SAYS_VAT else "")
    return {"metric_id": metric, "label_key": label, "unit": "money", "currency": books.currency,
            "value": books.text(minor), "basis": basis}


def _count(books: _Books, metric: str, number: int, month_figure: bool = True) -> dict:
    basis = {"period": books.period[1][:7]} if month_figure else {"as_of": books.period[1]}
    return {"metric_id": metric, "label_key": "metrics." + metric, "unit": "count", "currency": None, "value": number, "basis": basis}


def _sales_metric(books: _Books) -> str:
    """Sales are before VAT, as in the month's own row; without VAT the plain name says the same figure."""
    return "sales.revenue_net" if books.vat else "sales.revenue"


def _beside(books: _Books, shown) -> dict:
    """Of these figures (metric ids) the ones with something waiting beside them -> that amount: the VAT, or for money owed the whole
    amount, of the invoices that wait for a person. A payment that waits is not taken off."""
    out = {}
    for kind, owed, vat in (("sales_invoice", "receivables", "vat.output_vat"), ("purchase_invoice", "payables", "vat.input_vat")):
        waiting = [d for _, d in books.of(kind, False)]
        total = sum(d["total"] for d in waiting)
        out.update({f"finance.{owed}_outstanding": total, f"finance.{owed}_total": total, vat: sum(d["vat"] for d in waiting)})
    return {metric: books.text(out[metric]) for metric in shown if out.get(metric)}


def _vat(books: _Books) -> dict:
    """The VAT of the entered invoices, for the plan's report and the department alike: each side the plan has invoices of, and what
    is left to pay once it has both."""
    sides = (("vat.output_vat", "sales_invoice"), ("vat.input_vat", "purchase_invoice"))
    out = {metric: books.tax(kind) for metric, kind in sides if books.vat and kind in books.has}
    return {**out, "vat.net_payable": out["vat.output_vat"] - out["vat.input_vat"]} if len(out) == len(sides) else out


def _stock_figures(books: _Books) -> list:
    """The value at cost price without VAT (the sum of the table's rows) and the number of items in stock, for the plan's report and the
    department alike."""
    stock = books.stock
    if stock is None:
        return []
    value = [_money(books, "inventory.stock_value", sum(stock.values.values()), False)] if stock.values else []
    return value + [_count(books, "inventory.items_in_stock", sum(1 for n in stock.totals.values() if n), False)]


def _department_figures(books: _Books) -> dict:
    """Department id -> its figures, only for the parts the plan has."""
    out: dict = {}
    has = books.has
    if "sales_invoice" in has:
        figures = [_money(books, _sales_metric(books), books.net("sales_invoice"))]
        if books.of("sales_invoice", False):
            figures.append(_money(books, "sales.waiting", books.net("sales_invoice", False)))
        figures.append(_count(books, "sales.invoice_count", len(books.of("sales_invoice"))))
        if "sales_order" in has:
            figures.append(_count(books, "sales.order_count", len(books.of("sales_order"))))
        out["sales"] = figures
    if "purchase_invoice" in has or "purchase_order" in has:
        figures = []
        if "purchase_invoice" in has:
            figures.append(_money(books, "purchasing.spend", books.net("purchase_invoice")))
            if books.of("purchase_invoice", False):
                figures.append(_money(books, "purchasing.waiting", books.net("purchase_invoice", False)))
            figures.append(_money(books, "finance.payables_outstanding", books.owed("purchase_invoice", "payment_out"), False))
        if "purchase_order" in has:
            figures.append(_count(books, "purchasing.order_count", len(books.of("purchase_order"))))
        out["purchasing"] = figures
    if "item" in has and has.intersection(STOCK_ENTITIES):
        out["inventory"] = _stock_figures(books)
        if books.stock and books.stock.low is not None:
            out["inventory"].append(_count(books, "inventory.low_stock_items", len(books.stock.low), False))
    if "sales_invoice" in has or "purchase_invoice" in has:
        figures = []
        if "sales_invoice" in has:
            figures.append(_money(books, "finance.receivables_outstanding", books.owed("sales_invoice", "payment_in"), False))
        if "purchase_invoice" in has:
            figures.append(_money(books, "finance.payables_outstanding", books.owed("purchase_invoice", "payment_out"), False))
        if "payment" in has:
            figures.append(_money(books, "finance.money_received", sum(d["total"] for _, d in books.of("payment_in"))))
        figures += [_money(books, metric, minor) for metric, minor in _vat(books).items() if metric != "vat.net_payable"]
        if books.money:
            figures.append(_money(books, "finance.cash_position", sum(books.money.balance.values()), False))
        out["accounting"] = figures
    return out


def _state(document: str, kind: str, waiting: set, released: set) -> str:
    """An order is never entered in the books: a person approved it, or the plan asks no one."""
    if document in waiting:
        return "waiting"
    if kind in ORDERS:
        return "approved" if document in released else "no_approval"
    return "entered"


def _departments(books: _Books, plan: dict, released: set) -> dict:
    roles = {r["id"] for r in plan["roles"]}
    figures = _department_figures(books)
    waiting = {h["id"] for h in books.held}
    homes = {}
    for dept in DEPARTMENT_ROLES:
        if dept not in figures:
            continue
        mine = [(i, d) for i, d in books.docs.items() if DEPARTMENT_OF[d["kind"]] == dept]
        attention = []
        for kind, key in QUEUE.items():
            count = sum(1 for h in books.held if h["kind"] == kind)
            if count and DEPARTMENT_OF[kind] == dept:
                attention.append({"key": key, "entity": "payment" if kind.startswith("payment") else kind, "count": count})
        recent = []
        for i, d in sorted(mine, key=lambda pair: (pair[1]["date"], pair[0]), reverse=True)[:RECENT]:
            state = _state(i, d["kind"], waiting, released)
            entity = "payment" if d["kind"].startswith("payment") else d["kind"]
            recent.append({"entity": entity, "id": i, "title": i, "state": state, "state_key": state})
        homes[dept] = {"id": dept, "visibleToRoles": [r for r in DEPARTMENT_ROLES[dept] if r in roles],
                       "figures": figures[dept], "attention": attention, "quick": [], "recent": recent}
    tables = {"accounting": [money_table(books.money, books.period[0], books.text)]} if books.money and "accounting" in homes else {}
    if "inventory" in homes and books.stock and (low := low_table(books.stock)):
        tables["inventory"] = low
    waiting = {dept: beside for dept in homes if (beside := _beside(books, [f["metric_id"] for f in figures[dept]]))}
    return {"departments": list(homes), "homes": homes, "tables": tables, "waiting": waiting}


def _values(books: _Books, ref: str) -> list:
    """The figures that answer one metric of the plan's report; none when the month can't give it."""
    has = books.has
    if ref == "sales.revenue" and "sales_invoice" in has:
        rows = [_money(books, _sales_metric(books), books.net("sales_invoice"))]
        if books.of("sales_invoice", False):
            rows.append(_money(books, "sales.waiting", books.net("sales_invoice", False)))
        return rows
    if ref in ("sales.order_count", LIST) and "sales_order" in has:
        return [_count(books, "sales.order_count", len(books.of("sales_order")))]
    if ref == "finance.receivables_aging" and "sales_invoice" in has:   # the total; who owes it and until when is in the tables
        return [_money(books, "finance.receivables_total", books.owed("sales_invoice", "payment_in"), False)]
    if ref == "finance.payables_aging" and "purchase_invoice" in has:
        return [_money(books, "finance.payables_total", books.owed("purchase_invoice", "payment_out"), False)]
    if ref in (vat := _vat(books)):
        return [_money(books, ref, vat[ref])]
    if ref == "stock.on_hand_by_warehouse":
        return _stock_figures(books)
    return []


def _tables(books: _Books, ref: str) -> list:
    """The tables that answer one metric of the plan's report."""
    if ref == "stock.on_hand_by_warehouse" and books.stock:
        return [*low_table(books.stock), stock_table(books.stock, books.text)]
    waiting = set(books.docs) - books.entered
    return split_tables(books, ref, lambda document, kind: _state(document, kind, waiting, books.released))


def _names(books: _Books, tables: list) -> dict:
    """The names, in both languages, of the ids these tables hold."""
    plan, month, *_ = books.source
    parts = [*({r["id"]: {k: r["name"][k] for k in ("en", "ar")} for r in month[part]} for part in ("customers", "suppliers", "items")),
             books.stock.places if books.stock else {}, branch_names(plan), WORDS]
    known = {i: dict(name) for part in parts for i, name in part.items()}
    _need(len(known) == sum(map(len, parts)), "one id for two names")
    used = {row[n] for t in tables for n, c in enumerate(t["columns"]) if c["unit"] == "name" for row in t["rows"]}
    return {i: name for i, name in known.items() if i in used}


def _reports(books: _Books, plan: dict) -> dict:
    """The plan's own reports, with the metrics the month can answer; a report with none is only named in `without`. The demo's one
    visitor looks at the whole company, so none is hidden by role; each keeps the roles the plan gives it."""
    definitions, results, tables, without = [], {}, {}, []
    for report in plan["reports"]:
        metrics, rows = [], []
        labels = {k: report["labels"][k][:200] for k in ("ar", "en")}
        for metric in report["metrics"]:
            for figure in _values(books, metric["ref"]):
                display = "table" if report["kind"] == "report" else "kpi"
                params = dict(figure["basis"], **({"currency": figure["currency"]} if figure["currency"] else {}))
                metrics.append({"ref": figure["metric_id"], "display": display})
                rows.append({**{k: figure[k] for k in ("metric_id", "label_key", "unit", "currency", "value")},
                             "display": display, "params": params, "watermark": 0})
        if not rows:
            without.append(labels)
        else:
            definitions.append({"id": report["id"], "kind": report["kind"], "labels": labels, "metrics": metrics,
                                "visibleToRoles": list(report["visibleToRoles"])})
            results[report["id"]] = {"report_id": report["id"], "labels": labels, "rows": rows}
            beside = [t for metric in report["metrics"] for t in _tables(books, metric["ref"])]
            if beside:
                tables[report["id"]] = beside
    waiting = {i: beside for i, r in results.items() if (beside := _beside(books, [row["metric_id"] for row in r["rows"]]))}
    return {"reports": definitions, "results": results, "tables": tables, "without": without, "waiting": waiting}


def _home(books: _Books) -> dict:
    def money(minor):
        return {"amount": books.text(minor), "currency": books.currency}

    kpis = []
    if "sales_invoice" in books.has:
        kpis = [{"id": "sales_month", "value": money(books.net("sales_invoice"))},
                {"id": "receivables", "value": money(books.owed("sales_invoice", "payment_in"))}]
        waiting = books.of("sales_invoice", False)
        if waiting:   # beside what is entered, so that a first visit does not read as no sales
            kpis[0]["waiting"] = money(books.net("sales_invoice", False))
            kpis[1]["waiting"] = money(sum(d["total"] for _, d in waiting))
        if late := late_count(books, "finance.receivables_aging"):   # absent when nothing is late
            kpis[1]["overdue"] = late
        if after := owed_after(books.source[2], books.source[3]):
            kpis[1]["after"] = after
    kpis.append({"id": "awaiting_approval", "value": {"count": len(books.held)}})
    cash = {}
    if books.money:   # beside the kpis: the page takes three of them and no more
        waits = {side: money(minor) for side, minor in books.money.waits.items()}
        cash = {"cash": {"value": money(sum(books.money.balance.values())), **{a: money(minor) for a, minor in books.money.balance.items()},
                         **({"waiting": waits} if waits else {}), "madeUp": True}}
    return {"asOf": books.period[1], "kpis": kpis, **cash,
            "approvals": [{"id": h["id"], "kind": h["kind"], "ref": h["id"], "party": h["partyName"],
                           "amount": {"amount": h["amount"], "currency": h["currency"]}, "reason": h["reason"]} for h in books.held]}


def figures(plan: dict, month: dict, released=(), *, approved_digest: str) -> dict:
    """`month` is the sample month of the plan, `released` the ids a person has approved so far and `approved_digest` the digest
    of the plan the owner approved. Raises PracticeError."""
    with closed():
        checked, digest = approved_plan(plan, approved_digest)
        sample = check_month(month, checked)
        _, held, released = run_month(checked, sample, make_tools(checked), digest, list(released))   # the release of the practice page
        books = _Books(checked, sample.month, {"held": held, "released": released})
        reports, departments = _reports(books, checked), _departments(books, checked, set(released))
        return checked_output({**STAND_IN, "planDigest": digest, "currency": books.currency, "vatRegistered": books.vat,
                               "period": {"period": books.period[1][:7], "as_of": books.period[1]}, "waiting": len(books.held),
                               "home": _home(books), "reports": reports, "departments": departments,
                               "names": _names(books, [t for part in (reports, departments) for found in part["tables"].values() for t in found])})
