"""The money of an approved plan's sample month that the dataset lacks (WEB-062): one made-up opening balance for the bank and one for
the cash box, and one made-up payment to a supplier."""
from __future__ import annotations

USUAL = ("120000.00", "3000.00")   # bank, cash
OPENING = {"EG": ("1200000.00", "30000.00")}   # its prices are about ten times as high

PAID_ON = "2026-10-21"


def supplier_payment(ident: str, bill: dict, total: str, date: str, reference: str) -> dict:
    """One supplier invoice paid in full by bank transfer. Like every payment it waits for a person."""
    return {"id": ident, "date": date, "party": bill["party"], "lines": [], "against": bill["id"], "amount": total, "payment_type": "pay",
            "method": "bank_transfer", "bank_reference": reference, "made_up": True}


def sample_bank(entities: dict, country: str):
    """In the plan's currency, whichever it is. None when the plan has no payments."""
    if "payment" not in entities:
        return None
    bank, cash = OPENING.get(country, USUAL)
    return {"made_up": True, "opening": [{"account": "bank", "amount": bank}, {"account": "cash", "amount": cash}]}
