"""Pack publishing errors. Codes are stable, messages are fixed and carry no content or caller input."""

CODES = {
    "PP-001": "input is not valid",
    "PP-002": "pack content is not valid",
    "PP-003": "edit is not allowed",
    "PP-010": "signer is not on the roster for this role",
    "PP-011": "the two sign-offs are the same person",
    "PP-012": "exactly one market accountant and one founder sign-off are required",
    "PP-013": "sign-off authentication is missing, stale or not bound",
    "PP-014": "signer signature is missing or does not verify",
    "PP-015": "sign-off does not cover this draft",
    "PP-016": "another person already signed for this role",
    "PP-017": "the staff account may not see or sign packs, or its session ended",
    "PP-020": "draft was altered since it was made",
    "PP-021": "version or base does not follow the published chain",
    "PP-022": "change kind and follow-up review do not match",
    "PP-023": "evidence and review reference are fixed at the first sign-off; other ones need a new version",
    "PP-024": "this version is already published",
    "PP-025": "the draft was changed by someone else at the same moment, nothing was saved",
    "PP-026": "a sign-off for this draft is not on record; sign the draft again",
    "PP-030": "audit write failed, nothing was published",
    "PP-031": "store error, nothing was published",
    "PP-032": "identity or the signer list did not answer, nothing was changed",
    "PP-040": "request id was already used for a different request",
    "PP-041": "the outcome is not known yet; the same request can be sent again and never acts twice",
    "PP-060": "change target is not allowed",
    "PP-061": "the index moved since this change was proposed",
    "PP-062": "change record is not valid",
    "PP-063": "a republish of an urgent version needs its follow-up review closed first",
}


class PublishError(Exception):
    def __init__(self, code: str):
        self.code = code if code in CODES else "PP-001"
        super().__init__(f"{self.code}: {CODES[self.code]}")
