"""Tenant-scoped records and channel capabilities (contract sections 1, 7, 11 and 12).

Every lookup is by (tenantId, ref): a ref of another tenant is not found under the caller's tenant and is refused
(MSG-014), never followed (rule 7). Account bindings are control-plane records: one provider account, one tenant
(MSG-011). ``credentialCheck`` is written here by the send worker from the provider's own account metadata, never
taken from a caller (rules 43, 44; MSG-016).
"""
import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from .contract import Refused, instant, iso, require_schema

TENANT_SEGMENT = re.compile(r"secret://tenant/(t_[a-z0-9_]{1,40})/msg/[a-z0-9_-]+")
OPEN_LEGAL = ("LEG-003", "LEG-012")  # production hold (section 11) until both are answered and a later version lifts it


class Registry:
    def __init__(self):
        self._handle_key = secrets.token_bytes(32)  # keyed hash for sealed contact handles (section 11)
        self.account_by_provider = {}   # providerAccountId -> (tenant, channelAccountRef)
        self.account_by_ref = {}        # channelAccountRef -> (tenant, providerAccountId)
        self.capabilities = {}          # channelAccountRef -> capability
        self.staff = set()              # (channelAccountRef, handleKey): OPR-015 staff bindings
        self.contacts = {}              # (tenant, contactRef) -> {"handles": {channel: handleKey}, "numberCountry", ...}
        self.contact_by_handle = {}     # (tenant, channel, handleKey) -> contactRef
        self.conversations = {}         # (tenant, conversationId) -> conversation
        self.inbound = {}               # (tenant, messageId) -> inbound_message
        self.keyword_match = {}         # (tenant, messageId) -> (purpose, textVersion), the message's audit record
        self.users = {}                 # (tenant, userId) -> {"human": bool}
        self.templates = {}             # (tenant, templateId) -> {(language, category), ...} approved
        self.allowlists = {}            # (tenant, testAllowlistRef) -> {contactRef, ...}
        self.confirmations = {}         # (tenant, confirmationId) -> {"userId", "payloadHash", "void"}
        self.approvals = {}             # (tenant, approvalId) -> {"approverId", "boundHash", "stepUp", "void"}
        self.policies = {}              # (tenant, autoReplyPolicyRef) -> {"channelAccountRef", "confidenceThreshold"}
        self.approved_texts = {}        # (tenant, approvedTextId) -> {"policyRef", "intent", "text"}
        self.opt_in_keywords = {}       # tenant -> {keyword form: (purpose, textVersion)}
        self.daily_cap = {}             # tenant -> sends per day (placeholder, Q-156)
        self.endpoints = {}             # endpoint id -> endpoint config
        self._seq = 0

    def next_id(self, prefix):
        self._seq += 1
        return "%s_%s%06d" % (prefix, secrets.token_hex(4), self._seq)

    @staticmethod
    def canonical_handle(channel, handle):
        """One form per number, so "+966...", "966..." and "00966..." are one contact (review High 1)."""
        if channel in ("whatsapp", "sms") and isinstance(handle, str):
            h = re.sub(r"[\s()-]", "", handle)
            h = h[1:] if h.startswith("+") else (h[2:] if h.startswith("00") else h)
            if re.fullmatch(r"[0-9]{6,15}", h):
                return "+" + h
        return handle

    def handle_key(self, channel, handle):
        handle = self.canonical_handle(channel, handle)
        return hmac.new(self._handle_key, ("%s|%s" % (channel, handle)).encode("utf-8"), hashlib.sha256).hexdigest()

    # --- tenancy -------------------------------------------------------------------------------------------------
    def bind_account(self, tenant, channel_account_ref, provider_account_id):
        """Control plane: bind a provider account to exactly one tenant (rule 1, MSG-011)."""
        a = self.account_by_provider.get(provider_account_id)
        b = self.account_by_ref.get(channel_account_ref)
        if (a and a != (tenant, channel_account_ref)) or (b and b != (tenant, provider_account_id)):
            raise Refused("MSG-011")
        self.account_by_provider[provider_account_id] = (tenant, channel_account_ref)
        self.account_by_ref[channel_account_ref] = (tenant, provider_account_id)

    def tenant_ref(self, table, tenant, ref):
        """A tenant-scoped lookup: another tenant's ref is MSG-014; an unknown ref is refused too."""
        item = table.get((tenant, ref))
        if item is not None:
            return item
        if any(k[1] == ref for k in table if isinstance(k, tuple) and len(k) == 2):
            raise Refused("MSG-014")
        raise Refused("unknown_ref")

    def capability_for(self, tenant, channel_account_ref):
        cap = self.capabilities.get(channel_account_ref)
        if cap is None:
            bound = self.account_by_ref.get(channel_account_ref)
            raise Refused("MSG-014" if bound and bound[0] != tenant else "MSG-002")
        if cap["tenantId"] != tenant:
            raise Refused("MSG-014")
        return cap

    def add_contact(self, tenant, contact_ref, channel, handle, number_country, verified=True):
        key = self.handle_key(channel, handle)
        if (tenant, channel, key) in self.contact_by_handle:
            raise Refused("handle_already_bound")
        c = self.contacts.setdefault((tenant, contact_ref), {"handles": {}, "numberCountry": number_country,
                                                             "verified": verified})
        if channel in c["handles"]:
            raise Refused("handle_already_bound")
        c["handles"][channel] = key
        self.contact_by_handle[(tenant, channel, key)] = contact_ref

    def add_staff_binding(self, channel_account_ref, channel, handle):
        self.staff.add((channel_account_ref, self.handle_key(channel, handle)))

    # --- capabilities --------------------------------------------------------------------------------------------
    def check_capability(self, cap):
        """The validator rules a capability must meet besides its schema (rules 1, 6, 10, 26, 43)."""
        require_schema(cap)
        tenant = cap["tenantId"]
        for field in ("tokenRef", "webhookSecretRef"):
            m = TENANT_SEGMENT.fullmatch(cap[field])
            if m and m.group(1) != tenant:
                raise Refused("MSG-014")
        if cap["tokenRef"] == cap["webhookSecretRef"]:
            raise Refused("same_secret")
        bound = self.account_by_ref.get(cap["channelAccountRef"])
        if bound is None:
            raise Refused("MSG-002")
        if bound[0] != tenant:
            raise Refused("MSG-011")
        if bound[1] != cap["credentialCheck"]["providerAccountId"]:
            raise Refused("MSG-016")
        if cap["siteClass"] == "production" and OPEN_LEGAL:
            raise Refused("production_hold")
        wh = cap["webhook"]
        if wh["maxEventAgeHours"] is not None and wh["dedupRetentionHours"] < wh["maxEventAgeHours"] + 1:
            raise Refused("retention_below_age")

    def connect(self, draft, send_worker, now):
        """Connect a capability. The caller never supplies credentialCheck; the send worker writes it (rule 43)."""
        if "credentialCheck" in draft:
            raise Refused("credential_check_not_platform")
        check = send_worker.read_credential(draft["tokenRef"], now)
        if check["accountClass"] != ("test" if draft.get("sandbox") is True else "live"):
            raise Refused("MSG-016")    # a live token behind a sandbox capability, or the reverse (section 12)
        cap = dict(draft, credentialCheck=check)
        self.check_capability(cap)
        self.capabilities[cap["channelAccountRef"]] = cap
        return cap


