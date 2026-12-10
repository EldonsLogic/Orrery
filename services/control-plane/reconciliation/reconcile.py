"""Scheduled reconciliation, one job per tenant, provider account and module (record-ownership.md section 6;
PLT-038). Deterministic, rigid zone (ADR-0031): it decides what is proposed for the ledger.

A job reads only. It writes its own journal, raises alerts and asks the approval port to open posting proposals.
It never writes the engine, a provider, a submission attempt or a mapping, never retries, posts or reverses.
Grace period and alert age are founder decisions (section 8 point 1), so they have no defaults here."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Protocol

MATCHED, MISSING_IN_ENGINE, MISSING_AT_PROVIDER, MISMATCH, PENDING = (
    "matched", "missing_in_engine", "missing_at_provider", "mismatch", "pending")
UNKNOWN_OUTCOME = "unknown_outcome"  # a business operation reconcile_unknown could not decide
SETTLED = "settled"  # reconcile_unknown answered completed or not_applied
DISCREPANCIES = frozenset({MISSING_IN_ENGINE, MISSING_AT_PROVIDER, MISMATCH, UNKNOWN_OUTCOME})
_CCY = re.compile(r"[A-Z]{3}")
# Fact types with a matching rule (section 6.2). Refunds, disputes and payouts match on their own provider id
# against their own engine entry; until those rules exist every other type is a mismatch for a human.
MATCHABLE = frozenset({"capture"})


class ReconcileError(Exception):
    """The run is refused and writes nothing further (fail closed)."""


@dataclass(frozen=True)
class ProviderFact:
    tenant_id: str
    account: str
    fact_type: str      # capture, refund, payout, ...
    fact_id: str        # the provider's own id
    reference: str      # our merchant reference
    amount_minor: int
    currency: str
    succeeded: bool     # terminal success as the connector contract defines it
    observed_at: int    # provider time, seconds


@dataclass(frozen=True)
class EngineRecord:
    ref: str
    amount_minor: int
    currency: str
    created_at: int


class Journal(Protocol):
    def entries(self, tenant_id: str, account: str) -> list[dict]: ...
    def verify(self, tenant_id: str, account: str) -> int: ...  # head sequence; raises on a broken chain
    def append(self, tenant_id: str, account: str, expected_head: int, entry: dict) -> int: ...


class Approvals(Protocol):
    def propose(self, tenant_id: str, proposal_id: str, detail: dict) -> None: ...  # idempotent on proposal_id


def _money(amount: object, currency: object) -> None:
    if type(amount) is not int or amount < 0 or not isinstance(currency, str) or not _CCY.fullmatch(currency):
        raise ReconcileError("amount must be non-negative integer minor units and currency an ISO code")


def _time(value: object) -> int:
    if type(value) is not int:
        raise ReconcileError("times must be integer seconds")
    return value


def proposal_id(tenant_id: str, account: str, fact_type: str, fact_id: str) -> str:
    """Derived, never minted per run (section 6.5 rule 1): one provider fact gives at most one proposal."""
    raw = json.dumps([tenant_id, account, fact_type, fact_id], separators=(",", ":"))  # ASCII: no encode error
    return "prop_" + hashlib.sha256(raw.encode()).hexdigest()


def _money_ok(amount: object, currency: object) -> bool:
    try:
        _money(amount, currency)
        return True
    except ReconcileError:
        return False


def claims_from_journal(entries: Iterable[dict]) -> dict[str, str]:
    """engine record ref -> key of the first successful capture that claimed it, across every earlier run."""
    claims: dict[str, str] = {}
    for e in entries:
        if e.get("claim") and e.get("engine_ref"):
            claims.setdefault(e["engine_ref"], e["key"])
    return claims


def classify(tenant_id: str, account: str, facts: Iterable[ProviderFact], mappings: dict[str, str],
             engine: dict[str, EngineRecord], now: int, grace_seconds: int, claims: dict[str, str]) -> list[dict]:
    """Findings for one tenant and provider account. `mappings` is reference -> engine record ref (S4).
    One engine record is claimed by one successful capture, for good: `claims` (from `claims_from_journal`) holds
    the claims of earlier runs, so another capture on that record is a mismatch in any later window. Failed
    captures and other fact types never claim. A fact listed twice is classified once."""
    if type(grace_seconds) is not int or grace_seconds < 0:
        raise ReconcileError("grace_seconds is required and must be a non-negative integer")
    _time(now)
    claims = dict(claims)
    out, covered, seen = [], set(), {}
    base = {"tenant_id": tenant_id, "account": account}
    for f in facts:
        if (f.tenant_id, f.account) != (tenant_id, account):
            raise ReconcileError("fact of another tenant or provider account")  # bound to one, fail closed
        _money(f.amount_minor, f.currency)
        if type(f.succeeded) is not bool or not isinstance(f.reference, str) or not all(
                isinstance(x, str) and x for x in (f.fact_type, f.fact_id)):
            raise ReconcileError("provider fact fields have the wrong type")
        observed = _time(f.observed_at)
        key = f"{f.fact_type}:{f.fact_id}"
        if key in seen:
            if seen[key] == f:
                continue  # the same fact on overlapping pages
            out.append({**base, "key": key, "result": MISMATCH, "reference": f.reference, "fact_type": f.fact_type,
                        "fact_id": f.fact_id, "amount_minor": f.amount_minor, "currency": f.currency})
            continue  # one provider id with two contents: for a human
        seen[key] = f
        ref = mappings.get(f.reference) if f.reference else None
        rec = engine.get(ref) if ref is not None else None
        claim = False
        if not f.reference or f.fact_type not in MATCHABLE or observed > now:
            result = MISMATCH  # no reference of ours, no matching rule for this type, or a future provider time
        elif ref is not None and rec is None:
            result = MISMATCH  # a mapping that points at no engine record (for example after a restore)
        elif rec is None:
            result = (MATCHED if not f.succeeded
                      else PENDING if now - observed < grace_seconds else MISSING_IN_ENGINE)
        elif not f.succeeded:
            result = MISMATCH  # a failed capture with an engine record
        elif claims.get(ref, key) != key:
            result = MISMATCH  # a second capture on one record, in this or any earlier run, or a shared mapping
        else:
            same = _money_ok(rec.amount_minor, rec.currency) and \
                (rec.amount_minor, rec.currency) == (f.amount_minor, f.currency)
            result = MATCHED if same else MISMATCH
            claim = ref not in claims
            claims[ref] = key
        finding = {**base, "key": key, "result": result, "reference": f.reference,
                   "fact_type": f.fact_type, "fact_id": f.fact_id, "amount_minor": f.amount_minor,
                   "currency": f.currency}
        if ref is not None:
            covered.add(ref)  # the fact's finding already covers this mapping
        if rec is not None:
            finding["engine_ref"] = ref
        if claim:
            finding["claim"] = True
        if result == MISSING_IN_ENGINE:
            finding["proposal_id"] = proposal_id(tenant_id, account, f.fact_type, f.fact_id)
        out.append(finding)
    for reference, ref in sorted(mappings.items()):
        if ref in covered or ref in claims:
            continue
        covered.add(ref)
        rec = engine.get(ref)
        if rec is None or not _money_ok(rec.amount_minor, rec.currency) or type(rec.created_at) is not int:
            # a mapping to no engine record, or a record we cannot read, with no fact either: a mismatch (6.1)
            out.append({**base, "key": f"engine:{ref}", "result": MISMATCH, "reference": reference,
                        "engine_ref": ref})
            continue
        result = PENDING if now - rec.created_at < grace_seconds else MISSING_AT_PROVIDER
        out.append({**base, "key": f"engine:{ref}", "result": result, "reference": reference, "engine_ref": ref,
                    "amount_minor": rec.amount_minor, "currency": rec.currency})
    return out


def _check_finding(tenant_id: str, account: str, f: dict) -> None:
    if (f.get("tenant_id"), f.get("account")) != (tenant_id, account):
        raise ReconcileError("finding of another tenant or provider account")
    if f.get("result") == MISSING_IN_ENGINE and f.get("proposal_id") != proposal_id(
            tenant_id, account, f.get("fact_type"), f.get("fact_id")):
        raise ReconcileError("proposal id does not derive from this tenant, account and fact")


def run_job(tenant_id: str, account: str, module: str, findings: list[dict], now: int, journal: Journal,
            approvals: Approvals, on_alert: Callable[[str, dict], None], max_age_seconds: int) -> int:
    """Journal each finding, open proposals, then alert on every aged discrepancy; returns the new head. A broken
    chain, a lost append or a finding not bound to this tenant and account stops the run before it writes."""
    if type(max_age_seconds) is not int or max_age_seconds < 0:
        raise ReconcileError("max_age_seconds is required and must be a non-negative integer")
    for f in findings:
        _check_finding(tenant_id, account, f)
    head = journal.verify(tenant_id, account)
    for f in findings:
        head = journal.append(tenant_id, account, head, {**f, "module": module, "at": now})
        if f["result"] == MISSING_IN_ENGINE:  # never an automatic posting: a human approves (ADR-0027)
            approvals.propose(tenant_id, f["proposal_id"], {"account": account, "key": f["key"],
                                                            "amount_minor": f["amount_minor"],
                                                            "currency": f["currency"]})
        elif f["result"] in (MISSING_AT_PROVIDER, MISMATCH, UNKNOWN_OUTCOME):
            on_alert(f["result"], {"tenant_id": tenant_id, "account": account, "key": f["key"]})
    for aged in aged_discrepancies(journal.entries(tenant_id, account), now, max_age_seconds):
        on_alert("aged_discrepancy", {"tenant_id": tenant_id, "account": account, **aged})
    return head


def unknown_outcome_findings(tenant_id: str, account: str, keys: Iterable[str],
                             reconcile_unknown: Callable[[str], str]) -> list[dict]:
    """Business operations left `unknown` (contract business-operations section 7): ask `reconcile_unknown` for
    each key; one it cannot decide stays a discrepancy for a human. Never a retry and never a new key. A key whose
    answer is `not_found`, unexpected or an error is a discrepancy for that key only, never settled; the other
    keys still get their findings."""
    out = []
    for k in keys:
        try:
            status = reconcile_unknown(k)
        except Exception as exc:
            status = f"error:{type(exc).__name__}"
        if not isinstance(status, str):
            status = "invalid"
        out.append({"tenant_id": tenant_id, "account": account, "key": f"op:{k}",
                    "result": _OUTCOME_RESULT.get(status, UNKNOWN_OUTCOME), "status": status})
    return out


# contract business-operations section 7: completed and not_applied are settled; unknown stays a discrepancy;
# in_progress settles or turns unknown by itself (engine-side rule 4), so it is re-read next run
_OUTCOME_RESULT = {"completed": SETTLED, "not_applied": SETTLED, "unknown": UNKNOWN_OUTCOME, "in_progress": PENDING}


def aged_discrepancies(entries: list[dict], now: int, max_age_seconds: int) -> list[dict]:
    """Keys still in discrepancy whose current run of discrepancies began more than `max_age_seconds` ago. Read
    from the journal, so it survives restarts of the job. `pending` neither starts nor ends a run; a finding that
    settles an engine record also clears that record's `engine:<ref>` key."""
    if type(max_age_seconds) is not int or max_age_seconds < 0:
        raise ReconcileError("max_age_seconds is required and must be a non-negative integer")
    since: dict[str, int] = {}
    latest: dict[str, dict] = {}
    for e in entries:
        k = e["key"]
        if e["result"] in DISCREPANCIES:
            since.setdefault(k, e["at"])
            latest[k] = e
        elif e["result"] != PENDING:
            since.pop(k, None)
            if e.get("engine_ref") and e["result"] == MATCHED:
                since.pop(f"engine:{e['engine_ref']}", None)
    return [{"key": k, "result": latest[k]["result"], "since": t, "age": now - t}
            for k, t in sorted(since.items()) if now - t > max_age_seconds]


def run_nightly(jobs: Iterable[tuple[str, str, str, Callable[[], int]]],
                on_alert: Callable[[str, dict], None]) -> dict[tuple[str, str, str], str]:
    """Run each (tenant, account, module) job on its own: one failing, or a failing alert channel, never stops
    the others."""
    status = {}
    for tenant_id, account, module, job in jobs:
        try:
            job()
            status[(tenant_id, account, module)] = "ok"
        except Exception as exc:
            status[(tenant_id, account, module)] = "failed"
            try:
                on_alert("job_failed", {"tenant_id": tenant_id, "account": account, "module": module,
                                        "error": type(exc).__name__})
            except Exception:
                status[(tenant_id, account, module)] = "failed_alert_lost"
    return status
