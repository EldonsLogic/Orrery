"""The test month: a made-up month replayed on the stand-in through the plan's own tool list (QA-009).

The real simulator plans, runs and compares; this module checks the month, turns it into the simulator's rows and turns
the report into what a page shows. Postings the tool list keeps for a person stay held; `approved` posts exactly those."""
from __future__ import annotations

import copy
import re
from datetime import date
from decimal import ROUND_HALF_UP, Context, Decimal
from fractions import Fraction
from types import SimpleNamespace

from .build import STAND_IN, PracticeError, plain  # first: it sets the import path
from simulator import SimulatedPort, SimulatorError, review, simulate  # type: ignore
from simulator.compare import blocked_metrics, compare, expected_totals, metric_family  # type: ignore
from simulator.money import CTX, EXPONENT, MoneyError, localcontext, minor_to_str, parse_decimal, round_half_up, to_minor  # type: ignore
from build_state.errors import BuildStateError  # type: ignore

MAX_DOCS, MAX_LINES, MAX_ALL_LINES, MAX_NAMES, MAX_TEXT, MAX_DAYS = 200, 100, 1000, 500, 200, 31
MAX_POSTED = 10 ** 15                                         # minor units on one posted document; the simulator sums up to 10**18
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,63}")          # the tool list's own pattern for a record id
QUANTITY = re.compile(r"[0-9]{1,15}(\.[0-9]{1,3})?")
MONEY = re.compile(r"[0-9]{1,15}(\.[0-9]{1,2})?")
MONEY_3 = re.compile(r"[0-9]{1,15}(\.[0-9]{1,3})?")           # a payment in a currency with three decimals
RATE = re.compile(r"0(\.[0-9]{1,4})?")
PERCENT = re.compile(r"100(\.0{1,2})?|[0-9]{1,2}(\.[0-9]{1,2})?")
# Characters a name may not hold: control characters, line and paragraph separators, and the marks that turn text round.
UNSEEN = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")
TENANT, SOURCE = "t_practice", "sample"
ORDERS, INVOICES = ("sales_order", "purchase_order"), ("sales_invoice", "purchase_invoice")
OPS = {"gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b,
       "eq": lambda a, b: a == b, "neq": lambda a, b: a != b}
KIND_LABELS = {
    "sales_order": {"en": "Sales order", "ar": "أمر بيع"},
    "purchase_order": {"en": "Purchase order", "ar": "أمر شراء"},
    "sales_invoice": {"en": "Sales invoice", "ar": "فاتورة مبيعات"},
    "purchase_invoice": {"en": "Supplier invoice", "ar": "فاتورة مورد"},
    "payment_in": {"en": "Payment received", "ar": "دفعة مستلمة"},
    "payment_out": {"en": "Payment to a supplier", "ar": "دفعة لمورد"},
}
OPEN_LABELS = {"receivables": {"en": "Money customers owe", "ar": "مبالغ مستحقة على العملاء"},
               "payables": {"en": "Money owed to suppliers", "ar": "مبالغ مستحقة للموردين"}}
REASON = {"en": "Your plan leaves this for a person to approve.", "ar": "خطتك تترك الموافقة على هذا المستند لشخص."}
NOT_POSTED = {"en": "Orders: checked against the plan's approval rules, but not entered in the books. The test month starts at the invoice.",
              "ar": "الأوامر: تُراجع حسب قواعد الاعتماد في الخطة ولا تُقيَّد في الدفاتر. يبدأ الشهر التجريبي من الفاتورة."}
BY_AGE = {"en": "Splitting what is owed by age: each invoice has its own due date, but this check compares what is owed as one total.",
             "ar": "تقسيم المستحق حسب العمر: لكل فاتورة تاريخ استحقاقها، لكن هذا الفحص يقارن المستحق إجمالًا واحدًا."}
SO_FAR = {"en": "Every figure we could compare matches. The rest wait for a person.",
          "ar": "كل رقم أمكنت مقارنته مطابق. والباقي ينتظر قرار شخص."}
STILL_WAITING = {"en": "Every figure matches. Some items still wait for a person.",
                 "ar": "كل الأرقام مطابقة. وبعض العناصر ما زالت تنتظر قرار شخص."}
WORST_FIRST = ("invalid_actual", "mismatch", "not_compared", "blocked_by_approval", "within_tolerance", "match")