class SendWorker:
    """The only identity that reads ``tokenRef`` (section 7). Reads the provider's own account metadata."""

    def __init__(self, secret_store, provider, max_age_hours=24):
        self._secrets = secret_store
        self._provider = provider
        self.max_age_hours = max_age_hours

    def read_credential(self, token_ref, now):
        try:
            version, token = self._secrets.read(token_ref, "send_worker")
        except KeyError:
            raise Refused("MSG-016")
        view = self._provider.read_account(token)
        if view is None or view.get("accountClass") not in ("test", "live") or not view.get("providerAccountId"):
            raise Refused("MSG-016")  # the adapter cannot tell test from live: fail closed
        return {"accountClass": view["accountClass"], "providerAccountId": view["providerAccountId"],
                "tokenVersion": version, "checkedAt": iso(now), "method": "provider_account_read",
                "maxAgeHours": self.max_age_hours}

    def token_for_send(self, cap, now, registry):
        """Fetch the token once; its version must equal the check's and the check must be fresh, else re-check first
        and refuse on any failure (rule 44). Returns the token bytes the send uses."""
        chk = cap["credentialCheck"]
        version, token = self._secrets.read(cap["tokenRef"], "send_worker")
        stale = now - instant(chk["checkedAt"]) > timedelta(hours=chk["maxAgeHours"])
        if version != chk["tokenVersion"] or stale:
            fresh = self.read_credential(cap["tokenRef"], now)
            if (fresh["providerAccountId"], fresh["accountClass"]) != (chk["providerAccountId"], chk["accountClass"]):
                raise Refused("MSG-016")
            if fresh["tokenVersion"] != version:
                raise Refused("MSG-016")  # rotated again between the two reads
            cap = dict(cap, credentialCheck=fresh)
            registry.check_capability(cap)
            registry.capabilities[cap["channelAccountRef"]] = cap
        view = self._provider.read_account(token)
        if view is None or (view.get("providerAccountId"), view.get("accountClass")) != (
                cap["credentialCheck"]["providerAccountId"], cap["credentialCheck"]["accountClass"]):
            raise Refused("MSG-016")
        return token
