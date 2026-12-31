"""QA-018 in-bench program: one tenant of the acceptance set on one fresh synthetic site. It decides no figure.

  env/bin/python apps/change_engine/change_engine/tests/qa_018_bench_books.py setup SITE TENANT        # the company
  env/bin/python apps/change_engine/change_engine/tests/qa_018_bench_books.py run SITE TENANT [FAULT]  # one result line

It stands here and not beside its runner (evals/harness/tenant_bench/runner.py) because it imports the engine, which
ADR-0080 allows in an engine app's tests only. The runner mounts evals/ read-only and puts it on PYTHONPATH. Between the
two commands the runner runs the product's own ledger settings step (scripts/provision_tenant_site.py): valuation,
rounding and the immutable ledger are the ones a company gets from us. Country and currency are set by the engine's own
setup steps.

setup() sets part of the company itself: perpetual inventory and five default accounts. No product step sets them today,
so this test says nothing about the accounts a real company ends up with. Taxes are not part of it either.
"""
import json
import sys
import traceback
from datetime import datetime, timezone

from evals.harness.tenant_acceptance import load_tenants
from evals.harness.tenant_bench import port

COMPANY, ABBR, CUSTOMER, PRICE_LIST = "QA018 Trading", "Q18", "QA018 Customer", "Standard Selling"
OTHER_CUSTOMER = "QA018 Another Customer"  # buys nothing: a receivable must not land on it
COUNTRIES = {"SAR": ("Saudi Arabia", "Asia/Riyadh"), "KWD": ("Kuwait", "Asia/Kuwait")}
ACCOUNTS = {  # the five accounts of the hand-worked figures, by root type and name in the engine's standard chart
    "Inventory": ("Asset", "Stock In Hand"), "Accounts receivable": ("Asset", "Debtors"),
    "Cost of goods sold": ("Expense", "Cost of Goods Sold"), "Sales": ("Income", "Sales"),
    "Opening equity": ("Equity", "Opening Balance Equity"),
}


def accounts(fr):
    """Declared account name -> the engine's; an account the chart does not have by that very name is an error."""
    from change_engine.proofs.phase0_bench_proof import _find_account
    found = {}
    for declared, (root_type, name) in ACCOUNTS.items():
        found[declared] = _find_account(fr, COMPANY, root_type, name)
        if fr.db.get_value("Account", found[declared], "account_name") != name:
            raise RuntimeError(f"the chart of accounts has no {root_type} account {name!r}")
    return found


def setup(fr, tenant):
    port.refuse_other_sites(fr, [])
    from change_engine.proofs.phase0_bench_proof import _ensure_warehouse
    from erpnext.setup.setup_wizard.setup_wizard import setup_complete
    from frappe.desk.page.setup_wizard.setup_wizard import update_system_settings

    country, zone = COUNTRIES[tenant["currency"]]
    start, end = port.fiscal_year(datetime.now(timezone.utc).date())
    args = fr._dict(country=country, currency=tenant["currency"], timezone=zone, language="English", fy_start_date=start,
                    fy_end_date=end, company_name=COMPANY, company_abbr=ABBR, chart_of_accounts="Standard",
                    domain="Distribution", full_name="QA018 Owner", email="owner.qa018@example.invalid")
    update_system_settings(args)  # number format (so the decimals) and time zone of the country
    setup_complete(args)
    found = accounts(fr)
    fr.db.set_value("Company", COMPANY, {
        "enable_perpetual_inventory": 1, "default_inventory_account": found["Inventory"],
        "default_expense_account": found["Cost of goods sold"], "default_income_account": found["Sales"],
        "default_receivable_account": found["Accounts receivable"], "stock_adjustment_account": found["Opening equity"]})
    leaf = {dt: fr.get_all(dt, filters={"is_group": 0}, pluck="name", order_by="name asc", limit=1)[0]
            for dt in ("Customer Group", "Territory")}
    for customer in (OTHER_CUSTOMER, CUSTOMER):
        fr.get_doc({"doctype": "Customer", "customer_name": customer, "customer_type": "Company",
                    "customer_group": leaf["Customer Group"], "territory": leaf["Territory"],
                    "default_currency": tenant["currency"]}).insert(ignore_permissions=True)
    for code in dict.fromkeys(t["item"] for t in tenant["txns"] if "item" in t):
        fr.get_doc({"doctype": "Item", "item_code": code, "item_name": code, "item_group": "All Item Groups",
                    "stock_uom": "Nos", "is_stock_item": 1, "valuation_method": ""}).insert(ignore_permissions=True)
    for label in dict.fromkeys(t["warehouse"] for t in tenant["txns"] if "warehouse" in t):
        _ensure_warehouse(fr, COMPANY, ABBR, label)
    fr.db.commit()


