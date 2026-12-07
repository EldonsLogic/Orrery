"""Report builder (OPR-008): request text -> validated Blueprint report definition -> figures computed by code.

The model only drafts a definition (metric refs, labels, roles); every figure comes from the semantic layer
(`metrics.MetricService`), and any number the model writes about a result is checked against those figures.
No model calls here (the drafter is an injected port); no engine calls. Fails closed with coded `RPT-` refusals.
"""
from .builder import ReportBuilder
from .errors import ReportError

__all__ = ["ReportBuilder", "ReportError"]