def _need(ok, where: str) -> None:
    if not ok:
        raise PracticeError("PRACTICE-MONTH", "month: " + where)


def _date(value, where: str) -> date:
    try:
        _need(isinstance(value, str) and len(value) == 10, where)
        return date.fromisoformat(value)
    except ValueError as exc:
        raise exc if isinstance(exc, PracticeError) else PracticeError("PRACTICE-MONTH", "month: " + where) from None


def _number(value, pattern, where: str, zero: bool = False) -> str:
    _need(isinstance(value, str) and value.isascii() and pattern.fullmatch(value), where)
    _need(zero or Decimal(value) > 0, where)
    return value


def _names(entries, where: str) -> dict:
    _need(isinstance(entries, list) and len(entries) <= MAX_NAMES, where)
    out = {}
    for e in entries:
        _need(isinstance(e, dict) and isinstance(e.get("id"), str) and ID.fullmatch(e["id"]) and e["id"] not in out, where)
        name = e.get("name")
        _need(isinstance(name, dict) and all(isinstance(name.get(k), str) and 0 < len(name[k]) <= MAX_TEXT and not UNSEEN.search(name[k])
                                             for k in ("en", "ar")), where)
        out[e["id"]] = {"en": name["en"], "ar": name["ar"]}
    return out


def _vat(total: int, rate: Decimal, included: bool) -> int:
    """VAT in minor units on a whole document: rounded once per document (the engine's rule, ADR-0125 and the ERP-014 tests),
    half away from zero (ADR-0033). The expected side only: the stand-in works its own VAT out."""
    share = Fraction(total) * Fraction(rate) / (1 + Fraction(rate) if included else 1)
    halved = (2 * abs(share.numerator) + share.denominator) // (2 * share.denominator)
    return halved if share >= 0 else -halved


def _limit(condition: dict, currency: str):
    """The condition's number, written as a value or as money in the plan's currency; None when it can't be read."""
    value = condition.get("money", condition.get("value"))
    if isinstance(value, dict):
        value = value.get("amount") if value.get("currency") == currency else None
    try:
        limit = parse_decimal(value)   # plain numbers only: no NaN, no exponent, no float
    except MoneyError:
        return None
    return limit * 10 ** EXPONENT[currency] if condition["field"] == "total_amount" else limit


def _rules_met(plan: dict, kind: str, total: int, currency: str, discount: Decimal) -> list:
    """The plan's own approval rules this order meets. A condition this code can't read counts as met: hold, never pass."""
    known, met = {"total_amount": Decimal(total), "discount_percent": discount}, []
    for rule in plan["approvals"]:
        if rule["appliesTo"]["entity"] == kind and rule["appliesTo"]["action"] == "submit":
            for c in rule.get("conditions") or []:
                limit = _limit(c, currency) if c.get("field") in known and c.get("op") in OPS else None
                if limit is not None and not OPS[c["op"]](known[c["field"]], limit):
                    break
            else:
                met.append(rule)
    return met


def _order_reason(plan: dict, rules: list) -> dict:
    """Why the order waits and who decides, in the plan's own words."""
    roles = {r["id"]: r["labels"] for r in plan["roles"]}
    steps = [s["approverRole"] for r in rules for s in sorted(r["steps"], key=lambda s: s["order"])]
    return {"reason": {k: between.join(r["labels"][k] for r in rules) for k, between in (("en", "; "), ("ar", "؛ "))},
            "approvers": [{k: roles[s][k] for k in ("en", "ar")} for s in dict.fromkeys(steps)]}