class Books:
    """One company's documents and ledgers. Amounts are read as decimal text, never as floats."""
    customer = f"Customer {CUSTOMER}"  # the party of a receivable row, as gl_rows() reads it

    def __init__(self, fr, tenant):
        self.fr, self.currency = fr, tenant["currency"]
        self.items = list(dict.fromkeys(t["item"] for t in tenant["txns"] if "item" in t))
        self.drafts, self.second_submits = {}, []
        self.names = {engine_name: declared for declared, engine_name in accounts(fr).items()}
        self.opening = next(name for name, declared in self.names.items() if declared == "Opening equity")
        self.warehouses = dict(fr.get_all("Warehouse", fields=["name", "warehouse_name"], as_list=True))
        # A delivery must carry the price the line is billed at, or the engine has nothing to check over-billing against.
        self.price = {t["delivery"]: t["rate"] for t in reversed(tenant["txns"]) if t["op"] == "invoice"}

    def _warehouse(self, label):
        return next(name for name, w in self.warehouses.items() if w == label)

    def post(self, t, docs):
        doc = getattr(self, "_" + t["op"])(t, docs)
        if t["op"] != "cancel_invoice":
            doc.insert(ignore_permissions=True)
            self.drafts[doc.doctype, doc.name] = self.fr.get_doc(doc.doctype, doc.name)
            doc.submit()
        return doc.doctype, doc.name

    def again(self, doc):
        accepted = port.submit_again(self.drafts[doc], lambda: self.fr.get_doc(*doc), self.fr.TimestampMismatchError,
                                     self.rollback)
        self.second_submits.append(f"{doc[1]}: the open draft was {'accepted' if accepted else 'refused as out of date'}")

    def today(self):
        """The date in the company's country, worked out here and not asked of the engine."""
        import pytz
        return datetime.now(pytz.timezone(COUNTRIES[self.currency][1])).date().isoformat()

    def is_refusal(self, op, exc):
        return port.is_refusal(op, exc)

    def _opening_stock(self, t, docs):
        return self.fr.get_doc({
            "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": COMPANY,
            "items": [{"item_code": t["item"], "qty": float(t["qty"]), "basic_rate": float(t["unit_cost"]),
                       "t_warehouse": self._warehouse(t["warehouse"]), "expense_account": self.opening}]})

    def _deliver(self, t, docs):
        return self.fr.get_doc({
            "doctype": "Delivery Note", "company": COMPANY, "customer": CUSTOMER, "currency": self.currency,
            "selling_price_list": PRICE_LIST, "ignore_pricing_rule": 1,
            "items": [{"item_code": t["item"], "qty": float(t["qty"]), "warehouse": self._warehouse(t["warehouse"]),
                       # a delivery nobody bills (DN-2) has no price of its own: the first one stands in
                       "rate": float(self.price.get(t["key"]) or next(iter(self.price.values())))}]})

    def _invoice(self, t, docs):
        from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice
        delivery = docs[t["delivery"]][1]
        try:
            doc = make_sales_invoice(delivery)
        except self.fr.ValidationError as exc:
            if "already been Invoiced" not in str(exc):
                raise
            # The helper drafts nothing for a delivery that is billed in full. Draft it by hand against the same line,
            # as a person or an API call can, so that the check at posting is what refuses it.
            line = self.fr.get_doc("Delivery Note", delivery).items[0]
            doc = self.fr.get_doc({
                "doctype": "Sales Invoice", "company": COMPANY, "customer": CUSTOMER, "currency": self.currency,
                "selling_price_list": PRICE_LIST,
                "items": [{"item_code": line.item_code, "warehouse": line.warehouse, "delivery_note": delivery,
                           "dn_detail": line.name}]})
        doc.update({"update_stock": 0, "ignore_pricing_rule": 1})
        doc.items[0].update({"qty": float(t["qty"]), "rate": float(t["rate"])})
        if float(t["discount_pct"]):
            doc.update({"apply_discount_on": "Net Total", "additional_discount_percentage": float(t["discount_pct"])})
        return doc

    def _cancel_invoice(self, t, docs):
        doc = self.fr.get_doc(*docs[t["ref"]])
        doc.cancel()
        return doc

    def commit(self):
        self.fr.db.commit()

    def rollback(self):
        self.fr.db.rollback()

    def _rows(self, query):
        return self.fr.db.sql(query, as_dict=True)

    def gl_rows(self):
        """Every ledger row of the site, not only those of the vouchers we posted: a stray posting must show."""
        return {r.name: {"account": self.names.get(r.account, r.account), "debit": r.debit, "credit": r.credit,
                         "is_cancelled": r.is_cancelled, "party": f"{r.party_type or ''} {r.party or ''}".strip(),
                         "posting_date": r.posting_date}
                for r in self._rows("select name, account, cast(debit as char) debit, cast(credit as char) credit, "
                                    "is_cancelled, party_type, party, cast(posting_date as char) posting_date "
                                    "from `tabGL Entry` order by creation, name")}

    def _slot(self, row):
        return f"{row.item_code}@{self.warehouses.get(row.warehouse, row.warehouse)}"

    def stock_rows(self):
        return {r.name: {"slot": self._slot(r), "qty": r.qty, "is_cancelled": r.is_cancelled}
                for r in self._rows("select name, item_code, warehouse, cast(actual_qty as char) qty, is_cancelled "
                                    "from `tabStock Ledger Entry` order by creation, name")}

    def bins(self):
        return {self._slot(r): r.qty
                for r in self._rows("select item_code, warehouse, cast(actual_qty as char) qty from `tabBin`")}

    def facts(self):
        """The settings the figures depend on (port.SETTINGS checks them), and the invoice totals for the report."""
        from erpnext.stock.utils import get_valuation_method
        single = self.fr.db.get_single_value
        precision = self.fr.model.meta.get_field_precision(self.fr.get_meta("GL Entry").get_field("debit"),
                                                           currency=self.currency)
        return {
            # as the engine applies it: the item's own method, or else the one of Stock Settings
            "valuation_method": ", ".join(sorted({get_valuation_method(item) for item in self.items})),
            "allow_negative_stock": int(single("Stock Settings", "allow_negative_stock") or 0),
            "rounding_method": single("System Settings", "rounding_method"),
            "enable_immutable_ledger": int(single("Accounts Settings", "enable_immutable_ledger") or 0),
            "disable_rounded_total": int(single("Global Defaults", "disable_rounded_total") or 0),
            "money_decimals": precision,
            "smallest_fraction": self._rows("select cast(smallest_currency_fraction_value as char) v from `tabCurrency` "
                                            f"where name = '{self.currency}'")[0].v,
            "second_submits": self.second_submits,
            "invoices": self._rows("select name, docstatus, cast(net_total as char) net_total, cast(grand_total as char) "
                                   "grand_total, cast(rounded_total as char) rounded_total, cast(rounding_adjustment as "
                                   "char) rounding_adjustment from `tabSales Invoice` order by creation"),
        }


def run(fr, tenant, fault=None):
    port.refuse_other_sites(fr, [COMPANY])
    if fault:
        port.set_fault(fr, fault)
    books = Books(fr, tenant)
    before = books.facts()
    result = port.run(tenant, books)
    result["failures"] += port.wrong_settings(before, tenant["exponent"])
    return {**result, "facts": books.facts()}


def main(argv):
    from change_engine.proofs.phase0_bench_proof import _FrappeSiteContext
    action, site, tenant_id, *fault = argv
    tenant = next(t for t in load_tenants() if t["id"] == tenant_id)
    with _FrappeSiteContext(site) as fr:
        if action == "setup":
            setup(fr, tenant)
            return 0
        try:
            result = run(fr, tenant, *fault)
        except Exception:
            result = {"error": traceback.format_exc()[-6000:]}
    print("\n" + port.MARK + json.dumps(result, default=str))
    return 1 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
