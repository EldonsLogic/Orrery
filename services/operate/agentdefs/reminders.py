"""Deterministic overdue-invoice reminder drafts for the OPR-016 pilot agent. No model call, no send, no write.

Input rows are what the grant's R0 read tools returned under the caller's scope. Numbers (days overdue, amounts) are
computed here from typed fields; customer text is untrusted data: sanitised, flagged, wrapped in bidi isolates and
placed only in the `{customer}` slot of a fixed i18n template. Free-text fields (notes, comments) are never read.
A malformed row is skipped, never guessed. Tenant and grant come from the grant record, never from a row."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from runtime.untrusted import sanitise_text

FSI, PDI = "⁨", "⁩"
_CATALOG = Path(__file__).resolve().parent / "i18n" / "reminders.json"
_AMOUNT = re.compile(r"\d{1,12}(\.\d{1,2})?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_CURRENCY = re.compile(r"[A-Z]{3}")
_KEY = "agents.receivables_reminder.draft"


@dataclass(frozen=True)
class DraftRun:
    drafts: tuple            # of dict, each state "draft", requires_approval True
    skipped: tuple           # of (invoice name, reason)
    capped: bool
    stopped: str | None      # "killed" when the kill switch stopped the run


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    cat = json.loads(_CATALOG.read_text(encoding="utf-8"))
    return {loc: cat[loc] for loc in ("ar", "en")}


def _iso(v: str) -> str:
    return f"{FSI}{v}{PDI}"


def _parse(row, customers):
    """Return (name, customer, due date, amount, currency) or None when any field is not exactly as expected."""
    try:
        name, cust, due, amt, cur = (row["name"], row["customer"], row["due_date"], row["outstanding_amount"],
                                     row["currency"])
        ok = (isinstance(name, str) and name and len(name) <= 64 and isinstance(cust, str) and cust in customers
              and isinstance(due, str) and _DATE.fullmatch(due) and isinstance(amt, str) and _AMOUNT.fullmatch(amt)
              and isinstance(cur, str) and _CURRENCY.fullmatch(cur) and type(row["docstatus"]) is int
              and row.get("is_return", False) is False)
        return (name, cust, date.fromisoformat(due), Decimal(amt), cur, row["docstatus"]) if ok else None
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None


def _kill(kill_check) -> bool:
    try:
        return kill_check() is not False
    except Exception:  # noqa: BLE001 - a failing kill check counts as engaged
        return True


def build_drafts(defn: dict, grant: dict, invoices, customers: dict, *, today: date, last_reminded: dict,
                 kill_check, drafts_today: int) -> DraftRun:
    rules, run_caps, day_caps = defn["rules"], grant["caps"]["per_run"], grant["caps"]["per_day"]
    limit = max(0, min(run_caps["drafts"], day_caps["drafts"] - drafts_today))
    rows = list(invoices)
    capped = len(rows) > run_caps["rows_read"]
    rows = rows[:run_caps["rows_read"]]
    picked, skipped = [], []
    for row in rows:
        p = _parse(row, customers) if isinstance(row, dict) else None
        if p is None:
            skipped.append((str(row.get("name", ""))[:64] if isinstance(row, dict) else "", "malformed"))
            continue
        name, cust, due, amount, cur, docstatus = p
        days = (today - due).days
        last = last_reminded.get(name)
        if docstatus != 1 or amount <= 0:
            skipped.append((name, "not_open"))
        elif days < rules["min_days_overdue"]:
            skipped.append((name, "not_overdue_enough"))
        elif isinstance(last, date) and (today - last).days < rules["cooldown_days"]:
            skipped.append((name, "cooldown"))
        else:
            picked.append((due, name, cust, amount, cur, days))
    picked.sort(key=lambda x: (x[0], x[1]))
    if len(picked) > limit:
        capped, picked = True, picked[:limit]
    drafts, cat = [], load_catalog()
    for due, name, cust, amount, cur, days in picked:
        if _kill(kill_check):
            return DraftRun(tuple(drafts), tuple(skipped), capped, "killed")
        c = customers[cust]
        locale = "en" if str(c.get("language", "")).startswith("en") else "ar"
        cname, flags = sanitise_text(str(c.get("customer_name", "")), 80)
        text = cat[locale][_KEY].format(customer=_iso(cname), invoice=_iso(name), amount=_iso(f"{amount:.2f}"),
                                        currency=_iso(cur), due_date=_iso(due.isoformat()), days=_iso(str(days)))
        drafts.append({"state": "draft", "requires_approval": True, "tenant_id": grant["tenant_id"],
                       "grant_id": grant["grant_id"], "grant_version": grant["version"], "agent_id": grant["agent_id"],
                       "definition": grant["definition"], "invoice": name, "customer": cust, "locale": locale,
                       "days_overdue": days, "amount": f"{amount:.2f}", "currency": cur, "text": text,
                       "flags": flags})
    return DraftRun(tuple(drafts), tuple(skipped), capped, None)
