"""The two ways a webhook check can end badly."""


class Unverified(Exception):
    """The request failed its check: refused with 401, nothing is processed (EML-001)."""


class VerificationUnavailable(Exception):
    """The check could not be made now (no trusted certificate, provider host down): nothing is processed and
    the answer is 503, so the provider sends the event again instead of dropping a possible suppression."""