def check_month(month, plan: dict) -> SimpleNamespace:
    """Every part checked, then the month as the simulator's rows, with the own copy it read (`month`). Other keys are ignored; anything
    odd is refused."""
    try:
        month = plain(month)
    except BuildStateError as exc:
        raise PracticeError("PRACTICE-MONTH", f"month: {exc}") from None
    _need(isinstance(month, dict), "shape")
    try:
        currency, vat = plan["company"]["locale"]["currency"], plan["compliance"]["vat"]
        registered, included = vat["registered"] is True, vat.get("pricesIncludeVat") is True
    except (KeyError, TypeError, AttributeError):
        raise PracticeError("PRACTICE-PLAN", "plan: currency or tax") from None
    _need(currency in EXPONENT and month.get("currency") == currency, "currency")
    period = month.get("period")
    _need(isinstance(period, list) and len(period) == 2, "period")
    start, end = _date(period[0], "period"), _date(period[1], "period")
    _need(0 <= (end - start).days < MAX_DAYS, "period")
    tax = month.get("tax")
    _need(isinstance(tax, dict) and tax.get("code") in ("ZERO", "VAT"), "tax")
    rate = Decimal(_number(tax.get("rate"), RATE, "tax rate", zero=True))
    _need(rate == 0 if tax["code"] == "ZERO" else registered, "tax without registration")
    planned = vat.get("defaultRatePercent") if registered else 0
    _need(planned is None or type(planned) in (int, float) and rate * 100 == Decimal(str(planned)), "tax rate of another plan")   # both sides use this rate, so no comparison finds a wrong one
    said = month.get("prices_include_vat", included)
    _need(isinstance(said, bool) and (rate == 0 or said == included), "prices with VAT")   # the month must follow the plan
    people = {"in": _names(month.get("customers"), "customers"), "out": _names(month.get("suppliers"), "suppliers")}
    items, docs = _names(month.get("items"), "items"), month.get("documents")
    _need(isinstance(docs, dict) and not set(docs) - {*ORDERS, *INVOICES, "payment"}, "documents")
    _need(all(isinstance(v, list) and all(isinstance(d, dict) for d in v) for v in docs.values()), "documents")
    _need(sum(map(len, docs.values())) <= MAX_DOCS and docs.get("sales_invoice"), "number of documents")
    rows, by_id, lines_seen = [], {}, 0
    for kind in (*ORDERS, *INVOICES, "payment"):
        for d in docs.get(kind, []):
            _need(isinstance(d.get("id"), str) and ID.fullmatch(d["id"]) and d["id"] not in by_id, f"{kind} id")
            where, day = f"{kind} {d['id']}", _date(d.get("date"), f"{kind} {d['id']} date")
            _need(start <= day <= end, where + " date")
            party, shown = d.get("party"), kind
            _need(isinstance(party, str), where + " party")
            doc = {"kind": kind, "party": party, "date": d["date"], "lines": 1, "vat": 0, "against": None}
            base = {"sheet": SOURCE, "number": d["id"], "date": d["date"], "currency": currency, "party": party}
            if kind == "payment":
                paid = by_id.get(d.get("against")) if isinstance(d.get("against"), str) else None
                _need(paid and paid["kind"] in INVOICES and paid["party"] == party, where + " against")
                doc["kind"] = shown = "payment_in" if paid["kind"] == "sales_invoice" else "payment_out"
                amount = _number(d.get("amount"), MONEY_3 if EXPONENT[currency] == 3 else MONEY, where + " amount")
                doc.update(total=to_minor(Decimal(amount), currency), against=d["against"])
                rows.append({**base, "row": len(rows) + 1, "type": shown, "against": d["against"], "total": amount})
            else:
                _need(party in people["out" if kind.startswith("purchase") else "in"], where + " party")
                _need(isinstance(d.get("lines"), list) and 0 < len(d["lines"]) <= MAX_LINES, where + " lines")
                lines_seen += len(d["lines"])
                _need(lines_seen <= MAX_ALL_LINES, "number of lines")
                total = Decimal(0)
                for ln in d["lines"]:
                    _need(isinstance(ln, dict) and isinstance(ln.get("item"), str) and ln["item"] in items, where + " item")
                    qty = _number(ln.get("quantity"), QUANTITY, where + " quantity")
                    price = _number(ln.get("unit_price"), MONEY, where + " price", zero=True)
                    with localcontext(CTX):
                        net = Decimal(qty) * Decimal(price)
                        total += net
                        _need(net.scaleb(EXPONENT[currency]) % 1 == 0, where + " line amount")   # exact, so nothing rounds but VAT
                    if kind in INVOICES:
                        rows.append({**base, "row": len(rows) + 1, "type": kind, "item": ln["item"], "qty": qty, "unit_price": price,
                                     "tax_code": tax["code"]})
                off = Decimal(_number(d.get("discount_percent", "0"), PERCENT, where + " discount", zero=True))
                _need(kind in ORDERS or not off, where + " discount")   # the tool list has it; this test month does not
                doc.update(lines=len(d["lines"]), total=to_minor(total, currency))
                with localcontext(CTX):
                    doc["total"] -= round_half_up(doc["total"] * off / 100)
                doc["vat"] = _vat(doc["total"], rate, included)
                doc["total"] += 0 if included else doc["vat"]
                if kind in ORDERS:
                    doc["rules"] = _rules_met(plan, kind, doc["total"], currency, off)
                elif not included:   # the simulator checks payments against the whole amount: the document's VAT, on its first line
                    rows[-len(d["lines"])]["vat"] = minor_to_str(doc["vat"], currency)
            _need(kind in ORDERS or doc["total"] <= MAX_POSTED, where + " amount")
            doc["partyName"] = people["out" if shown in ("purchase_order", "purchase_invoice", "payment_out") else "in"][party]
            by_id[d["id"]] = doc
    return SimpleNamespace(period=(period[0], period[1]), currency=currency, code=tax["code"], rate=rate, included=included, rows=rows,
                           docs=by_id, month=month, orders=sum(len(docs.get(k, [])) for k in ORDERS))


