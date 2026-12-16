"""Messaging and SMS connector (DSC-024), built from contracts/connector-messaging.md 0.1.0 (DSC-022, ADR-0078).

Sandbox only: test accounts, synthetic contacts, no network, no engine writes. ``Connector`` ties the parts together.
"""
from datetime import timezone

from .consent import ConsentLedger
from .contract import Refused
from .durable import DurableStore
from .registry import Registry, SendWorker
from .sandbox_provider import SandboxProvider, SecretStore
from .send import execute_send
from .webhook import receive

__all__ = ["Connector", "Refused"]


class Connector:
    def __init__(self, db_path, clock):
        self._clock = clock
        self.registry = Registry()
        self.durable = DurableStore(db_path)
        self.secrets = SecretStore()
        self.provider = SandboxProvider()
        self.send_worker = SendWorker(self.secrets, self.provider)
        self.ledger = ConsentLedger(self.now, self.first_receipt_for)
        self.idempotency = {}
        self.sent_today = {}
        self.audit_log = []
        self.alerts = []

    def now(self):
        t = self._clock()
        if t.tzinfo is None or t.utcoffset() != timezone.utc.utcoffset(None):
            raise Refused("clock_not_utc")
        return t

    def audit(self, event, tenant, data):
        """Audit and event record: refs and hashes only, never message text (section 10)."""
        self.audit_log.append({"event": event, "tenantId": tenant, **data})

    def alert(self, code, **data):
        self.alerts.append({"code": code, **data})

    def first_receipt_for(self, message_id):
        """The kept first receipt of an undated STOP's source message (rule 37)."""
        for (_, mid), m in self.registry.inbound.items():
            if mid == message_id:
                return self.durable.first_receipt(m["webhook"]["dedupKey"]) or m["webhook"]["receivedAt"]
        return None

    def void(self, tenant, confirmation_id, approval_id):
        """A payloadHash mismatch voids the confirmation and the approval (rule 20)."""
        for table, ref in ((self.registry.confirmations, confirmation_id), (self.registry.approvals, approval_id)):
            if ref is not None and (tenant, ref) in table:
                table[(tenant, ref)]["void"] = True

    def connect(self, draft):
        return self.registry.connect(draft, self.send_worker, self.now())

    def register_endpoint(self, endpoint_id, kind, secret_ref, channel_account_ref=None, ip_allowlist=(),
                          replay_window_seconds=None):
        self.registry.endpoints[endpoint_id] = {"kind": kind, "secretRef": secret_ref,
                                                "channelAccountRef": channel_account_ref,
                                                "ipAllowlist": frozenset(ip_allowlist),
                                                "replayWindowSeconds": replay_window_seconds}

    def receive(self, endpoint_id, raw_body, headers, source_ip=None, path_secret=None):
        return receive(self, endpoint_id, raw_body, headers, source_ip, path_secret)

    def execute_send(self, send, caller, envelope=None, job=None):
        return execute_send(self, send, caller, envelope, job)

    def sweep(self):
        before = len(self.durable.dropped)
        self.durable.sweep(self._iso_now())
        for account, pmid, status in self.durable.dropped[before:]:
            self.alert("MSG-013", channelAccountRef=account, providerMessageId=pmid, status=status)
            self.audit("message.status_dropped", None, {"channelAccountRef": account, "status": status})

    def _iso_now(self):
        from .contract import iso
        return iso(self.now())
