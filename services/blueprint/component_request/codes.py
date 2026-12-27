"""Stable reason codes and statuses for the component request pipeline (BPL-016). Never renumber; add at the end."""
# statuses
REQUESTED, DRAFTED, IN_REVIEW, APPROVED, REJECTED, REFUSED = "requested", "drafted", "in_review", "approved", "rejected", "refused"
NEEDS_CLASSIFICATION = "needs_human_classification"   # not provably plain: a verified human attests the class
WITHDRAWN = "withdrawn"               # a person took the approval back; a human may reopen it (Eldon on PR 921, item 60)
DRAFTING_FAILED = "drafting_failed"   # parked for a human after repeated drafter failures; a human may reopen it
STATUSES = (REQUESTED, DRAFTED, IN_REVIEW, APPROVED, REJECTED, REFUSED, DRAFTING_FAILED, NEEDS_CLASSIFICATION, WITHDRAWN)
TERMINAL = {APPROVED, REJECTED, REFUSED, WITHDRAWN}   # DRAFTING_FAILED is parked, not terminal
TRANSITIONS = {REQUESTED: {DRAFTED, REFUSED, DRAFTING_FAILED, NEEDS_CLASSIFICATION}, NEEDS_CLASSIFICATION: {REQUESTED, DRAFTED, REFUSED}, DRAFTED: {IN_REVIEW}, IN_REVIEW: {APPROVED, REJECTED},
               APPROVED: {WITHDRAWN},
               DRAFTING_FAILED: {REQUESTED}, REJECTED: {REQUESTED}, WITHDRAWN: {REQUESTED}}   # the last three only through a human `reopen`

# reasons (each has ar and en labels in labels.json under "reason.<code>")
FORBIDDEN_SCOPE = "CRQ-001"       # ledger, tax, e-invoicing, payroll maths or audit: human-built path only
PER_CLIENT = "CRQ-002"            # a need for one client only: not generalisable
MALFORMED_INTAKE = "CRQ-003"      # the gap analysis request is not the expected shape
MALFORMED_DRAFT = "CRQ-004"       # the drafted output failed the closed-shape or manifest checks
HOSTILE_DRAFT = "CRQ-005"         # control or bidi characters, injection phrases, personal data or a secret in a draft
DRAFT_RISK = "CRQ-006"            # draft asks for a ledger, tax, stock or permission effect, or a verb agents may not own
IN_LIBRARY = "CRQ-007"            # the library already provides it
DUPLICATE = "CRQ-008"             # same stable key: the existing request is returned
NOT_GENERALISABLE = "CRQ-009"     # draft has no generalisation rationale or says tenant specific
BAD_TRANSITION = "CRQ-010"        # status machine violation
NOT_HUMAN = "CRQ-011"             # approval or rejection by something that is not a verified human reviewer
SELF_APPROVAL = "CRQ-012"         # the requester may not approve
DRAFT_TAMPERED = "CRQ-013"        # stored draft no longer matches its digest or no longer validates
BAD_CLOCK = "CRQ-014"             # timestamp is not a UTC ISO-8601 string
NOT_FOUND = "CRQ-015"
DRAFTER_FAILED = "CRQ-016"        # the drafting port raised or returned nothing
UNTRUSTED_TEXT = "CRQ-017"        # warning only: untrusted text was flagged and replaced by a slug


UNCLASSIFIED = "CRQ-018"          # no reviewed plain class for the need: default deny, a human classifies or builds it
RECORD_INVALID = "CRQ-019"        # a stored record is malformed or inconsistent (read from the store, never trusted)
NO_GENERALISATION = "CRQ-020"     # not shown to be generalisable: too few distinct tenants and no human attestation


TENANT_MISMATCH = "CRQ-021"       # the same caller session supplied two different tenants
INTEGRITY = "CRQ-022"             # record seal missing or wrong, or no integrity key configured to trust an approval
MONEY_FIELD = "CRQ-023"           # a human may not attest `plain` for a draft with a money-typed field
NOT_ATTESTED = "CRQ-024"          # approval needs a human risk-class attestation first
SAME_APPROVER = "CRQ-025"         # the second approval must come from another person than the first
FOUNDER_NEEDED = "CRQ-026"        # neither approver is a founder, or the host gave no readable list of founders
WARNING_NOT_SEEN = "CRQ-027"      # the factory would refuse this draft and the approver has not confirmed the warnings
CHECK_MISSING = "CRQ-028"         # the host gave no check for those warnings, or it failed
NOT_LATEST = "CRQ-029"            # an older sealed copy of the record was put back, or the store has no mark for it


class RequestError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message
