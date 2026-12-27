"""Metric definitions (platform registry, Q-669) and their deterministic formulas.

Money is Decimal end to end: amounts are summed exactly and rounded once, half-up, to the currency's minor
units at the end. A formula reads only the event types its definition lists in `sources`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable

from .errors import MetricError

MINOR_UNITS = {"SAR": 2, "AED": 2, "EGP": 2, "QAR": 2}  # exponent per currency; an unknown currency refuses
_AMOUNT = re.compile(r"^-?[0-9]{1,18}(\.[0-9]{1,6})?$")
_PERIOD = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_DIM_VALUE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


@dataclass(frozen=True)
class MetricDef:
    id: str
    label_key: str  # i18n key carrying the ar and en text
    unit: str  # "money" or "count"
    grain: str  # "month" (param period=YYYY-MM) or "as_of" (param as_of=YYYY-MM-DD)
    sources: tuple  # event types read
    dimensions: tuple  # declared dimensions: optional equality filters on event data
    roles: frozenset  # any-of roles allowed to read it
    formula: Callable  # (events, (first day, day after the last), currency, filters) -> Decimal | int
    records: tuple = ()  # record types of the setup the figure counts; a role needs `read` on each. Empty: no figure


def amount(v) -> Decimal:
    if not isinstance(v, str) or not _AMOUNT.fullmatch(v):
        raise MetricError("MET-006")
    return Decimal(v)


class EventList(list):
    """One metric's events. `dates` keeps the dates read so far in this request (exact text -> date)."""

    def __init__(self, dates: dict):
        super().__init__()
        self.dates = dates


def _read_day(s) -> date:
    if type(s) is not str or not _DAY.fullmatch(s):
        raise ValueError("date")
    return date.fromisoformat(s)


def _when(e, events) -> date:
    """The day a document or a payment counts on: its own date, the one the books use (ADR-0172). The moment the event
    was written plays no part. Without that date nobody can tell the month, so there is no figure (MET-006)."""
    try:
        s = e["data"]["posting_date"]
        if type(s) is not str or not isinstance(events, EventList):
            return _read_day(s)
        d = events.dates.get(s)
        if d is None:
            d = events.dates[s] = _read_day(s)
        return d
    except (KeyError, TypeError, ValueError):
        raise MetricError("MET-006") from None


def parse_window(grain: str, params: dict):
    """Half-open window of days (start, end), compared with the date of a document. A day has no hour here, so no time
    zone and no summer time moves a document."""
    try:
        if grain == "month":
            p = params["period"]
            if not isinstance(p, str) or not _PERIOD.fullmatch(p):
                raise ValueError
            y, m = int(p[:4]), int(p[5:])
            return date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1)
        s = params["as_of"]
        if not isinstance(s, str) or not _DAY.fullmatch(s):
            raise ValueError
        return date.min, date.fromisoformat(s) + timedelta(days=1)
    except (KeyError, ValueError, TypeError, OverflowError):
        raise MetricError("MET-003") from None


def _documents(events, window, filters=None, strict=True):
    """Issued invoices and credit notes in the window. A missing or any other `document_type` refuses (MET-006),
    because leaving that document out would give a false figure or a false zero. A filter keeps only documents
    whose data carries exactly that value; an invoice without the field is excluded, but a credit note whose
    filtered field is missing, null, empty or not a valid string refuses (MET-006), because dropping it would
    overstate filtered revenue. strict=False skips that guard for metrics that never count credit notes."""
    filters = filters or {}
    for e in events:
        if e["type"] == "document.issued" and window[0] <= _when(e, events) < window[1]:
            d = e.get("data") or {}
            if d.get("document_type") not in ("invoice", "credit_note"):
                raise MetricError("MET-006")
            if strict and d["document_type"] == "credit_note" and any(
                    not isinstance(d.get(k), str) or not _DIM_VALUE.fullmatch(d[k]) for k in filters):
                raise MetricError("MET-006")
            if all(d.get(k) == v for k, v in filters.items()):
                yield d


def _signed_total(events, window, currency, filters=None, net=False):
    """Sum of totals, credit notes negative. net=True removes `tax_total`, which must be present and not
    above the total (tax-exclusive revenue); the default stays tax-inclusive."""
    total = Decimal(0)
    for d in _documents(events, window, filters):
        if d.get("currency") != currency:
            raise MetricError("MET-005")
        value = amount(d.get("total"))
        if value < 0:  # totals are positive magnitudes; the sign comes from the document type
            raise MetricError("MET-006")
        if net:
            tax = amount(d.get("tax_total"))
            if tax < 0 or tax > value:
                raise MetricError("MET-006")
            value -= tax
        total += value * (1 if d["document_type"] == "invoice" else -1)
    return total


def revenue(events, window, currency, filters=None):
    return _signed_total(events, window, currency, filters)


def net_revenue(events, window, currency, filters=None):
    return _signed_total(events, window, currency, filters, net=True)


def invoice_count(events, window, currency, filters=None):
    return sum(1 for d in _documents(events, window, filters, strict=False)
               if d["document_type"] == "invoice")


def receivables(events, window, currency, filters=None):
    total = _signed_total(events, window, currency)
    for e in events:
        if e["type"] == "payment.created" and _when(e, events) < window[1]:
            d = e.get("data") or {}
            if d.get("currency") != currency:
                raise MetricError("MET-005")
            total -= amount(d.get("amount"))
    return total


def quantize(value: Decimal, currency: str) -> str:
    q = value.quantize(Decimal(1).scaleb(-MINOR_UNITS[currency]), rounding=ROUND_HALF_UP)
    return str(q.copy_abs() if q.is_zero() else q)  # never "-0.00"


def default_registry() -> dict:
    # ids from the example Blueprint's roles; sales_rep gets no company-wide metrics (Eldon, 2026-11-26)
    sales = frozenset({"owner", "accountant"})
    dims = ("customer_id", "branch_id")
    documents = ("sales_invoice", "credit_note")  # a credit note lowers the figure
    defs = (
        MetricDef("sales.revenue", "metrics.sales.revenue", "money", "month",
                  ("document.issued",), dims, sales, revenue, documents),
        MetricDef("sales.revenue_net", "metrics.sales.revenue_net", "money", "month",
                  ("document.issued",), dims, sales, net_revenue, documents),
        MetricDef("sales.order_count", "metrics.sales.order_count", "count", "month",
                  ("document.issued",), dims, sales, invoice_count, ("sales_invoice",)),
        MetricDef("finance.receivables_outstanding", "metrics.finance.receivables_outstanding", "money",
                  "as_of", ("document.issued", "payment.created"), (), frozenset({"owner", "accountant"}),
                  receivables, (*documents, "payment")),
    )
    return {d.id: d for d in defs}
