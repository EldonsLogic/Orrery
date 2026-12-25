"""Running a saved report from the chat (OPR-008, ADR-0168).

Who saved a report plays no part: the live setup (reports, readers, what each role covers) is read at every run and
decides whether this person may open it. Which roles the person holds comes from the verified request.
Checked in this order, and the first refusal ends the run before any record is read:
1. a verified person, and a setup that can be read;
2. a role the chat may act for and that covers the whole company, and no field that is hidden from any role of the person.
   Every figure covers the whole company and the metric layer cannot narrow one; nothing says which fields a figure is
   counted from, so one hidden field stops all of them (ADR-0153 item 7). Asked here, so that no host can forget it.
   Either refuses alike (RPT-011), before the report is looked up: the answer is the same for a report that exists and
   for one that does not;
3. the report has that role among its readers. If several of the person's roles are readers, all of them must cover the
   whole company (ADR-0153 item 4: scopes are never added up). Unknown and not shared answer alike (RPT-005);
4. the stored definition is valid (RPT-001) and every figure is one the person may read (RPT-004);
5. a filter is one branch of the live setup, and every figure is counted per branch (RPT-009, `filters.py`). The person
   names it, and code finds it (RPT-012: none fits, RPT-013: several do, asked back with their names), or the report holds
   it; one that the report holds cannot be swapped (RPT-014) and must still be in the setup (RPT-015);
6. the period fits the figures (RPT-010, `period.py`).
Then the records are read once and `MetricService` computes every figure, all of them or none."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

from metrics import MetricError, Principal

from .builder import ReportBuilder
from .errors import ReportError
from .filters import branch_of, branches, narrowed
from .period import company_day, counting, run_params

COMPANY = {"type": "company"}


class SavedReports:
    def __init__(self, metrics, *, blueprint: Callable[[str], dict], tenant_profile: Callable[[str], dict],
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        """`blueprint(tenant_id)`: the live setup, never a copy that can lag. `tenant_profile` and `now`: as for the
        report routes (currency and time zone; a clock with a zone)."""
        self._metrics = metrics
        self._blueprint, self._profile, self._now = blueprint, tenant_profile, now

    def run(self, principal, report_id, *, period=None, as_of=None, filters=None) -> dict:
        """`{"report_id", "rows", "counting"}` or a `ReportError`. A record of another tenant raises `MET-004` as is."""
        p = ReportBuilder._principal(principal)
        try:
            setup = self._blueprint(p.tenant_id)
            mine, hidden, reports = _setup(setup, p.role_ids)
        except Exception:
            raise ReportError("RPT-007") from None
        if mine and (hidden or not any(mine.values())):
            raise ReportError("RPT-011")
        report = _opened(reports, report_id, mine)
        p = Principal(p.tenant_id, p.user_id, frozenset(r for r, whole in mine.items() if whole))
        definition = ReportBuilder.check_definition(report)
        builder = ReportBuilder(self._metrics, None, branches=lambda _tenant: branches(setup))
        asked = filters not in (None, {})
        try:
            grains = builder.grains(p, definition, by_branch=asked)
        except ReportError as e:
            raise ReportError("RPT-015") if e.code == "RPT-012" else e from None
        if asked:
            definition = narrowed(definition, filters, _live(setup))
        try:
            now = self._now()
            currency, zone, today = company_day(self._profile(p.tenant_id), now)
        except Exception:
            raise ReportError("RPT-007") from None
        params = run_params(grains, period, as_of, today)
        try:
            records = self._metrics.snapshot(p)
        except MetricError:
            raise
        except Exception:
            raise ReportError("RPT-007") from None
        out = builder.run(p, definition, {**params, "currency": currency}, events=records, cache=False)
        branch = _live(setup)[branch_of(definition)] if "filters" in definition else None
        return {"report_id": out["report_id"], "rows": out["rows"], "counting": counting(params, zone, now, branch)}


def _live(setup: dict) -> dict:
    try:
        return branches(setup)
    except Exception:
        raise ReportError("RPT-007") from None


def _setup(bp: dict, role_ids) -> tuple:
    """(the person's roles that the chat may act for -> does it cover the whole company, is a field hidden from any role
    of the person, the stored reports)"""
    held = [r for r in bp["roles"] if r["id"] in role_ids]
    entities = {e["id"]: e for e in bp["entities"]}
    hidden = any(_hides(r["id"], p, entities) for r in held for p in r["permissions"])
    mine = {r["id"]: r["scope"] == COMPANY for r in held if r.get("canUseChatActions", True) is True}
    return mine, hidden, list(bp.get("reports") or [])


def _hides(role: str, permission: dict, entities: dict) -> bool:
    """A field of this record type, or of the rows inside it, is kept from the role (as `field_access` of the tool
    generator reads the setup)."""
    entity = entities[permission["entity"]]
    rows = [entities[r["target"]] for r in entity.get("relations") or [] if r.get("kind") == "child_table"]
    return bool(permission.get("hiddenFields")) or any(
        f.get("visibleToRoles") and role not in f["visibleToRoles"] for e in (entity, *rows) for f in e.get("fields") or [])


def _opened(reports: list, report_id, mine: dict) -> dict:
    found = [r for r in reports if isinstance(r, dict) and isinstance(report_id, str) and r.get("id") == report_id]
    readers = found[0].get("visibleToRoles") if len(found) == 1 else None
    opens = [mine[r] for r in mine if r in readers] if isinstance(readers, list) else []
    if not opens or not all(opens):
        raise ReportError("RPT-005")
    return found[0]
