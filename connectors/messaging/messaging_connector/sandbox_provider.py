"""Sandbox messaging provider and secret store: in memory, never opens a socket (contract section 12).

Stands in for a provider's test mode with test numbers and synthetic data only. Real Meta and SMS adapters, and how
each marks a test account (UNVERIFIED per provider), come with a later row.
"""


class ProviderRefused(Exception):
    """The provider refused the request: it was not sent (MSG-008)."""


class SandboxProvider:
    environment = "sandbox"

    def __init__(self):
        self.accounts = {}   # token bytes -> {"providerAccountId", "accountClass"}; accountClass None = unreadable
        self.outbox = []
        self.fail = False

    def read_account(self, token):
        """The provider's own account metadata for this token, or None when the adapter cannot read it."""
        view = self.accounts.get(token)
        return None if view is None else dict(view)

    def send(self, token, message):
        view = self.accounts.get(token)
        if view is None or view.get("accountClass") != "test":
            raise ProviderRefused("sandbox provider accepts test accounts only")
        if self.fail:
            raise ProviderRefused("sandbox refusal (test)")
        self.outbox.append(dict(message))
        return "sbx.%06d" % len(self.outbox)


class SecretStore:
    """Secret refs to (version, bytes), each readable by one identity only (contract section 7)."""

    READERS = {"token": "send_worker", "webhook": "webhook_endpoint"}

    def __init__(self):
        self._items = {}

    def put(self, ref, version, value, slot):
        if slot not in self.READERS:
            raise ValueError("unknown slot")
        self._items[ref] = (version, value, slot)

    def read(self, ref, reader):
        version, value, slot = self._items[ref]
        if self.READERS[slot] != reader:
            raise PermissionError("secret read by the wrong identity")
        return version, value
