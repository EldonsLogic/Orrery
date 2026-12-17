"""A synthetic sandbox world for the DSC-024 tests, built from the contract fixtures (contracts/examples).

Test numbers and synthetic data only. Secrets are random bytes made at run time; nothing here is a real credential.
"""
import copy
import hashlib
import hmac
import json
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
REPO = HERE.parents[2]
EX = REPO / "contracts" / "examples"

from messaging_connector import Connector  # noqa: E402
from messaging_connector.contract import payload_hash, sha  # noqa: E402
from messaging_connector.durable import DurableStore  # noqa: E402

T, OTHER = "t_demo_trading", "t_other_co"
NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
WA_NUMBER, SMS_NUMBER, FB_PSID = "+966500000042", "+966500000044", "7700000000000042"


def load(name):
    return json.loads((EX / name).read_text(encoding="utf-8"))


def fx(name):
    return load("connector-messaging-%s.json" % name)


CAP_WA, CAP_FB, CAP_SMS = fx("capability-whatsapp"), fx("capability-messenger"), fx("capability-sms")
CAP_SMS_PATH = fx("capability-sms-secret-path")
CONV, INBOUND = fx("conversation-open"), fx("inbound-text")
DRAFT, AUTO, MKT = fx("send-agent-draft-reply"), fx("send-auto-reply"), fx("send-marketing-template")
SMS_UTIL, SMS_MKT = fx("send-sms-utility-template"), fx("send-sms-marketing-template")
STATUS = fx("status-failed")
STOP, REGRANT, FIRST_STOP = fx("consent-revoked"), fx("consent-regrant-by-contact"), fx("consent-first-stop")
CROSS_STOP, SMS_STOP = fx("consent-cross-channel-stop"), fx("consent-sms-stop-no-provider-time")
GRANT = {"kind": "consent_record", "tenantId": T, "consentId": "cns_0042_mkt", "contactRef": "ct_0042",
         "channel": "whatsapp", "country": "SA", "purpose": "marketing", "state": "granted",
         "capturedAt": "2025-12-01T10:00:00Z", "recordedAt": "2025-12-01T10:00:03Z", "capturedBy": "tenant_user",
         "method": "in_person", "textVersion": "mkt-ar-1", "language": "ar", "evidenceHash": "sha256:" + "1" * 64,
         "supersedes": None}


def other_tenant(obj):
    o = copy.deepcopy(obj)
    o["tenantId"] = OTHER
    return o


