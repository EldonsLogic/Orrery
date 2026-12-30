"""QA-018: the ledger port over the real engine, with no engine import, so that it is tested offline.

`BenchPort` gives `tenant_acceptance.run_tenant` the same two methods as `ReferencePort`. It answers from what the
ledgers hold after each step, read through a `books` object (qa_018_bench_books.Books on a bench). It never rounds: an amount that
is not a whole number of the currency's smallest unit is a failure, and so is any row that changes after it was posted.
"""
from datetime import timedelta
from decimal import Decimal

from evals.harness.tenant_acceptance import dec, run_tenant

MARK = "QA018-RESULT "  # the one line the runner reads from the engine container
# A wrong setup a real company could have, each on its own fresh site; the run must fail with this very reason.
FAULTS = {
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
        self.gl, self.stock, self.step_of = books.gl_rows(), books.stock_rows(), {}
        if self.gl or self.stock:
            raise RuntimeError("the site already holds postings: use a fresh one")

    def submit(self, t):
        key = t["key"]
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
