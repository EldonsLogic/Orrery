"""The money an approved plan's sample month starts with (WEB-062): one made-up opening balance for the bank and one for the cash box."""
from __future__ import annotations

USUAL = ("120000.00", "3000.00")   # bank, cash
OPENING = {"EG": ("1200000.00", "30000.00")}   # its prices are about ten times as high


def sample_bank(entities: dict, country: str):
    """In the plan's currency, whichever it is. None when the plan has no payments."""
    if "payment" not in entities:
        return None
    bank, cash = OPENING.get(country, USUAL)
    return {"made_up": True, "opening": [{"account": "bank", "amount": bank}, {"account": "cash", "amount": cash}]}
