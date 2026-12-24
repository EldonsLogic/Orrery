"""Tenant upgrade scheduling errors. Codes are stable, messages are fixed and carry no content or caller input."""

CODES = {
    "PU-001": "input is not valid",
    "PU-002": "cohorts or windows are not valid",
    "PU-011": "this person or service may not take this action",
    "PU-012": "step-up authentication is missing or stale",
    "PU-013": "the roll-back has no valid founder approval for this schedule",
    "PU-020": "the schedule's state does not allow this action",
    "PU-021": "target version is not allowed",
    "PU-022": "schedule not found",
    "PU-023": "another schedule for this market is still open",
    "PU-030": "audit write failed, nothing was changed",
    "PU-031": "store or registry error, nothing was changed",
    "PU-040": "request id was already used for a different request",
}


class UpgradeError(Exception):
    def __init__(self, code: str):
        self.code = code if code in CODES else "PU-001"
        super().__init__(f"{self.code}: {CODES[self.code]}")
