"""Shared fixtures for the event stream tests. Fictional data only."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from evstream import Context, UlidGenerator, build_event

T0 = datetime(2026, 1, 1, 9, 30, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


def ctx(tenant="t_acme", kind="user", **kw):
    base = dict(tenant_id=tenant, actor_kind=kind, actor_id="u_1", service="operate",
                role_ids=("sales_rep",), correlation_id="chat_turn_1")
    base.update(kw)
    return Context(**base)


_ids = UlidGenerator(clock_ms=lambda: 1_767_000_000_000)
_clock = FakeClock()
TS = "2026-01-01T09:30:00Z"
SUBJ = {"entity": "sales_order", "id": "SO-1"}
TRACE = {"model_id": "model_x", "prompt_version": "p1", "tool": "t", "audit_id": "aud_1"}

DATA = {
    "<entity>.created": {"changed_fields": ["status"]},
    "<entity>.updated": {"changes": {"status": "open"}},
    "<entity>.submitted": {}, "<entity>.cancelled": {}, "<entity>.deleted": {},
    "<entity>.transitioned": {"from": "draft", "to": "open", "transition_id": "tr_1"},
    "approval.requested": {"approval_id": "ap_1"},
    "approval.decided": {"decision": "approved", "approver": "u_2", "comment": "ok"},
    "document.issued": {"einvoice_status": "cleared", "posting_date": "2026-11-30"},
    "document.rejected_by_authority": {"reason_code": "r1"},
    "auth.signed_in": {"method": "password"}, "auth.sign_in_failed": {"reason_code": "bad"},
    "auth.mfa_challenged": {"method": "totp"},
    "permission.denied": {"action": "read"},
    "role.assigned": {"role_id": "sales_rep", "user_id": "u_9"},
    "role.revoked": {"role_id": "sales_rep", "user_id": "u_9"},
    "tool.called": {"audit_id": "aud_1", "tool": "sales_order.transition", "status": "ok", "latency_ms": 12,
                    "engine_refs": ["SO-1"]},
    "build.state_changed": {"from": "draft", "to": "owner_approved"},
    "support.access_requested": {"reason": "ticket 1", "expires_at": TS},
    "support.access_granted": {"reason": "ticket 1", "expires_at": TS, "grant_id": "g_1"},
    "support.access_ended": {"grant_id": "g_1"},
    "support.action_taken": {"reason": "ticket 1", "grant_id": "g_1"},
    "tenant.state_changed": {"from": "trial", "to": "active"},
    "agent.run_started": {"run_id": "r_1"}, "agent.run_completed": {"run_id": "r_1"},
    "agent.run_failed": {"run_id": "r_1", "error_code": "E1"},
    "agent.tool_proposed": {"run_id": "r_1", "tool": "x", "tainted": False},
    "agent.budget_exceeded": {"run_id": "r_1", "budget_kind": "calls"},
    "agent.output_flagged": {"run_id": "r_1", "reason_code": "injection"},
    "agent.run_refused": {"code": "overlap", "schedule_id": "sch_1"},
    "agent.schedule_created": {"schedule_id": "sch_1"}, "agent.schedule_updated": {"changed_fields": ["cron"]},
    "agent.schedule_disabled": {"schedule_id": "sch_1"}, "agent.schedule_resumed": {"schedule_id": "sch_1"},
    "agent.schedule_suspended": {"reason": "budget_exhausted"}, "agent.schedule_change_refused": {"code": "E1"},
    "agent.notice_sent": {"notice_id": "srun_sch_1_v1_0_end", "schedule_id": "sch_1", "owner_id": "u_1", "kind": "run_drafts",
                          "drafts": 2, "recipients": ["u_1"], "at": 1000},
    "agent.spend_window_reset": {"owner_id": "u_1", "audit_ref": "aud_1", "window_before_s": 864000,
                                 "window_after_s": 86400, "at": 1000},
    "chat.turn_completed": {"mode": "ask", "latency_ms": 900, "input_tokens": 10, "output_tokens": 20},
    "memory.written": {"memory_id": "m_1"}, "memory.expired": {"memory_id": "m_1"},
    "eval.regression_detected": {"suite": "s1"},
    "chat.message_received": {"text_sha256": "1f" * 32, "text_len": 12},
    "chat.message_sent": {"text_sha256": "2e" * 32, "text_len": 30},
    "chat.rate_limited": {"kind": "turn", "reason": "burst", "retry_after_s": 5},
    "data.report_read": {"route": "report_run", "target_id": "monthly_sales", "period": "2026-11",
                         "as_of": "2026-11-21", "outcome": "served", "code": None, "row_count": 2,
                         "correlation_id": "0" * 32},
    "country_pack.pin_changed": {"country": "SA", "pack_id": "sa", "from_version": "0.3.0", "to_version": "0.2.0",
                                 "source": "store", "change_kind": "rollback", "pin_seq": 3, "site_class": "production",
                                 "content_digest": "sha256:" + "a" * 64, "publish_id": "01JD000000000000000000000B",
                                 "index_seq": 3, "kid": "kid-sa-1", "urgent": True, "follow_up_open": True, "approval_ref": "approval:sa:01",
                                 "emergency": True},
    "component_request.created": {"request_id": "cr_1", "record_digest": "d1"},
    "component_request.approved": {"request_id": "cr_1", "record_digest": "d1"},
    "component_request.rejected": {"request_id": "cr_1", "record_digest": "d1", "reason_code": "r1"},
    "component_request.superseded": {"request_id": "cr_1", "record_digest": "d1", "superseded_by": "cmp_x@1.0.0"},
    "meter.ai_usage": {"model_id": "model_x", "tier": "mid", "input_tokens": 1, "output_tokens": 2,
                       "cached_tokens": 0, "cost_micro_usd": 5, "purpose": "chat", "agent_id": None},
    "meter.active_user": {"user_id": "u_1", "day": "2026-01-01"},
    "meter.storage": {"bytes": {"records": 1, "files": 2, "backups": 3}},
    "meter.documents_issued": {"doc_type": "invoice", "count": 2},
    "meter.connector_run": {"connector_id": "c1", "rows": 3, "bytes": 4, "tier": "t1"},
    "meter.simulation_run": {"records_replayed": 100, "duration_ms": 50},
}
for _t in ("read", "listed", "confirmed", "deleted", "erased", "tenant_erased", "write_quarantined"):
    DATA[f"memory.{_t}"] = {"count": 1}
DATA["memory.admin_listed"] = {"count": 2, "truncated": False}
for _t in ("admin_revealed", "admin_reveal_limited", "purge_override", "purge_override_used"):
    DATA[f"memory.{_t}"] = {"count": 1}
DATA["memory.purge_halted"] = {"reason": "cap_exceeded", "count": 3}
DATA["memory.store_clock_missing"] = {}
# families that share a sample
for _t in ("changed", "asset_uploaded", "asset_rejected"):
    DATA[f"branding.{_t}"] = {}
for _t in ("change_proposed", "change_approved", "applied", "apply_failed", "rolled_back"):
    DATA[f"blueprint.{_t}"] = {"change_id": "ch_1"}
for _t in ("review_passed", "review_rejected", "live", "sandbox_ready", "simulation_completed", "cutover_started"):
    DATA[f"build.{_t}"] = {"reviewer_id": "u_5"}
for _t in ("exported", "deleted"):
    DATA[f"data.{_t}"] = {"scope": "all"}
for _t in ("published", "deprecated", "request_created", "request_reviewed"):
    DATA[f"component.{_t}"] = {"component_id": "core.x"}
for _t in ("upgrade_canary_started", "upgrade_promoted", "upgrade_rolled_back"):
    DATA[f"engine.{_t}"] = {"canary_id": "k1"}
# payment events (contracts/connector-payments.md section 6; fictional sandbox data)
_PAY = {"payment_id": "pay_1", "checkout_id": "chk_1", "links": [{"entity": "sales_invoice", "id": "01J9C4M8ZQ2RTVWXYAB3C5D7EF"}],
        "amount": {"minor": 115000, "currency": "SAR"}, "provider": "payments.examplepay", "environment": "sandbox",
        "gateway_payment_ref": "examplepay:gw_1"}
for _t in ("checkout_created", "checkout_cancelled", "authorised", "captured", "expired"):
    DATA[f"payment.{_t}"] = _PAY
DATA["payment.failed"] = {**_PAY, "failure_code": "PAY-GW-002"}
DATA["payment.held_unallocated"] = {**_PAY, "unallocated_reason": "over_collected"}
DATA["payment.refund_requested"] = {**_PAY, "refund_id": "rfd_1"}
DATA["payment.refunded"] = {**_PAY, "refund_id": "rfd_1", "gateway_refund_ref": "examplepay:re_1", "origin": "seshna"}
DATA["payment.refund_failed"] = {**_PAY, "refund_id": "rfd_1", "failure_code": "PAY-GW-002"}
DATA["payment.voided"] = {**_PAY, "origin": "external"}
DATA["payment.disputed"] = {**_PAY, "dispute_status": "opened"}
DATA["payment.webhook_rejected"] = {"provider": "payments.examplepay", "environment": "sandbox",
                                    "endpoint_id": "whk_3QpZr8LmXv2NcTyBa7KdQe", "error_code": "PAY-HOOK-001"}
DATA["payment.reconciliation_mismatch"] = {"provider": "payments.examplepay", "environment": "sandbox",
                                           "error_code": "PAY-RECON-001"}
# email events (contracts/connector-email.md section 12; fictional sandbox data, bare hex hashes)
_EML = {"send_id": "snd_1", "connection_ref": "ecn_1", "provider": "email.mailgun", "contact_ref": "ct_1",
        "provider_event_id": "mgev_1", "dedup_key": "a" * 64, "scheme": "hmac_sha256_timestamp_token"}
DATA["email.send_requested"] = {"send_id": "snd_1", "connection_ref": "ecn_1", "provider": "email.mailgun", "purpose": "marketing",
                                "mode": "campaign_batch", "country": "AE", "batch_id": "bat_1", "segment_ref": "seg_1",
                                "recipient_count": 10, "template_id": "etp_1", "template_version": 3,
                                "template_hash": "e" * 64, "language": "en", "origin": "human",
                                "sent_by": "usr_1", "confirmation_id": "cnf_1", "approval_id": "apr_1", "payload_hash": "b" * 64,
                                "risk_class": "R3", "tracking_opens": False, "tracking_clicks": True, "sandbox": True}
DATA["email.delivered"] = DATA["email.opened"] = _EML
DATA["email.clicked"] = {**_EML, "link_id": "lnk_1"}
DATA["email.bounced"] = {**_EML, "bounce_type": "hard", "smtp_status": "5.1.1", "suppression_id": "sup_1"}
DATA["email.complained"] = {**_EML, "suppression_id": "sup_2", "consent_revocation_ref": "cns_1"}
DATA["email.unsubscribed"] = {**_EML, "suppression_id": "sup_3", "consent_revocation_ref": "cns_2",
                              "unsubscribe_source": "one_click_post", "scheme": "one_click_token"}
DATA["email.suppressed"] = {"suppression_id": "sup_1", "supersedes": None, "contact_ref": "ct_1", "address_hash": "c" * 64,
                            "reason": "hard_bounce", "scope": "all", "source_event_id": "eev_1"}
DATA["email.suppression_lifted"] = {"suppression_id": "sup_4", "supersedes": "sup_3", "contact_ref": "ct_1", "address_hash": "d" * 64,
                                    "reason": "unsubscribe", "scope": "marketing", "lift_basis": "contact_opt_in",
                                    "lift_consent_ref": "cns_3", "lifted_by": "ct_1"}
DATA["email.webhook_rejected"] = {"provider": "email.postmark", "endpoint_id": "whk_3QpZr8LmXv2NcTyBa7KdQe",
                                  "scheme": "basic_auth_ip_allowlist", "error_code": "EML-001"}
for _t in ("clock_fault", "clock_gap", "clock_rebase"):
    DATA[f"agent.scheduler_{_t}"] = {"last_accepted": "2026-01-01T09:30:00Z"}

# message and consent events (contracts/connector-messaging.md section 10; fictional sandbox data, no text or numbers)
_H = "a" * 64  # bare hex: personal event data strings stay within 64 characters
DATA["message.received"] = {"message_id": "msg_1", "conversation_id": "conv_1", "channel": "whatsapp",
                            "channel_account_ref": "ca_1", "provider_event_id": "evt.1", "content_hash": _H,
                            "verification": "meta_hmac_sha256", "flags": [], "tainted": True}
DATA["message.send_requested"] = {"message_id": "msg_2", "conversation_id": "conv_1", "channel": "whatsapp",
                                  "channel_account_ref": "ca_1", "country": "SA", "mode": "session_reply",
                                  "origin": "human", "sent_by": "usr_1", "confirmation_id": "cnf_1",
                                  "payload_hash": _H, "tainted": True, "sandbox": True, "risk_class": "R3",
                                  "approval_id": None}
DATA["message.status_changed"] = {"message_id": "msg_2", "channel": "whatsapp", "channel_account_ref": "ca_1",
                                  "status": "delivered", "cost_micro_usd": None, "provider_event_id": "evt.2",
                                  "dedup_key": _H}
DATA["message.withdrawn"] = {"message_id": "msg_1", "provider_message_id": "ig_mid.1", "conversation_id": "conv_1",
                             "channel": "instagram", "channel_account_ref": "ca_1", "dedup_key": _H}
DATA["consent.recorded"] = {"consent_id": "cns_1", "supersedes": None, "contact_ref": "ct_1", "channel": "whatsapp",
                            "country": "SA", "purpose": "marketing", "captured_by": "contact", "method": "web_form",
                            "text_version": "mkt-ar-1"}
DATA["consent.revoked"] = {"consent_id": "cns_2", "supersedes": "cns_1", "contact_ref": "ct_1", "channel": "whatsapp",
                           "country": "SA", "purpose": "marketing", "revoked_by": "contact_keyword",
                           "source_message_id": "msg_3"}
DATA["meter.message_sent"] = {"channel": "whatsapp", "category": "session", "country": "SA",
                              "provider": "msg.meta_whatsapp", "cost_micro_usd": None}


def concrete_type(key: str) -> str:
    return key.replace("<entity>", "sales_order")


def make(key: str, tenant="t_acme", **kw):
    """Build a valid unstamped event for a registry key."""
    from evstream import default_registry
    info = default_registry().lookup(concrete_type(key))
    platform = info.scope == "platform"
    c = ctx("platform" if platform else tenant, kind="agent" if info.requires_trace else "user")
    fields = {}
    if info.requires_subject:
        fields["subject"] = SUBJ
    if info.requires_trace or c.actor_kind == "agent":
        fields["trace"] = TRACE
    fields.update(kw)
    return build_event(c, concrete_type(key), DATA[key], ids=_ids, clock=_clock, **fields)


def stamp(ev, seq):
    return {**ev, "sequence": seq}
