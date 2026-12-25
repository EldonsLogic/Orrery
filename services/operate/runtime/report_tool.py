"""ToolPort for `report.run` (OPR-008, ADR-0168): a saved report, run for the month or day the person chose.

The caller's tenant, user and roles come from the verified `ToolRequest`, never from the arguments. The model gets the
figures and the rule they are counted by, never records, sequence numbers, report names or the id of a branch. The person reads both from
code (`said`), whatever the model writes. Report refusals keep their `RPT-` code, whose class and words come from
the catalog. Anything else fails closed."""
from __future__ import annotations

import logging

from metrics import MetricError, Principal
from metrics.words import figure_lines
from reports.errors import ReportError
from reports.filters import FIELD
from reports.run import SavedReports
from toolapi.errors import build_error, internal_error, load_catalog

from .metric_tool import DOMAIN
from .models import ToolRequest, ToolResponse

log = logging.getLogger("agent_runtime")
_ARGS = frozenset({"report_id", "period", "as_of", "filters"})
_SHOWN = ("label_key", "unit", "value", "currency")


def _err(code: str) -> ToolResponse:
    return ToolResponse(status="error", error={"code": code, "message_key": f"errors.{code}", "retryable": False,
                                               "details": {}})


class ReportToolPort:
    def __init__(self, saved: SavedReports, inner=None, catalog: dict | None = None):
        self._saved, self._inner, self._catalog = saved, inner, catalog or load_catalog()
        self.supports_propose = getattr(inner, "supports_propose", False)  # the loop asks the outermost port

    def call(self, request: ToolRequest) -> ToolResponse:
        if request.tool != "report.run":
            return self._inner.call(request) if self._inner is not None else _err("unknown_tool")
        args = request.arguments
        if not isinstance(args, dict) or not set(args) <= _ARGS or not isinstance(args.get("report_id"), str):
            return _err("invalid_arguments")
        try:
            principal = Principal(tenant_id=request.tenant_id, user_id=request.user_id,
                                  role_ids=frozenset(request.role_ids or ()))
            r = self._saved.run(principal, args["report_id"], period=args.get("period"), as_of=args.get("as_of"),
                                filters=args.get("filters"))
            rows = [{"metric": x["metric_id"], **{k: x[k] for k in _SHOWN},
                     "params": {k: v for k, v in x["params"].items() if k != FIELD}} for x in r["rows"]]
            said = {lang: f"{lines}\n{r['counting'][lang]}" for lang, lines in figure_lines(r["rows"], r["branch"]).items()}
            return ToolResponse(status="ok", result={"report_id": r["report_id"], "rows": rows,
                                                     "counting": r["counting"]}, said=said)
        except ReportError as e:
            return ToolResponse(status="error", error={"code": e.code}, said=e.said)
        except MetricError as e:
            if e.code == "MET-004":
                log.error("agent runtime report run refused: a record of another tenant")
            return ToolResponse(status="error", error=build_error(DOMAIN[e.code], {}, self._catalog))
        except Exception:  # noqa: BLE001 - fail closed, no detail
            return ToolResponse(status="error", error=internal_error())
