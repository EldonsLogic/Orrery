"""ReportBuilder. See package docstring and README.md.

`drafter(principal, request_text, catalog) -> dict` is an injected port. It sees the caller's metric catalog
(ids, label keys, units, grains) and the user's request as data, never the events. Its output is untrusted:
it is checked against the Blueprint `report` shape and the caller's own permissions before anything is returned.
"""
from __future__ import annotations

import copy
import re
import unicodedata

from metrics import MetricError, Principal

from .errors import ReportError

_ID = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_REF = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}$")
_DISPLAYS = ("table", "kpi", "line", "bar", "pie")
_KEYS = {"id", "kind", "labels", "entity", "metrics", "filters", "visibleToRoles", "schedule", "provenance"}
_DRAFT_KEYS = _KEYS - {"provenance"}
_METRIC_KEYS = {"ref", "display", "groupBy"}
MAX_REQUEST = 5000
PROVENANCE = {"source": "interview", "ref": "report_builder", "humanEdited": False}
_NUM = re.compile(r"[0-9]+(?:[.,][0-9]+)*")


def _text(v) -> bool:
    return isinstance(v, str) and 1 <= len(v) <= 200


class ReportBuilder:
    def __init__(self, metric_service, drafter):
        self._svc = metric_service
        self._drafter = drafter

    # ---- draft -------------------------------------------------------------------------------------------
    def draft(self, principal, request_text) -> dict:
        p = self._principal(principal)
        if not isinstance(request_text, str) or not request_text.strip() or len(request_text) > MAX_REQUEST:
            raise ReportError("RPT-001")
        try:
            catalog = self._svc.catalog(p)
        except MetricError:
            raise ReportError("RPT-007") from None
        if not catalog:
            raise ReportError("RPT-002")
        try:
            raw = self._drafter(p, request_text, copy.deepcopy(catalog))
        except Exception:
            raise ReportError("RPT-006") from None
        if not isinstance(raw, dict):
            raise ReportError("RPT-006")
        report = {k: copy.deepcopy(v) for k, v in raw.items() if k != "provenance"}
        self._shape(report, _DRAFT_KEYS)
        allowed = {m["id"] for m in catalog}
        for m in report["metrics"]:
            if m["ref"] not in self._svc._reg:
                raise ReportError("RPT-003")
            if m["ref"] not in allowed:
                raise ReportError("RPT-004")
        # visibility may not widen access: each viewer role must be able to read every metric in the report
        for ref in (m["ref"] for m in report["metrics"]):
            if not set(report["visibleToRoles"]) <= self._svc._reg[ref].roles:
                raise ReportError("RPT-005")
        report["provenance"] = dict(PROVENANCE)
        return report

    # ---- run ---------------------------------------------------------------------------------------------
    def run(self, principal, report, params) -> dict:
        p = self._principal(principal)
        if not isinstance(report, dict):
            raise ReportError("RPT-001")
        r = {k: v for k, v in report.items() if k != "provenance"}
        self._shape(r, _DRAFT_KEYS)
        if not isinstance(params, dict):
            raise ReportError("RPT-001")
        if not (p.role_ids & set(r["visibleToRoles"])):
            raise ReportError("RPT-005")
        rows = []
        for m in r["metrics"]:
            d = self._svc._reg.get(m["ref"])
            if d is None:
                raise ReportError("RPT-003")
            keys = {"period" if d.grain == "month" else "as_of"} | ({"currency"} if d.unit == "money" else set())
            try:
                res = self._svc.get(p, m["ref"], {k: v for k, v in params.items() if k in keys})
            except MetricError as e:
                raise ReportError("RPT-004" if e.code == "MET-002" else "RPT-007") from None
            rows.append({"metric_id": res["metric_id"], "label_key": res["label_key"], "unit": res["unit"],
                         "display": m.get("display", "table"), "params": res["params"],
                         "currency": res["currency"], "value": res["value"], "watermark": res["watermark"]})
        return {"report_id": r["id"], "labels": r["labels"], "rows": rows}

    # ---- narrative check ---------------------------------------------------------------------------------
    @staticmethod
    def check_narrative(result, text) -> bool:
        """Every number the model wrote must equal a computed figure or a param (period, date) of the result.
        Digits are normalised (Arabic-Indic, Arabic decimal separator). Anything else is refused."""
        if not isinstance(result, dict) or not isinstance(text, str):
            raise ReportError("RPT-008")
        known = set()
        for row in result.get("rows", []):
            known.add(_norm(str(row["value"])))
            for v in row.get("params", {}).values():
                known.update(_norm(x) for x in _NUM.findall(_digits(str(v))))
        for tok in _NUM.findall(_digits(text)):
            tok = _norm(tok)
            if tok not in known:
                raise ReportError("RPT-008")
        return True

    # ---- helpers -----------------------------------------------------------------------------------------
    @staticmethod
    def _principal(principal):
        if not isinstance(principal, Principal) or not principal.tenant_id or not principal.user_id:
            raise ReportError("RPT-007")
        return principal

    @staticmethod
    def _shape(r, allowed_keys):
        if set(r) - allowed_keys or not {"id", "kind", "labels", "metrics", "visibleToRoles"} <= set(r):
            raise ReportError("RPT-001")
        if not isinstance(r["id"], str) or not _ID.match(r["id"]) or r["kind"] not in ("report", "dashboard"):
            raise ReportError("RPT-001")
        lab = r["labels"]
        if not isinstance(lab, dict) or set(lab) != {"ar", "en"} or not all(_text(v) for v in lab.values()):
            raise ReportError("RPT-001")
        ms = r["metrics"]
        if not isinstance(ms, list) or not ms or len(ms) > 20:
            raise ReportError("RPT-001")
        for m in ms:
            if not isinstance(m, dict) or set(m) - _METRIC_KEYS or not isinstance(m.get("ref"), str) \
                    or not _REF.match(m["ref"]) or m.get("display", "table") not in _DISPLAYS:
                raise ReportError("RPT-001")
            if "groupBy" in m:  # no dimensions are sliceable in v0 (semantic layer), so none may be requested
                raise ReportError("RPT-001")
        roles = r["visibleToRoles"]
        if not isinstance(roles, list) or not roles or not all(isinstance(x, str) and _ID.match(x) for x in roles):
            raise ReportError("RPT-001")
        if "filters" in r or "schedule" in r or "entity" in r:  # v0: metric refs only; filters need dimensions
            raise ReportError("RPT-001")


def _digits(s: str) -> str:
    out = []
    for ch in s:
        if ch == "٫":
            out.append(".")
        elif ch == "٬":
            out.append(",")
        elif ch.isdigit():
            out.append(str(unicodedata.digit(ch, 0)) if unicodedata.digit(ch, None) is not None else ch)
        else:
            out.append(" " if ch == "-" else ch)
    return "".join(out)


def _norm(tok: str) -> str:
    return tok.replace(",", "")
