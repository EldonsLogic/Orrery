"""Messaging and SMS connector (DSC-024), built from contracts/connector-messaging.md 0.3.0 (DSC-022, ADR-0078,
ADR-0123, ADR-0149).

Sandbox only: test accounts, synthetic contacts, no network, no engine writes. ``Connector`` ties the parts together.
"""
from datetime import timedelta, timezone

from .consent import ConsentLedger
from .contract import Refused, iso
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
        self.ledger = ConsentLedger(self.now, self.first_receipt_for, self.keyword_source, self.audit)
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

    def first_receipt_for(self, tenant, message_id):
        """The kept first receipt of an undated STOP's source message (rule 37), looked up in the revoke's own tenant
        only (review La of 739ab1a9)."""
        m = self.registry.inbound.get((tenant, message_id))
        if m is None:
            return None
        return self.durable.first_receipt(m["webhook"]["dedupKey"]) or m["webhook"]["receivedAt"]

    def keyword_source(self, tenant, message_id):
        """The stored inbound message, its conversation and its matched keyword, for a keyword grant (rules 18, 19)."""
        reg = self.registry
        msg = reg.inbound.get((tenant, message_id))
        if msg is None:
            return None
        return msg, reg.conversations.get((tenant, msg["conversationId"])), reg.keyword_match.get((tenant, message_id))

    def void(self, tenant, user, confirmation_id, approval_id, job=None):
        """A payloadHash mismatch voids the confirmation and the approval (rule 20), only when the confirmation is the
        calling user's own, and the approval only when it binds that confirmation's payload or the platform job's
        manifest holding it, so nobody can void a colleague's (review L2)."""
        cnf = self.registry.confirmations.get((tenant, confirmation_id))
        if cnf is None or cnf.get("userId") != user:
            return
        cnf["void"] = True
        apr = self.registry.approvals.get((tenant, approval_id))
        in_job = (job is not None and apr is not None and apr["boundHash"] == job.get("approvedManifestHash")
                  and cnf["payloadHash"] in job.get("payloadHashes", ()))
        if apr is not None and (apr["boundHash"] == cnf["payloadHash"] or in_job):
            apr["void"] = True

    def connect(self, draft):
        return self.registry.connect(draft, self.send_worker, self.now())

    def register_endpoint(self, endpoint_id, kind, secret_ref, channel_account_ref=None, ip_allowlist=()):
        """The replay window is the capability's ``webhook.replayWindowSeconds``, never an endpoint value (review L4)."""
        self.registry.endpoints[endpoint_id] = {"kind": kind, "secretRef": secret_ref,
                                                "channelAccountRef": channel_account_ref,
                                                "ipAllowlist": frozenset(ip_allowlist)}

    def receive(self, endpoint_id, raw_body, headers, source_ip=None, path_secret=None):
        return receive(self, endpoint_id, raw_body, headers, source_ip, path_secret)

    def execute_send(self, send, caller, envelope=None, job=None):
        return execute_send(self, send, caller, envelope, job)

    def sweep(self):
        before = len(self.durable.dropped)
        self.durable.sweep(self._iso_now())
        self.report_dropped(before)

    def report_dropped(self, before):
        """Alert and audit parked statuses the store dropped since ``before`` (sweep, registration or park, review L9)."""
        for account, pmid, status in self.durable.dropped[before:]:
            self.alert("MSG-013", channelAccountRef=account, providerMessageId=pmid, status=status)
            self.audit("message.status_dropped", None, {"channelAccountRef": account, "status": status})

    def purge(self):
        """Dedup keys and withdrawal marks go once the longest dedupRetentionHours of any account has passed (rules 26,
        36, 50). Whoever hosts the connector runs it on a timer, like ``sweep``."""
        hours = [c["webhook"]["dedupRetentionHours"] for c in self.registry.capabilities.values()]
        if hours:
            self.durable.purge_dedup(iso(self.now() - timedelta(hours=max(hours))))

    def is_withdrawn(self, tenant, message_id):
        """Whoever holds a copy of a message's words asks this before using it (rule 49), because the object can be lost
        on the way. Read from the message's own record, so it stays true after the mark is purged. An unknown message, or
        another tenant's, is refused, never answered with no."""
        reg = self.registry
        return reg.tenant_ref(reg.inbound, tenant, message_id)["content"]["type"] == "withdrawn"

    def _iso_now(self):
        return iso(self.now())
