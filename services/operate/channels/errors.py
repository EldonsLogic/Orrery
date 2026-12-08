"""Channel failures and the closed reason codes (OPR-015).

Reasons are internal codes returned in a `Delivery`; none carries tenant, user or provider detail. The admin-facing
text lives only in the web catalog under `channels.errors.<code>` (web/app/messages/{en,ar}.json); this module holds
codes and keys, never text."""
from __future__ import annotations

TABLE = frozenset({
    "channel_disabled", "tenant_not_cleared", "no_consent", "consent_revoked", "no_binding", "binding_expired",
    "budget_exhausted", "lint_failed", "template_unavailable", "adapter_failed", "store_unavailable",
    "audit_unavailable", "invalid_notification", "duplicate",
})


class ChannelFailure(Exception):
    """A refusal expressed as a code from `TABLE`; an unknown code becomes `invalid_notification`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code if code in TABLE else "invalid_notification"


def render(code: str) -> dict:
    code = code if code in TABLE else "invalid_notification"
    return {"code": code, "message_key": f"channels.errors.{code}"}