class StandIn(SimulatedPort):
    """The simulator's in-memory port, which adds VAT on top, for a plan whose prices hold the VAT inside."""
    vat_included = False

    @staticmethod
    def _inside(gross: int, rate: Decimal) -> int:
        """The VAT held in `gross`, in decimals. On purpose not `_vat`: were both sides one function, its mistakes would match."""
        with localcontext(Context(prec=80, rounding=ROUND_HALF_UP)):
            return int((Decimal(gross) * rate / (1 + rate)).to_integral_value())

    def _create(self, kind: str, m: dict, args: dict) -> dict:
        made = super()._create(kind, m, args)
        if self.vat_included and made["status"] == "ok" and kind in INVOICES:
            lines = self.docs[made["result"]["id"]]["lines"]
            tax = self._inside(sum(ln["net_minor"] for ln in lines), self.tax_rates[self.default_tax_code[kind]])
            for ln in lines:
                ln["tax_minor"] = 0
            lines[0]["tax_minor"] = tax   # kept on the document's first line: only document sums are ever read
            lines[0]["net_minor"] -= tax
        return made


def _mapping(tools: dict) -> dict:
    """The replay mapping, read off the generated tool list: a required choice (branch, method) takes its first value."""
    inputs = {t["name"]: t["input_schema"].get("properties", {}) for t in tools["tools"] if t["name"].endswith(".create")}

    def first(tool: str, field: str) -> dict:
        values = inputs.get(tool, {}).get(field, {}).get("enum")
        return {field: values[0]} if values else {}

    def paid(way: str, party: str, invoice: str) -> dict:
        return {"entity": "payment", "constants": {"payment_type": way, **first("payment.create", "method")}, "post": {"verb": "submit"},
                "header": {"party": party, "date": "posting_date", "against": invoice}, "line": {"total": "amount"}}

    return {
        "sales_invoice": {"entity": "sales_invoice", "lines": "lines", "post": {"transition": "submit_invoice"},
                          "constants": first("sales_invoice.create", "branch"), "header": {"party": "customer", "date": "invoice_date"},
                          "line": {"item": "item", "qty": "quantity", "unit_price": "unit_price"}},
        "purchase_invoice": {"entity": "purchase_invoice", "lines": "lines", "post": {"verb": "submit"},
                             "header": {"party": "supplier", "date": "invoice_date", "number": "supplier_invoice_number"},
                             "line": {"item": "item", "qty": "quantity", "unit_price": "unit_cost"}},
        "payment_in": paid("receive", "customer", "sales_invoice"), "payment_out": paid("pay", "supplier", "purchase_invoice")}


def _in_coins(tools: dict, currency: str) -> dict:
    """The tool list the month runs on. The plan writes every amount with two decimals, whatever its currency; where the coin has three, no
    payment could settle an invoice, so there the amount of a payment may have three. The plan's own list stays as it is."""
    if EXPONENT[currency] != 3:
        return tools
    tools = copy.deepcopy(tools)
    for amount in (t["input_schema"]["properties"]["amount"]["properties"]["value"] for t in tools["tools"] if t["name"] == "payment.create"):
        amount["pattern"] = amount["pattern"].replace("{1,2}", "{1,3}")
    return tools


