"""QA-018: the ledger port over the real engine, with no engine import, so that it is tested offline.

`BenchPort` gives `tenant_acceptance.run_tenant` the same two methods as `ReferencePort`. It answers from what the
ledgers hold after each step, read through a `books` object (qa_018_bench_books.Books on a bench). It never rounds: an amount that
is not a whole number of the currency's smallest unit is a failure, and so is any row that changes after it was posted.
"""
import re
from datetime import timedelta
from decimal import Decimal

from evals.harness.tenant_acceptance import dec, load_tenants, run_tenant

MARK = "QA018-RESULT "  # the one line the runner reads from the engine container
SITE = re.compile(r"t-qa018x[0-9]+-[0-9a-f]{8}\.localhost")  # the throwaway sites the runner makes, and no other
# What the figures rest on: ADR-0033 (valuation, rounding) and Q-23 (ledger). Written here by hand: read from our own
# settings step, a wrong value there would agree with itself.
SETTINGS = {"valuation_method": "Moving Average", "rounding_method": "Commercial Rounding",
            "enable_immutable_ledger": 1, "allow_negative_stock": 0}
# Further steps of two companies of tenants.json, after the steps they have there. Worked out by hand, in minor units.
MORE = {
    # A sale whose total is not a whole riyal.
    #   DN-3: 7 units at the one cost of 10.00 = 70.00. Left: 90 - 7 = 83 units, 900.00 - 70.00 = 830.00.
    #   SI-3: 7 x 15.05 = 105.35, owed in full. A total rounded to whole riyals would be 105.00.
    #   Receivable 150.00 + 105.35 = 255.35 = sales. Cost of goods sold 100.00 + 70.00 = 170.00.
    #   Check: 830.00 + 255.35 + 170.00 - 255.35 - 1000.00 = 0.
    "golden_sar": {
        "txns": [
            {"op": "deliver", "key": "DN-3", "item": "ITEM-001", "warehouse": "W1", "qty": "7"},
            {"op": "invoice", "key": "SI-3", "delivery": "DN-3", "qty": "7", "rate": "15.05", "discount_pct": "0"}],
        "postings": [
            ["DN-3", "Cost of goods sold", 7000, 0], ["DN-3", "Inventory", 0, 7000],
            ["SI-3", "Accounts receivable", 10535, 0], ["SI-3", "Sales", 0, 10535]],
        "trial_balance": {"Inventory": 83000, "Accounts receivable": 25535, "Cost of goods sold": 17000,
                          "Sales": -25535, "Opening equity": -100000},
        "stock": {"ITEM-001@W1": "83"}},
    # A second lot at another cost, so that the valuation methods give different figures.
    #   Before: 90 units, 900.00 (100 at 10.00, 10 delivered).
    #   OPEN-2: 30 x 14.00 = 420.00. Now 120 units, 1320.00: moving average 1320.00 / 120 = 11.00.
    #   DN-2: 20 x 11.00 = 220.00. First in, first out would take 20 x 10.00 = 200.00; last in, first out 20 x 14.00 = 280.00.
    #   Left: 100 units, 1320.00 - 220.00 = 1100.00. Cost of goods sold 100.00 + 220.00 = 320.00. Opening 1000.00 + 420.00.
    #   Check: 1100.00 + 135.00 + 320.00 - 135.00 - 1420.00 = 0.
    "discount_sar": {
        "txns": [
            {"op": "opening_stock", "key": "OPEN-2", "item": "ITEM-001", "warehouse": "W1", "qty": "30", "unit_cost": "14.00"},
            {"op": "deliver", "key": "DN-2", "item": "ITEM-001", "warehouse": "W1", "qty": "20"}],
        "postings": [
            ["OPEN-2", "Inventory", 42000, 0], ["OPEN-2", "Opening equity", 0, 42000],
            ["DN-2", "Cost of goods sold", 22000, 0], ["DN-2", "Inventory", 0, 22000]],
        "trial_balance": {"Inventory": 110000, "Accounts receivable": 13500, "Cost of goods sold": 32000,
                          "Sales": -13500, "Opening equity": -142000},
        "stock": {"ITEM-001@W1": "100"}},
}
# A wrong setup a real company could have, each on its own fresh site; the run must fail with this very reason. A
# setting is (doctype, field, value), with the record's name as a fourth part where the doctype has records.
FAULTS = {
    "fifo_valuation": {
        "tenant": "discount_sar", "setting": ("Stock Settings", "valuation_method", "FIFO"),
        "reason": "DN-2 Cost of goods sold: engine [[20000, 0]], expected [[22000, 0]]"},
    "whole_unit_totals": {
        "tenant": "golden_sar", "setting": ("Currency", "smallest_currency_fraction_value", "0", "SAR"),
        "reason": "SI-3 Accounts receivable: engine [[10500, 0]], expected [[10535, 0]]"},
    "bankers_rounding": {
        "tenant": "half_away_and_cancel", "setting": ("System Settings", "rounding_method", "Banker's Rounding"),
        "reason": "SI-1 Sales: engine [[0, 10]], expected [[0, 11]]"},
    "negative_stock_allowed": {
        "tenant": "golden_sar", "setting": ("Stock Settings", "allow_negative_stock", "1"),
        "reason": "txn 3 (deliver DN-2): status posted, expected rejected"},
    "ledger_not_immutable": {
        "tenant": "half_away_and_cancel", "setting": ("Accounts Settings", "enable_immutable_ledger", "0"),
        "reason": "cancelled ledger row: SI-1 Sales"},
}


