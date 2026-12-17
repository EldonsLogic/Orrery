import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

OPERATE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(OPERATE))

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "qatar_pilot_synthetic.odoo.json"


def odoo_to_tool_rows(export: dict) -> tuple:
    """Test-only stand-in for the Tool API reads: Odoo-shaped sample -> rows in the generated Tool API shape
    (sales_invoice.list row, customer.get result). `language` is an optional extra the real customer.get lacks."""
    invoices = [{"id": m["name"], "customer": f"c_{m['partner_id'][0]}", "due_date": m["invoice_date_due"],
                 "outstanding_amount": {"currency": m["currency_id"][1], "value": m["amount_residual"]},
                 "state": ("paid" if m["payment_state"] == "paid" else "submitted") if m["state"] == "posted"
                 else "draft"}
                for m in export["account.move"] if m["move_type"] == "out_invoice"]
    customers = {f"c_{p['id']}": {"customer_name": p["name"], "language": p["lang"][:2], "notes": p["comment"]}
                 for p in export["res.partner"]}
    return invoices, customers


@pytest.fixture
def export():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def rows(export):
    return odoo_to_tool_rows(export)


@pytest.fixture
def defn():
    from agentdefs import load_definition
    return load_definition()


@pytest.fixture
def grant(defn):
    return {"grant_id": "gr_1", "version": 3, "agent_id": "ag_rr1", "definition": "receivables_reminder.v1",
            "tenant_id": "t_qatar_pilot", "owner_id": "u_owner", "tools": list(defn["tools"]),
            "caps": json.loads(json.dumps(defn["caps"])), "expires_at": datetime(2026, 12, 30, tzinfo=timezone.utc),
            "state": "active"}