class World:
    def __init__(self, tmp_path, now=NOW):
        self.clock = [now]
        DurableStore.create(tmp_path / "messaging.db")   # the explicit setup step
        self.conn = c = Connector(tmp_path / "messaging.db", lambda: self.clock[0])
        self.whsec, self.tokens = {}, {}
        self.add_capability(CAP_WA)
        self.add_capability(CAP_FB)
        self.add_capability(CAP_SMS)
        c.register_endpoint("meta-wa", "meta", CAP_WA["webhookSecretRef"])
        c.register_endpoint("meta-fb", "meta", CAP_FB["webhookSecretRef"])
        c.register_endpoint("sms-signed", "sms_signature", CAP_SMS["webhookSecretRef"])
        reg = c.registry
        for t in (T, OTHER):
            reg.users[(t, "usr_0003")] = {"human": True}
            reg.users[(t, "usr_0004")] = {"human": True}   # the approver: never the sender (AP-MSG-03 SOD-DIFF)
            reg.users[(t, "usr_svc")] = {"human": False}
            reg.templates[(t, "tpl_spring_offer")] = {("ar", "marketing")}
            reg.templates[(t, "tpl_order_update")] = {("ar", "utility")}
            reg.allowlists[(t, "tal_demo")] = {"ct_0042", "ct_0044"}
        reg.add_contact(T, "ct_0042", "whatsapp", WA_NUMBER, "SA")
        reg.add_contact(T, "ct_0042", "messenger", FB_PSID, None)
        reg.add_contact(T, "ct_0044", "sms", SMS_NUMBER, "SA")
        reg.add_contact(T, "ct_0044", "whatsapp", "+966500000045", "SA")
        reg.add_contact(T, "ct_0099", "whatsapp", "+966500000099", "SA")
        reg.conversations[(T, CONV["conversationId"])] = copy.deepcopy(CONV)
        reg.inbound[(T, INBOUND["messageId"])] = copy.deepcopy(INBOUND)
        reg.opt_in_keywords[T] = {"نعم عروض": ("marketing", "mkt-ar-1"), "yes offers": ("marketing", "mkt-en-1")}
        for rec in (GRANT, STOP, REGRANT):
            c.ledger.records.append(copy.deepcopy(rec))
        c.ledger.records.append({**GRANT, "consentId": "cns_0044_sms_utl_g1", "contactRef": "ct_0044", "channel": "sms",
                                 "purpose": "utility", "evidenceHash": sha("sms utility grant")})
        c.ledger.records.append({**GRANT, "consentId": "cns_0044_sms_mkt_g1", "contactRef": "ct_0044", "channel": "sms",
                                 "purpose": "marketing", "evidenceHash": sha("sms marketing grant")})
        for send, cnf in ((DRAFT, "cnf_0011"), (MKT, "cnf_0012"), (SMS_UTIL, "cnf_0021")):
            reg.confirmations[(T, cnf)] = {"userId": "usr_0003", "payloadHash": send["payloadHash"]}
        reg.approvals[(T, "apr_0007")] = {"approverId": "usr_0004", "boundHash": MKT["batch"]["manifestHash"],
                                          "stepUp": True}

    def add_capability(self, fixture, account_class="test", tenant=None):
        c = self.conn
        cap = copy.deepcopy(fixture)
        if tenant:
            cap["tenantId"] = tenant
            cap["tokenRef"] = cap["tokenRef"].replace(T, tenant)
            cap["webhookSecretRef"] = cap["webhookSecretRef"].replace(T, tenant)
        token, whsec = secrets.token_bytes(24), secrets.token_bytes(32)
        self.tokens[cap["channelAccountRef"]], self.whsec[cap["webhookSecretRef"]] = token, whsec
        c.secrets.put(cap["tokenRef"], "v1", token, "token")
        c.secrets.put(cap["webhookSecretRef"], "v1", whsec, "webhook")
        provider_id = cap["credentialCheck"]["providerAccountId"]
        c.provider.accounts[token] = {"providerAccountId": provider_id, "accountClass": account_class}
        c.registry.bind_account(cap["tenantId"], cap["channelAccountRef"], provider_id)
        draft = {k: v for k, v in cap.items() if k != "credentialCheck"}
        return c.connect(draft)

    def tick(self, **kw):
        self.clock[0] = self.clock[0] + timedelta(**kw)

    # --- webhook bodies ------------------------------------------------------------------------------------------
    def meta_sign(self, body_bytes, endpoint="meta-wa"):
        secret = self.whsec[self.conn.registry.endpoints[endpoint]["secretRef"]]
        return {"X-Hub-Signature-256": "sha256=" + hmac.new(secret, body_bytes, hashlib.sha256).hexdigest()}

    def wa_body(self, messages=(), statuses=(), account="100200300400", extra=None):
        value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": account},
                 "messages": list(messages), "statuses": list(statuses)}
        value.update(extra or {})
        return {"object": "whatsapp_business_account",
                "entry": [{"id": "waba_test", "changes": [{"field": "messages", "value": value}]}]}

    @staticmethod
    def wa_text(text, mid="wamid.T1", sender=WA_NUMBER, ts=None):
        ts = ts if ts is not None else str(int(NOW.timestamp()) - 60)
        return {"from": sender, "id": mid, "timestamp": ts, "type": "text", "text": {"body": text}}

    def post_meta(self, body, endpoint="meta-wa", headers=None):
        raw = json.dumps(body).encode("utf-8")
        return self.conn.receive(endpoint, raw, headers if headers is not None else self.meta_sign(raw, endpoint))

    def post_sms(self, body, ts=None, endpoint="sms-signed"):
        raw = json.dumps(body).encode("utf-8")
        ts = ts or str(int(self.clock[0].timestamp()))
        secret = self.whsec[self.conn.registry.endpoints[endpoint]["secretRef"]]
        sig = hmac.new(secret, ts.encode() + b"." + raw, hashlib.sha256).hexdigest()
        return self.conn.receive(endpoint, raw, {"X-Sms-Timestamp": ts, "X-Sms-Signature": "sha256=" + sig})

    # --- sends ---------------------------------------------------------------------------------------------------
    def prepare(self, send, approval=None):
        """Recompute payloadHash and record the human confirmation over it (and the approval when given)."""
        s = copy.deepcopy(send)
        s["payloadHash"] = payload_hash(s)
        if "confirmationId" in s:
            self.conn.registry.confirmations[(s["tenantId"], s["confirmationId"])] = {
                "userId": s.get("sentBy"), "payloadHash": s["payloadHash"]}
        if approval:
            self.conn.registry.approvals[(s["tenantId"], s["approvalId"])] = {
                "approverId": "usr_0004", "boundHash": s["payloadHash"], "stepUp": True}
        return s

    def send(self, send, caller=(T, "usr_0003"), envelope=None, job=None):
        if envelope is None and send.get("origin") == "agent_draft":
            envelope = {"user_id": send.get("sentBy"), "agent_id": send.get("draftedBy"),
                        "approval_id": send.get("approvalId"), "tainted": send.get("tainted")}
        return self.conn.execute_send(send, caller, envelope, job)


def mkt_job(send=MKT):
    return {"kind": "campaign", "batchId": send["batch"]["batchId"], "approvedManifestHash": send["batch"]["manifestHash"],
            "payloadHashes": [send["payloadHash"]]}