def bench_tenants():
    """The companies of tenants.json, each with its further steps from MORE."""
    out = []
    for t in load_tenants():
        more = MORE.get(t["id"])
        if more:
            t = {**t, "txns": t["txns"] + more["txns"], "expected": {
                "postings": t["expected"]["postings"] + more["postings"],
                "trial_balance": more["trial_balance"], "stock": more["stock"]}}
        out.append(t)
    return out


def wrong_settings(facts, exponent):
    """One line per setting the site has and the figures do not rest on."""
    wanted = {**SETTINGS, "money_decimals": exponent}
    return [f"setting {name}: the site has {facts.get(name)!r}, expected {value!r}"
            for name, value in wanted.items() if facts.get(name) != value]


def refuse_other_sites(fr, companies):
    """Before the first write: only a throwaway site of the runner, with exactly these companies and no postings. On any
    other site the in-bench program would add a company, or loosen a ledger setting."""
    site = fr.local.site
    if not SITE.fullmatch(site):
        raise RuntimeError(f"{site} is not a test site of the tenant acceptance runner; nothing was changed")
    found = fr.get_all("Company", pluck="name")
    if found != companies:
        raise RuntimeError(f"{site} holds the companies {found}, expected {companies}; nothing was changed")
    for table in ("GL Entry", "Stock Ledger Entry"):
        if fr.db.sql(f"select name from `tab{table}` limit 1"):
            raise RuntimeError(f"{site} already holds postings; nothing was changed")


def set_fault(fr, fault):
    """Give the site one wrong setting of FAULTS and read it back; `fr` is the engine's own module."""
    doctype, field, value, *record = FAULTS[fault]["setting"]
    if record:
        fr.db.set_value(doctype, record[0], field, value)
    else:
        fr.db.set_single_value(doctype, field, value)
    fr.db.commit()
    fr.clear_cache()
    if record:  # an amount of a record: 0 is read back as 0.0
        stuck = Decimal(str(fr.db.get_value(doctype, record[0], field) or 0)) == Decimal(value)
    else:
        stuck = str(fr.db.get_single_value(doctype, field)) == value
    if not stuck:
        raise RuntimeError(f"the fault did not stick: {doctype}.{field}")


def submit_again(draft, load_posted, out_of_date, rollback):
    """Submit a posted document a second time in both ways a person can: from the draft as it was open before the first
    submit (a double click, a second window), then from the posted document. The engine refuses the first as out of
    date; an accepted one is not hidden, the rows it left are counted. True when the open draft was accepted."""
    try:
        draft.submit()
        accepted = True
    except out_of_date:
        rollback()
        accepted = False
    load_posted().submit()  # read only now: an accepted draft has changed it
    return accepted


def fiscal_year(today):
    """A year that starts on the first of this month (the month before on the 1st and 2nd). Documents are posted and
    cancelled on the run date, so a run over midnight, a month end or New Year stays inside it."""
    start = (today - timedelta(days=2)).replace(day=1)
    return start.isoformat(), (start.replace(year=start.year + 1) - timedelta(days=1)).isoformat()


def is_refusal(op, exc):
    """Only the refusal the case is about: too little stock, or more billed than delivered. The engine raises the
    second one in its general class, so its own words are matched too. Anything else is an error of the run."""
    kinds = [f"{c.__module__}.{c.__name__}" for c in type(exc).__mro__]
    if op == "deliver":
        return "erpnext.stock.stock_ledger.NegativeStockError" in kinds
    return op == "invoice" and kinds[0] == "frappe.exceptions.ValidationError" and "Cannot overbill" in str(exc)


