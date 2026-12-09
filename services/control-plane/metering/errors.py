"""Metering errors. Codes only, no secrets, no caller input in messages."""

MESSAGES = {
    "MTR-001": "invalid plan or allowance definition",
    "MTR-003": "invalid input",
    "MTR-010": "caller is not a verified, live, tenant-bound session",
    "MTR-020": "no allowance is defined for this module, category, market and scope",
    "MTR-021": "tenant has no plan",
    "MTR-022": "allowance used up",
    "MTR-030": "request id already used for a different count",
    "MTR-031": "clock is invalid or went backwards",
    "MTR-050": "store or plan directory error",
}


class MeterError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(f"{code}: {MESSAGES.get(code, 'metering error')}")
