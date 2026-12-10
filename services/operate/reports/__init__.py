"""Report builder (OPR-008): request text -> validated Blueprint report definition -> figures computed by code.

The model only drafts a definition (metric refs, labels, roles); every figure comes from the semantic layer
(`metrics.MetricService`), and any number the model writes about a result is checked against those figures.
No model calls here (the drafter is an injected port); no engine calls. Fails closed with coded `RPT-` refusals.
"""
from .errors import ReportError

__all__ = ["ReportBuilder", "ReportError"]


def __getattr__(name):
    """The builder loads on first use: the agent runtime imports `reports.errors` only, and must not need the
    semantic layer (`services/blueprint` has its own `metrics` package, which would shadow it)."""
    if name == "ReportBuilder":
        from .builder import ReportBuilder
        return ReportBuilder
    raise AttributeError(name)