def _expected(sample) -> dict:
    """The simulator's own expected totals, from the month's documents with their VAT by the invoice rule. No due date: see BY_AGE."""
    unit = Decimal(10) ** -EXPONENT[sample.currency]
    with localcontext(CTX):
        docs = [SimpleNamespace(source_id=i, number=i, kind=d["kind"], currency=sample.currency, posting_date=date.fromisoformat(d["date"]),
                                due_date=None, against=d["against"], lines=(None,) * d["lines"], amount=d["total"] * unit,
                                tax=d["vat"] * unit, net=(d["total"] - d["vat"]) * unit)
                for i, d in sample.docs.items() if d["kind"] not in ORDERS]
        return expected_totals(docs, date.fromisoformat(sample.period[1]))


def _compared(report: dict, port, caller: dict, sample, posted: set) -> dict:
    """The run's report with the simulator's comparison made again, at zero tolerance (Q-363), on the totals the stand-in
    holds after a person released `posted` (source ids). The first comparison knew neither the release nor prices with VAT inside."""
    steps = [{**s, "outcome": "ok"} if s["outcome"] == "held" and s["sourceId"] in posted else s for s in report["steps"]]
    waiting = [SimpleNamespace(kind=s["kind"], stage=s["stage"], action="needs_approval") for s in steps if s["outcome"] == "held"]
    held = {s["sourceId"] for s in steps if s["outcome"] == "held"}
    rows, found = compare(_expected(sample), port.report_totals(TENANT, caller, sample.period), blocked=blocked_metrics(waiting), rules={},
                          aborted=False)
    again = ("SIM-121", "SIM-122", "SIM-123")   # what the first comparison found
    notes = [a for a in report["anomalies"] if a["code"] not in again and (a["code"] != "SIM-109" or set(a["sourceIds"]) <= held)]
    notes += [a.to_dict() for a in found]

    def count(*status):
        return sum(1 for r in rows if r["status"] in status)

    def severe(level):
        return sum(1 for a in notes if a["severity"] == level)
    summary = {**report["summary"], "held": len(waiting), "executed": report["summary"]["executed"] + len(posted), "metrics": len(rows),
               "matched": count("match"), "withinTolerance": count("within_tolerance"), "mismatched": count("mismatch", "invalid_actual"),
               "notCompared": count("not_compared", "blocked_by_approval"), "blocking": severe("blocking"), "warnings": severe("warning")}
    # build_view works the verdict out again and can only make a stored one stricter, so the stored one starts at "pass"
    return {**report, "steps": steps, "comparison": rows, "anomalies": notes, "summary": summary, "verdict": "pass"}


def _figures(view: dict, words) -> list:
    """One row per figure. What is owed is one row, not five by age: see BY_AGE."""
    groups: dict = {}
    for r in view["rows"]:
        groups.setdefault(metric_family(r["metric"]), []).append(r)
    out = []
    for metric, rs in groups.items():
        status = next(s for s in WORST_FIRST if any(r["status"] == s for r in rs))
        known = all(r["actual"] is not None for r in rs)
        out.append({"metric": metric, "label": OPEN_LABELS.get(metric) or words(rs[0]["metricKey"]),
                    "expected": format(sum(Decimal(r["expected"]) for r in rs), "f"),
                    "actual": format(sum(Decimal(r["actual"]) for r in rs), "f") if known else None, "currency": rs[0]["currency"],
                    "status": status, "statusLabel": words(f"signoff.status.{status}")})
    return out


def _warnings(view: dict, words) -> list:
    """Every finding that needs a look, once. A figure that only waits for a person is shown by its row and in `held`."""
    out = []
    for a in view["anomalies"]:
        if a["severity"] == "info" or a["params"].get("reason") == "needs_approval":
            continue
        text = {k: v.replace("{percent}", str(a["params"].get("percent", ""))) for k, v in words(a["messageKey"]).items()}
        item = {"severity": a["severity"], "label": text, "documents": sorted(i.split(":", 2)[-1] for i in a["sourceIds"])}
        if item not in out:
            out.append(item)
    return out


def owed_after(sample, waiting) -> dict:
    """What customers will owe once nothing waits, as a sum a reader can follow: what is owed now and what waits, less the payments
    that wait. Empty while no payment waits: then the two figures already agree."""
    paid = {i: d["total"] for i, d in sample.docs.items() if d["kind"] == "payment_in"}
    less = sum(total for i, total in paid.items() if i in waiting)
    left = sum(d["total"] for d in sample.docs.values() if d["kind"] == "sales_invoice") - sum(paid.values())
    return {k: minor_to_str(n, sample.currency) for k, n in (("sum", left + less), ("less", less), ("left", left))} if less else {}


