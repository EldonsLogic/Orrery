"""Refusal codes. Messages carry no data values; customer text comes from the i18n catalog by `code`."""

CODES = {
    "RPT-001": "invalid_definition",
    "RPT-002": "no_metrics_available",
    "RPT-003": "unknown_metric",
    "RPT-004": "metric_not_permitted",
    "RPT-005": "viewer_not_permitted",
    "RPT-006": "draft_failed",
    "RPT-007": "metric_refused",
    "RPT-008": "unverified_figure",
}


class ReportError(Exception):
    def __init__(self, code: str):
        self.code = code
        self.reason = CODES[code]
        super().__init__(f"{code} {self.reason}")
