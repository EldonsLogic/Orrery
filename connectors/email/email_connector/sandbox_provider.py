"""Sandbox email provider: records messages in memory, never opens a socket.

DSC-026 first slice. Real adapters (SES, Postmark, SendGrid, Mailgun) come
later; this fake stands in for a provider's test mode with synthetic data only.
"""


class SandboxProvider:
    environment = "sandbox"

    def __init__(self, fail=False):
        self.outbox = []
        self.fail = fail

    def send(self, message):
        if message.get("environment") != "sandbox":
            raise RuntimeError("sandbox provider refuses a non-sandbox message")
        if self.fail:
            raise RuntimeError("sandbox provider failure (test)")
        self.outbox.append(dict(message))
        return "sbx_%d" % len(self.outbox)