def run_month(plan: dict, sample, tools: dict, digest: str, approved) -> tuple:
    """(month for the page, held postings, released ids in the order given)."""
    caller = {"user_id": "u_practice", "role_ids": sorted(r["id"] for r in plan["roles"])}
    tools = _in_coins(tools, sample.currency)
    mapping = _mapping(tools)
    port = StandIn(tools, mapping, tax_rates={sample.code: sample.rate}, base_currency=sample.currency,
                   default_tax_code={k: sample.code for k in INVOICES})
    port.vat_included = sample.included
    try:
        report = simulate(sample.rows, tenant_id=TENANT, period=sample.period, tool_set=tools, mapping=mapping, caller=caller, port=port,
                          connector_id=SOURCE, blueprint_id=plan["meta"]["id"], blueprint_digest=digest)
    except (SimulatorError, review.ReviewError) as exc:
        raise PracticeError("PRACTICE-MONTH", f"month: {exc.code}") from None
    _need(report["status"] == "completed", "run stopped")
    if any(s["outcome"] == "held" and s["stage"] == "create" for s in report["steps"]):   # no draft, so nothing to list or release
        raise PracticeError("PRACTICE-PLAN", "run: a draft waits for a person")
    # what does not wait counts as entered, so a step the practice system refused, parked or left out stops the month
    _need(all(s["outcome"] in ("ok", "held") for s in report["steps"]), "a document was not taken")
    drafts = {s["sourceId"]: s["recordId"] for s in report["steps"] if s["stage"] == "create"}
    postings = {s["sourceId"].split(":", 2)[2]: s["sourceId"] for s in report["steps"] if s["outcome"] == "held"}
    waiting = sorted([i for i, d in sample.docs.items() if d.get("rules")] + list(postings), key=lambda i: sample.docs[i]["date"])
    if (not isinstance(approved, (list, tuple)) or len(approved) > MAX_DOCS or not all(isinstance(i, str) and i in waiting for i in approved)
            or len(set(approved)) != len(approved)):
        raise PracticeError("PRACTICE-RELEASE", "approved ids")
    if any(sample.docs[i]["against"] in postings and sample.docs[i]["against"] not in approved for i in approved):
        raise PracticeError("PRACTICE-PAYMENT", "approve the invoice before its payment")
    posted = {postings[i] for i in approved if i in postings}   # an order posts nothing: releasing it only takes it off the list
    for source in sorted(posted):
        if port.post_approved(drafts[source])["status"] != "ok":
            raise PracticeError("PRACTICE-RELEASE", "post")
    view, texts = review.build_view(_compared(report, port, caller, sample, posted)), {k: review.labels(k) for k in ("en", "ar")}

    def words(key: str) -> dict:
        return {k: texts[k][key] for k in ("en", "ar")}

    held = []
    for i in waiting:
        d = sample.docs[i]
        if i not in approved:
            why = _order_reason(plan, d["rules"]) if d.get("rules") else {"reason": dict(REASON), "approvers": []}
            held.append({"id": i, "kind": d["kind"], "label": dict(KIND_LABELS[d["kind"]]), "date": d["date"], "party": d["party"],
                         "partyName": dict(d["partyName"]), "amount": minor_to_str(d["total"], sample.currency), "currency": sample.currency, **why})
    warnings = _warnings(view, words)
    said = words(view["verdictKey"])
    if view["verdict"] == "pass_with_warnings" and not warnings:   # nothing to warn of: some postings are only still held
        said = dict(SO_FAR)
    elif view["verdict"] == "pass" and held:   # an order above a limit: no figure depends on it, but "Passed" would say too much
        said = dict(STILL_WAITING)
    month = {**STAND_IN, "period": list(sample.period), "verdict": view["verdict"], "verdictLabel": said,
             "documents": report["summary"]["records"], "orders": sample.orders, "rows": _figures(view, words),
             "warnings": warnings, "notTested": ([dict(NOT_POSTED)] if sample.orders else []) + [dict(BY_AGE)]}
    if after := owed_after(sample, {h["id"] for h in held}):
        month["owed"] = after
    return month, held, list(approved)
