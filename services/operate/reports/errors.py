"""Refusal codes. Codes and messages carry no data values; customer text comes from the i18n catalog by `catalog_id`.
Only `said` of RPT-013 holds names of branches, for the person."""

CODES = {
    "RPT-001": "invalid_definition",
    "RPT-002": "no_metrics_available",
    "RPT-003": "unknown_metric",
    "RPT-004": "metric_not_permitted",
    "RPT-005": "viewer_not_permitted",
    "RPT-006": "draft_failed",
    "RPT-007": "metric_refused",
    "RPT-008": "unverified_figure",
    "RPT-009": "option_not_supported",
    "RPT-010": "period_not_valid",
    "RPT-011": "not_for_role",
    "RPT-012": "branch_not_valid",
    "RPT-013": "branch_not_clear",
    "RPT-014": "branch_fixed",
    "RPT-015": "branch_gone",
    "RPT-016": "not_available",
}


def catalog_id(code) -> str | None:
    """Id of the code's entry in contracts/tool-api-error-catalog.json; None for a code this package does not have."""
    return f"report_{CODES[code]}" if isinstance(code, str) and code in CODES else None


class ReportError(Exception):
    def __init__(self, code: str, said: dict | None = None):
        """`said` ({"ar", "en"}): the sentence for the person where it holds names of the setup. Never for the model."""
        self.code, self.said = code, said
        self.reason = CODES[code]
        super().__init__(f"{code} {self.reason}")