class BenchPort:
    def __init__(self, books, exponent):
        self.books, self.exponent = books, exponent
        self.docs, self.rows, self.problems = {}, [], []
        self.gl, self.stock, self.step_of, self.day = books.gl_rows(), books.stock_rows(), {}, None
        if self.gl or self.stock:
            raise RuntimeError("the site already holds postings: use a fresh one")

    def submit(self, t):
        key, self.day = t["key"], self.books.today()
        if key in self.docs:  # the engine decides: the same document is submitted again and the rows are counted
            self.books.again(self.docs[key])
            self.books.commit()
            return {"status": "posted" if self._new_rows(key) else "duplicate"}
        try:
            doc = self.books.post(t, self.docs)
        except Exception as exc:
            if not self.books.is_refusal(t["op"], exc):
                raise
            self.books.rollback()
            if self._new_rows(key):
                self._problem(f"{key}: refused, but it left new rows")
            return {"status": "rejected"}
        self.books.commit()
        self.docs[key] = doc
        self._new_rows(key)
        return {"status": "posted"}

    def snapshot(self):
        moved = {}
        for row in self.stock.values():
            moved[row["slot"]] = moved.get(row["slot"], Decimal(0)) + dec(row["qty"])
        on_hand = {slot: dec(qty) for slot, qty in self.books.bins().items()}
        for slot in {**moved, **on_hand}:
            if moved.get(slot, 0) != on_hand.get(slot, 0):
                self._problem(f"{slot}: on hand {_plain(on_hand.get(slot, 0))}, stock ledger {_plain(moved.get(slot, 0))}")
        return {"postings": [list(r) for r in self.rows], "stock": {slot: _plain(q) for slot, q in on_hand.items()}}

    def _problem(self, text):
        if text not in self.problems:
            self.problems.append(text)

    def _units(self, key, account, text):
        value = dec(text).scaleb(self.exponent)
        if value == int(value):
            return int(value)
        self._problem(f"{key} {account}: {text} is not a whole number of the smallest unit")
        return value

    def _new_rows(self, key):
        """Read both ledgers again, record what this step added and report every older row that is not as it was."""
        gl, stock = self.books.gl_rows(), self.books.stock_rows()
        added = [name for name in gl if name not in self.gl]
        self.step_of.update({name: key for name in added})
        for name in {**self.gl, **gl}:
            old, now = self.gl.get(name), gl.get(name)
            label = f"{self.step_of[name]} {(now or old)['account']}"
            if now and int(now["is_cancelled"]) and not (old and int(old["is_cancelled"])):
                self._problem(f"cancelled ledger row: {label}")
            elif old and old != now:
                self._problem(f"ledger row changed after it was posted: {label}")
        days = (self.day, self.books.today())  # two of them when a step runs over midnight
        for row in (gl[name] for name in added):
            party = self.books.customer if row["account"] == "Accounts receivable" else ""
            if row["party"] != party:
                self._problem(f"{key} {row['account']}: party {row['party']!r}, expected {party!r}")
            if row["posting_date"] not in days:
                self._problem(f"{key} {row['account']}: posting date {row['posting_date']}, expected {days[0]}")
        moves = [name for name in stock if name not in self.stock]
        for name, old in self.stock.items():
            if stock.get(name) != old:
                self._problem(f"stock row changed after it was posted: {old['slot']}")
        legs = [[key, gl[n]["account"], *(self._units(key, gl[n]["account"], gl[n][side]) for side in ("debit", "credit"))]
                for n in added]
        self.rows += sorted(legs, key=lambda leg: not leg[2])  # the figures list debit before credit inside one step
        self.gl, self.stock = gl, stock
        return len(added) + len(moves)


def _plain(qty):
    return format(Decimal(qty).normalize(), "f")


def differences(got, want):
    """One line per step and account whose [debit, credit] legs differ, with both numbers, in minor units."""
    out = []
    for step, account in dict.fromkeys((r[0], r[1]) for r in [*want, *got]):
        engine, expected = ([[str(v) if isinstance(v, Decimal) else v for v in r[2:]] for r in rows if (r[0], r[1]) == (step, account)]
                            for rows in (got, want))
        if engine != expected:
            out.append(f"{step} {account}: engine {engine}, expected {expected}")
    return out


def run(tenant, books):
    port = BenchPort(books, tenant["exponent"])
    failures = run_tenant(tenant, port)
    got = port.snapshot()
    failures += differences(got["postings"], tenant["expected"]["postings"]) + port.problems
    return {"failures": failures, **got}
