"""ToolPort for `metric.query` (OPR-006 slice 2, docs/product/semantic-layer.md).

The caller's tenant, user and roles come from the verified `ToolRequest`, never from the arguments; an argument
that is not a declared metric parameter is refused (MET-003). The model gets the metric result only, never events. The
person reads the figure from code (`said`), whatever the model writes.
What each role covers, may read and hides comes from the live setup at every call (`metrics/rights.py`): a person who
may see no figure is refused (MET-002) before the metric is looked up, with one answer for every id. A person who may
see others gets the answer for an id that does not exist (MET-001).
Refusals become contract errors with a `domain` block from the catalog. Anything else fails closed."""
from __future__ import annotations

from typing import Callable

from metrics import MetricError, MetricService, Principal
from metrics.rights import with_rights
from metrics.words import NOT_OFF, WHOLE, figure_lines
from toolapi.errors import build_error, internal_error, load_catalog

from .models import ToolRequest, ToolResponse

DOMAIN = {
    "MET-001": "metric_unknown",
    "MET-002": "metric_permission_denied",
    "MET-003": "metric_invalid_params",
    "MET-004": "metric_tenant_mismatch",
    "MET-005": "metric_currency_mismatch",
    "MET-006": "metric_bad_event_data",
    "MET-007": "metric_no_principal",
}
_SHOWN = ("metric_id", "label_key", "unit", "value", "currency", "params")


def _err(code: str, message_key: str) -> ToolResponse:
    return ToolResponse(status="error", error={"code": code, "message_key": message_key, "retryable": False, "details": {}})


class MetricToolPort:
    def __init__(self, service: MetricService, inner=None, catalog: dict | None = None, *,
                 blueprint: Callable[[str], dict]):
        """`blueprint(tenant_id)`: the live setup, never a copy that can lag."""
        self._svc, self._inner, self._catalog = service, inner, catalog or load_catalog()
        self._blueprint = blueprint

    def call(self, request: ToolRequest) -> ToolResponse:
        if request.tool != "metric.query":
            if self._inner is not None:
                return self._inner.call(request)
            return _err("unknown_tool", "errors.unknown_tool")
        try:
            args = dict(request.arguments) if isinstance(request.arguments, dict) else {}
            metric = args.pop("metric", None)
            if not request.tenant_id or not request.user_id:
                raise MetricError("MET-007")
            person, _ = with_rights(Principal(request.tenant_id, request.user_id, frozenset(request.role_ids or ())),
                                    self._blueprint(request.tenant_id), chat=True)
            if not self._svc.catalog(person):
                raise MetricError("MET-002")
            r = self._svc.get(person, metric, args)
            beside = [NOT_OFF] + [WHOLE] * (not {"branch_id", "customer_id"} & set(r["params"]))
            said = {lang: "\n".join([line, *(t[lang] for t in beside)]) for lang, line in figure_lines([r]).items()}
        except MetricError as e:
            return ToolResponse(status="error", error=build_error(DOMAIN[e.code], {}, self._catalog))
        except Exception:  # noqa: BLE001 - fail closed, no detail
            return ToolResponse(status="error", error=internal_error())
        out = {k: r[k] for k in _SHOWN}
        out["metric"] = out.pop("metric_id")
        return ToolResponse(status="ok", result=out, said=said)
