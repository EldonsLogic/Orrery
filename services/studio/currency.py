"""A currency word beside an amount the owner typed (WEB-062). Nothing is converted: an amount in another currency than the
company's is not the company's amount."""
from __future__ import annotations

import re

from interview.extract import number_copy
from quote.pricebook import MARKET_CURRENCY

# The currencies each word may mean, as `number_copy` writes it; "-" is one of no country here. SR, QR, LE and DH count only beside a
# number. A longer name comes first.
_WORDS = (("SAR", r"sar|saudi riyals?|ر[يی]ال(?:ات)? سعودي|ر\.س|(?<=\d) ?sr|sr(?= ?\d)"), ("QAR", r"qar|qatari riyals?|ر[يی]ال(?:ات)? قطري|ر\.ق|(?<=\d) ?qr|qr(?= ?\d)"),
          ("AED", r"aed|dhs|dirhams?|درهم|دراهم|د\.ا|(?<=\d) ?dh|dh(?= ?\d)"), ("GBP", r"gbp|pounds? sterling|£|جنيه(?:ات)? استرليني"),
          ("EGP", r"egp|egyptian pounds?|ج\.م|(?<=\d) ?le|le(?= ?\d)"), ("SAR QAR", r"riyals?|rials?|ر[يی]ال(?:ات|ا)?"), ("EGP GBP", r"pounds?|جنيه(?:ات|ا)?"),
          ("USD", r"usd|(?:us )?dollars?|\$|دولار(?:ات)?"), ("EUR", r"eur|euros?|€|يورو"),
          ("-", r"kwd|bhd|omr|jod|dinars?|دينار|دنانير|inr|rupees?|روبي[هة]|liras?|لير[هة]|cny|yuan|يوان"))
_NAMED = re.compile("(?<![^\\W\\d_])(?:" + "|".join(f"(?P<w{i}>{words})" for i, (_, words) in enumerate(_WORDS)) + ")(?![^\\W\\d_])")


def of_company(answers: dict):
    """The currency of the company's books: the one the owner named, else the country's, or None while nobody knows."""
    named, country = answers.get("q_currency", {}), answers.get("q_country", {}).get("values", {}).get("country")
    if named and named["status"] != "default":  # the usual setting is the country's
        return named["values"]["currency"]
    return MARKET_CURRENCY.get(str(country).upper())


def another(said: dict, own) -> bool:
    """The owner's words (`quote`, and the words just beside it) name another currency than the company's."""
    before, after = said.get("around") or ("", "")
    near = " ".join([*before.split()[-1:], said.get("quote", ""), *after.split()[:2]])
    return bool(own) and any(own not in _WORDS[int(m.lastgroup[1:])][0].split() and m[0] != own.lower() for m in _NAMED.finditer(number_copy(near)))
