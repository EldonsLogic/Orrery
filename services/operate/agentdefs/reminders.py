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

from .definition import AgentRefused, check_run, kill_engaged

FSI, PDI = "⁨", "⁩"
_CATALOG = Path(__file__).resolve().parent / "i18n" / "reminders.json"
_AMOUNT = re.compile(r"\d{1,12}(\.\d{1,2})?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_.\-]{0,63}")   # invoice name and customer id: strict, no free text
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
    """Return (id, customer, due date, amount, currency, state) or None when any field is not exactly as expected.
    Reads the generated Tool API row: `id`, `customer`, `due_date`, `outstanding_amount` {currency, value}, `state`.
    `customers` None means they were not fetched yet."""
    try:
        name, cust, due, out, state = row["id"], row["customer"], row["due_date"], row["outstanding_amount"], row["state"]
        amt, cur = out["value"], out["currency"]
        ok = (isinstance(name, str) and _ID.fullmatch(name) and isinstance(cust, str) and _ID.fullmatch(cust)
              and (customers is None or cust in customers)
              and isinstance(due, str) and _DATE.fullmatch(due) and isinstance(amt, str) and _AMOUNT.fullmatch(amt)
              and isinstance(cur, str) and _CURRENCY.fullmatch(cur) and isinstance(state, str))
        return (name, cust, date.fromisoformat(due), Decimal(amt), cur, state) if ok else None
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None


def _need_run(cond):
    if not cond:
        raise AgentRefused("run_cap_exceeded")


def _record(meter, grant, delta):
    try:
        meter.record(grant["tenant_id"], grant["agent_id"], delta)
    except Exception:  # noqa: BLE001 - usage that cannot be recorded would let the caps be bypassed
        raise AgentRefused("usage_unrecordable") from None


def _safe_name(row) -> str:
    return sanitise_text(str(row.get("id", "")), 64)[0] if isinstance(row, dict) else ""


def clean_name(raw) -> tuple:
    """(the customer's name as it may stand in a letter, its flags). One line, single spaces, at most 80 characters; empty
    when nothing is left that a person could read as a name."""
    raw = raw if isinstance(raw, str) else ""
    name, flags = sanitise_text(raw, len(raw))                    # shortened here, once it is one line
    name = " ".join(name.split())
    if len(name) > 80:
        name, flags = name[:79].rstrip() + "…", tuple(sorted({*flags, "truncated"}))
    return (name if any(c.isalnum() for c in name) else ""), flags


def pick(rows, rules: dict, today: date, last_reminded: dict, customers=None) -> tuple:
    """(what is due for a reminder, oldest first; what is not, each with its reason)."""
    picked, skipped = [], []
    for row in rows:
        p = _parse(row, customers) if isinstance(row, dict) else None
        if p is None:
            skipped.append((_safe_name(row), "malformed"))
            continue
        name, cust, due, amount, cur, state = p
        days = (today - due).days
        last = last_reminded.get(name)
        if state != "submitted" or amount <= 0:
            skipped.append((name, "not_open"))
        elif days < rules["min_days_overdue"]:
            skipped.append((name, "not_overdue_enough"))
        elif isinstance(last, date) and (today - last).days < rules["cooldown_days"]:
            skipped.append((name, "cooldown"))
        else:
            picked.append((due, name, cust, amount, cur, days))
    picked.sort(key=lambda x: (x[0], x[1]))
    return picked, skipped


def build_drafts(defn: dict, grant: dict, invoices, customers: dict, *, tool_defs: dict, current_version, now,
                 kill, meter, session_tenant, today: date, last_reminded: dict, tool_calls_used: int) -> DraftRun:
    """Runs the whole gate itself (`check_run`: kill switch, grant, session tenant, state, version, expiry, daily
    caps), meters the run's tool calls, rows and drafts against the per-run and remaining per-day caps, and records
    the usage. A caller cannot skip the gate by passing its own grant."""
    usage = check_run(defn, grant, tool_defs, current_version=current_version, now=now, kill=kill, meter=meter,
                      session_tenant=session_tenant)
    rules, run_caps, day_caps = defn["rules"], grant["caps"]["per_run"], grant["caps"]["per_day"]
    if type(tool_calls_used) is not int or tool_calls_used < 0:
        raise AgentRefused("run_cap_exceeded")
    over = tool_calls_used > run_caps["tool_calls"] or usage["tool_calls"] + tool_calls_used > day_caps["tool_calls"]
    # Calls already made count even when the run is refused (meter correctness).
    _record(meter, grant, {"runs": 1, "tool_calls": tool_calls_used} if over else {"runs": 1})
    if tool_calls_used > run_caps["tool_calls"]:
        raise AgentRefused("run_cap_exceeded")
    if over:
        raise AgentRefused("daily_cap_reached")
    limit = max(0, min(run_caps["drafts"], day_caps["drafts"] - usage["drafts"]))
    row_limit = max(0, min(run_caps["rows_read"], day_caps["rows_read"] - usage["rows_read"]))
    rows = list(invoices)
    capped = len(rows) > row_limit
    rows = rows[:row_limit]
    picked, skipped = pick(rows, rules, today, last_reminded, customers)
    if len(picked) > limit:
        capped, picked = True, picked[:limit]
    drafts, cat, stopped = [], load_catalog(), None
    for due, name, cust, amount, cur, days in picked:
        if kill_engaged(kill, defn, grant):
            stopped = "killed"
            break
        c = customers[cust]
        locale = "en" if str(c.get("language", "")).startswith("en") else "ar"
        cname, flags = clean_name(c.get("customer_name"))
        if not cname:                                             # a letter needs somebody to write to
            skipped.append((name, "customer_unnamed"))
            continue
        text = cat[locale][_KEY].format(customer=_iso(cname), invoice=_iso(name), amount=_iso(f"{amount:.2f}"),
                                        currency=_iso(cur), due_date=_iso(due.isoformat()), days=_iso(str(days)))
        drafts.append({"state": "draft", "requires_approval": True, "tenant_id": grant["tenant_id"],
                       "grant_id": grant["grant_id"], "grant_version": grant["version"], "agent_id": grant["agent_id"],
                       "definition": grant["definition"], "invoice": name, "customer": cust, "locale": locale,
                       "days_overdue": days, "amount": f"{amount:.2f}", "currency": cur, "text": text,
                       "flags": flags})
    _record(meter, grant, {"tool_calls": tool_calls_used, "rows_read": len(rows), "drafts": len(drafts)})
    return DraftRun(tuple(drafts), tuple(skipped), capped, stopped)
