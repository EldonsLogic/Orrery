"""Sandbox email provider: records messages in memory, never opens a socket.

DSC-026 first slice. Real adapters (SES, Postmark, SendGrid, Mailgun) come
later; this fake stands in for a provider's test mode with synthetic data only.
"""


class ProviderRefused(Exception):
    """The provider refused before accepting the message: it was certainly not sent."""


class SandboxProvider:
    environment = "sandbox"

    def __init__(self, fail=False):
        self.outbox = []
        self.fail = fail

    def send(self, message):
        if message.get("environment") != "sandbox":
            raise RuntimeError("sandbox provider refuses a non-sandbox message")
        if self.fail:
            raise ProviderRefused("sandbox provider refusal (test)")
        self.outbox.append(dict(message))
        return "sbx_%d" % len(self.outbox)
