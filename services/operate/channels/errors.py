"""Channel failures and the closed reason codes (OPR-015).

Reasons are internal codes returned in a `Delivery`; none carries tenant, user or provider detail. The admin-facing
text lives only in the web catalog under `channels.errors.<code>` (web/app/messages/{en,ar}.json); this module holds
codes and keys, never text."""
from __future__ import annotations

TABLE = frozenset({
    "channel_disabled", "tenant_not_cleared", "no_consent", "consent_revoked", "no_binding", "binding_expired",
    "budget_exhausted", "lint_failed", "template_unavailable", "adapter_failed", "store_unavailable",
    "audit_unavailable", "invalid_notification", "duplicate", "person_share_used",
})
# A send that passed its time limit. It is no refusal, so it is outside TABLE: the message may be out, and its text
# (`channels.errors.outcome_unknown`) says so. No screen may show it as "not sent".
OUTCOME_UNKNOWN = "outcome_unknown"
# Why a guard refused, for the audit row only: a fixed word, never the address or a part of it.
DETAILS = frozenset({"address_format", "push_host", "push_hosts_unreadable", "send_limit_unreadable",
                     "redirects_not_refused", "sends_in_flight", "tenant_sends_in_flight", "role_removed", "inbox",
                     "not_a_member"})


class ChannelFailure(Exception):
    """A refusal expressed as a code from `TABLE`; an unknown code becomes `invalid_notification`. `detail` is one of
    `DETAILS` or None."""

    def __init__(self, code: str, detail: str | None = None):
        super().__init__(code)
        self.code = code if code in TABLE else "invalid_notification"
        self.detail = detail if detail in DETAILS else None


class NotSent(Exception):
    """What an adapter raises when the message is certainly not out: the provider refused it, or was never reached."""


# What a signed-in person reads while linking a phone or opening a link: `channels.person.<code>`. Each names the way out.
PERSON = frozenset({
    "signed_out", "confirm_identity", "not_offered", "no_role", "phone_format", "too_many_codes", "too_many_tries",
    "code_not_sent", "code_wrong", "code_closed", "phone_taken", "link_used", "link_expired", "link_unknown", "try_again",
})


class PersonRefused(Exception):
    """A refusal for the person in front of the screen, as a code from `PERSON`; an unknown one becomes `try_again`."""

    def __init__(self, code: str):
        self.code = code if code in PERSON else "try_again"
        self.message_key = f"channels.person.{self.code}"
        super().__init__(self.code)


def render(code: str) -> dict:
    code = code if code in TABLE or code == OUTCOME_UNKNOWN else "invalid_notification"
    return {"code": code, "message_key": f"channels.errors.{code}"}
