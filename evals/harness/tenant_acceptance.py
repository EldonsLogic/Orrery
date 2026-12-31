"""QA-018: automatic acceptance test per configured tenant. Scripted transactions in, expected ledger postings out.

Each tenant in evals/sets/tenant_acceptance/tenants.json carries scripted transactions and expected postings, trial
balance and stock, all written by hand in integer minor units from the golden path spec (BPL-028). A ledger port
receives the transactions; the runner compares status, every posting row in order, the trial balance and the stock.
Offline, deterministic, no model, no floats. `ReferencePort` is a pure-Decimal reference ledger (half away from
zero, moving average) that stands in for the engine offline. It is no evidence about the real engine; seeded faults
prove the runner catches drift. The real engine answers the same two methods (`submit`, `snapshot`) in
evals/harness/tenant_bench, which runs in CI.

  python3 -m evals.harness.tenant_acceptance   # prints the report as JSON; exit 1 on any failure
"""
import json
import os
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TENANTS_PATH = os.path.join(REPO, "evals", "sets", "tenant_acceptance", "tenants.json")
FAULTS = ("drift", "double_post", "unbalanced", "no_stock_move", "oversell", "half_even", "cancel_not_mirrored")


def load_tenants(path=TENANTS_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["tenants"]


def dec(value):
    """Exact Decimal from a string or int; floats and bools are refused."""
    if isinstance(value, (float, bool)):
        raise ValueError("float_or_bool")
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise ValueError("not_a_number")


def round_minor(x, fault=None):
    """Round a Decimal count of minor units to an integer. Half away from zero (magnitude), spec section 2."""
    if fault == "half_even":
        return int(x.quantize(Decimal(1)))  # default ROUND_HALF_EVEN
    sign = -1 if x < 0 else 1
    return sign * int(abs(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))


class ReferencePort:
    def __init__(self, exponent, fault=None):
        if fault is not None and fault not in FAULTS:
            raise ValueError("unknown fault")
        self.scale = Decimal(10) ** exponent
        self.fault = fault
        self.rows, self.keys = [], {}
        self.stock = {}   # (item, warehouse) -> [qty Decimal, value minor int]
        self.deliveries, self.invoices = {}, {}  # key -> {...}

    def _post(self, ref, legs):
        for acct, dr, cr in legs:
            self.rows.append([ref, acct, dr, cr])

    def submit(self, t):
        key, op = t["key"], t["op"]
        if key in self.keys and not (self.fault == "double_post" and op == "deliver"):
            return {"status": "duplicate"}
        try:
            status = getattr(self, "_" + op)(t)
        except (KeyError, ValueError, AttributeError):
            return {"status": "rejected"}
        if status == "posted":
            self.keys[key] = True
        return {"status": status}

    def _opening_stock(self, t):
        qty, cost = dec(t["qty"]), dec(t["unit_cost"])
        if qty <= 0 or cost < 0:
            raise ValueError("bad")
        value = round_minor(qty * cost * self.scale, self.fault)
        held = self.stock.setdefault((t["item"], t["warehouse"]), [Decimal(0), 0])
        held[0], held[1] = held[0] + qty, held[1] + value  # a later lot joins the first: one average cost
        self._post(t["key"], [("Inventory", value, 0), ("Opening equity", 0, value)])
        return "posted"

    def _deliver(self, t):
        slot = self.stock[(t["item"], t["warehouse"])]
        qty = dec(t["qty"])
        if qty <= 0 or (qty > slot[0] and self.fault != "oversell"):
            raise ValueError("insufficient")
        cost = round_minor(Decimal(slot[1]) * qty / slot[0], self.fault)
        if self.fault == "drift":
            cost += 1
        if self.fault != "no_stock_move":
            slot[0] -= qty
            slot[1] -= cost
        self.deliveries[t["key"]] = {"qty": qty, "invoiced": Decimal(0)}
        legs = [("Cost of goods sold", cost, 0), ("Inventory", 0, cost)]
        if self.fault == "unbalanced":
            legs[1] = ("Inventory", 0, cost - 1)
        self._post(t["key"], legs)
        return "posted"

    def _invoice(self, t):
        d = self.deliveries[t["delivery"]]
        qty = dec(t["qty"])
        if qty <= 0 or d["invoiced"] + qty > d["qty"]:
            raise ValueError("over_invoiced")
        pct = dec(t["discount_pct"])
        if not 0 <= pct < 100:
            raise ValueError("bad_discount")
        net = round_minor(qty * dec(t["rate"]) * (100 - pct) / 100 * self.scale, self.fault)
        d["invoiced"] += qty
        self.invoices[t["key"]] = net
        self._post(t["key"], [("Accounts receivable", net, 0), ("Sales", 0, net)])
        return "posted"

    def _cancel_invoice(self, t):
        net = self.invoices.pop(t["ref"])  # correcting entry, never an edit of history
        if self.fault == "cancel_not_mirrored":
            net -= 1
        self._post(t["key"], [("Sales", net, 0), ("Accounts receivable", 0, net)])
        return "posted"

    def snapshot(self):
        return {"postings": [list(r) for r in self.rows],
                "stock": {f"{i}@{w}": format(q.normalize(), "f") for (i, w), (q, _) in self.stock.items()}}


def trial_balance(rows):
    tb = {}
    for _, acct, dr, cr in rows:
        tb[acct] = tb.get(acct, 0) + dr - cr
    return tb


def run_tenant(tenant, port):
    """Returns a list of failure strings; empty means the tenant passed."""
    fails = []
    for i, t in enumerate(tenant["txns"]):
        got = port.submit(t)["status"]
        want = t.get("expect", "posted")
        if got != want:
            fails.append(f"txn {i} ({t['op']} {t['key']}): status {got}, expected {want}")
    snap, exp = port.snapshot(), tenant["expected"]
    if snap["postings"] != exp["postings"]:
        fails.append("postings differ from expected")
    if sum(r[2] for r in snap["postings"]) != sum(r[3] for r in snap["postings"]):
        fails.append("ledger does not balance")
    tb = {k: v for k, v in trial_balance(snap["postings"]).items()}
    if tb != exp["trial_balance"]:
        fails.append("trial balance differs from expected")
    if snap["stock"] != exp["stock"]:
        fails.append("stock differs from expected")
    return fails


def run_all(tenants=None, fault=None):
    tenants = tenants if tenants is not None else load_tenants()
    return {t["id"]: run_tenant(t, ReferencePort(t["exponent"], fault)) for t in tenants}


def score():
    clean = run_all()
    faults = {f: run_all(fault=f) for f in FAULTS}
    undetected = [f for f, r in faults.items() if not any(r.values())]
    return {"clean_failures": {k: v for k, v in clean.items() if v}, "undetected_faults": undetected,
            "tenants": len(clean), "faults": len(FAULTS)}


def main():
    s = score()
    print(json.dumps(s, ensure_ascii=False, indent=2))
    return 0 if not s["clean_failures"] and not s["undetected_faults"] else 1


if __name__ == "__main__":
    sys.exit(main())
