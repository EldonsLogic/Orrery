"""Typed identity errors. Messages are fixed per code and never carry secrets,
tokens, keys or personal data; callers may show the code, not the cause."""

MESSAGES = {
    "IDN-001": "token is malformed",
    "IDN-002": "token algorithm or header not allowed",
    "IDN-003": "token signature invalid",
    "IDN-004": "token expired",
    "IDN-005": "token not yet valid",
    "IDN-006": "token issuer, audience or realm not accepted here",
    "IDN-007": "token tenant does not match this tenant",
    "IDN-008": "token claims not as expected",
    "IDN-009": "membership not active or session revoked",
    "IDN-010": "person or staff identity unknown or disabled",
    "IDN-011": "tenant not active",
    "IDN-012": "roles could not be resolved",
    "IDN-013": "multi-factor authentication required",
    "IDN-014": "multi-factor enrolment required for this role",
    "IDN-015": "only the tenant owner may change this setting",
    "IDN-020": "refresh token invalid",
    "IDN-021": "refresh token reused; session family revoked",
    "IDN-030": "caller lacks invite permission",
    "IDN-031": "invite unknown or already used",
    "IDN-032": "invite expired",
    "IDN-033": "invite channel not verified for this person",
    "IDN-034": "invite request invalid",
    "IDN-040": "approver is not an owner or admin of this tenant",
    "IDN-041": "support grant cannot be self-approved",
    "IDN-042": "support grant not active",
    "IDN-043": "support grant request invalid",
    "IDN-044": "support grant does not cover this scope",
    "IDN-045": "too many pending support grant requests",
    "IDN-060": "verification failed",
    "IDN-061": "too many attempts; try again later",
    "IDN-062": "factor enrolment or removal not allowed",
    "IDN-063": "factor unknown",
    "IDN-064": "multi-factor service unavailable",
    "IDN-065": "step-up grant invalid, used, expired or for another action",
    "IDN-050": "unknown realm",
    "IDN-070": "principal kind not allowed for this action",
    "IDN-071": "restricted staff change refused",
    "IDN-072": "contact channel not valid",
    "IDN-073": "staff change request unknown, expired or already decided",
    "IDN-074": "staff change outcome not known yet",
    "IDN-075": "account record changed by another request",
    "IDN-076": "staff change already applied",
    "IDN-077": "agent grant unknown, inactive, changed or for another agent",
    "IDN-078": "agent run check could not read the grant, run or principal",
    "IDN-079": "agent run unknown, ended or not started as asked",
    "IDN-051": "identity configuration invalid",
}


# Plain words for the gateway to show (Q-431). Codes stay internal; these name what
# to do next. Codes without an entry fall back to a generic line.
PUBLIC_TEXT = {
    "IDN-065": "This approval needs a fresh check with your second factor. Confirm with "
               "your authenticator again, then retry.",
    "IDN-070": "This action needs a signed-in person, not a service or an agent. "
               "Sign in again with your own staff account.",
    "IDN-071": "Your account may not make this staff change. Ask a platform admin to "
               "do it, or to approve it.",
    "IDN-072": "The contact address or phone number is not valid. Check it and try again.",
    "IDN-073": "This staff change request is no longer open. Ask a platform admin to "
               "send a new request.",
    "IDN-074": "We could not confirm that this staff change was saved and announced. Wait "
               "a minute, then approve it again to finish it.",
    "IDN-075": "Your account was changed by another request at the same moment. "
               "Try again.",
    "IDN-076": "This staff change is already applied. Nothing more is needed.",
}
GENERIC_PUBLIC_TEXT = "That did not work. Sign in again, or ask a platform admin."


def public_text(code: str) -> str:
    return PUBLIC_TEXT.get(code, GENERIC_PUBLIC_TEXT)


class IdentityError(Exception):
    """Every identity failure. `code` is stable; the message is generic. `reason` is
    an internal sub-reason for the audit detail only (never shown to a user)."""

    def __init__(self, code: str, reason: str = ""):
        if code not in MESSAGES:
            code = "IDN-051"
        self.code = code
        self.reason = reason
        super().__init__(f"{code}: {MESSAGES[code]}")

    @property
    def public_message(self) -> str:
        return public_text(self.code)
