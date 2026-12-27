"""Agent definition, grant and run gate for the OPR-016 pilot agent (SEC-020 sections 4, 8, 11, 12, 15 and 16).

The definition is an L0 file shipped by us; a grant can only narrow it. Every check fails closed with a coded
`AgentRefused`. Identity, tenant and caps come from the grant record; nothing in a trigger, a row or model output can
set them. The kill switch is read before every run and before every draft; an unreachable store counts as engaged."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from toolapi.policy import AGENT_FORBIDDEN_TOOLS

DEFINITIONS = Path(__file__).resolve().parent / "definitions"
DEFAULT = DEFINITIONS / "receivables_reminder.v1.json"

_DEF_KEYS = {"id", "version", "purpose_key", "mode", "model_calls", "role", "tools", "risk_classes_execute",
             "data_classes", "action_rows", "approval", "caps", "rules", "expiry_days", "kill_switch", "triggers"}
_GRANT_KEYS = {"grant_id", "version", "agent_id", "definition", "tenant_id", "owner_id", "tools", "caps",
               "expires_at", "state"}
_GRANT_OPTIONAL = {"issued_at"}     # with `expires_at` None the expiry is issued_at + the definition's default days
_TENANT = re.compile(r"t_[A-Za-z0-9_]{1,64}")
_PILOT_TOOLS = frozenset({"sales_invoice.list", "sales_invoice.get", "customer.get"})
_CAP_KEYS = {"per_run": {"tool_calls", "rows_read", "drafts", "model_cost_micro_usd"},
             "per_day": {"runs", "tool_calls", "rows_read", "drafts", "model_cost_micro_usd"}}
_READ_SUFFIXES = (".list", ".get")
_APPROVAL = {"every_draft": True, "agent_may_send": False, "agent_may_submit": False}
KILL_LEVELS = ("platform", "tenant", "agent")


class AgentRefused(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class UsageMeter:
    """Port to the day's usage store (the scheduler slice supplies the real one). `today` returns the five per-day
    counters for the tenant and agent; `record` adds a delta. Any exception or odd answer refuses the run."""

    def today(self, tenant_id: str, agent_id: str) -> dict:
        raise NotImplementedError

    def record(self, tenant_id: str, agent_id: str, delta: dict) -> None:
        raise NotImplementedError


class UnreachableMeter(UsageMeter):
    """Fail-closed default: there is no store yet, so nothing runs until a real meter is injected."""

    def today(self, tenant_id, agent_id):
        raise ConnectionError("usage store not configured")

    def record(self, tenant_id, agent_id, delta):
        raise ConnectionError("usage store not configured")


def _int(v) -> bool:
    return type(v) is int and v >= 0


def _need(cond, code: str):
    if not cond:
        raise AgentRefused(code)


def load_definition(path: Path | str = DEFAULT) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AgentRefused("def_unreadable") from None
    _need(isinstance(d, dict) and set(d) == _DEF_KEYS, "def_keys")
    _need(d["mode"] == "draft_only", "def_mode")
    _need(d["model_calls"] == 0 and type(d["model_calls"]) is int, "def_model_calls")
    _need(d["approval"] == _APPROVAL, "def_approval")
    tools = d["tools"]
    _need(isinstance(tools, list) and all(isinstance(t, str) for t in tools), "def_keys")
    _need(not set(tools) & AGENT_FORBIDDEN_TOOLS, "def_tool_forbidden")
    _need(all(t.endswith(_READ_SUFFIXES) for t in tools), "def_tool_not_read")
    _need(len(tools) == len(set(tools)) and set(tools) == _PILOT_TOOLS, "def_tools_pinned")
    _need(d["risk_classes_execute"] == ["R0"] and d["action_rows"] == [], "def_risk")
    _need(set(d["data_classes"]) <= {"C0", "C1", "C2"}, "def_data_class")
    caps = d["caps"]
    _need(isinstance(caps, dict) and set(caps) == set(_CAP_KEYS)
          and all(isinstance(caps[w], dict) and set(caps[w]) == _CAP_KEYS[w] for w in _CAP_KEYS), "def_keys")
    _need(all(_int(v) for w in caps.values() for v in w.values()), "def_cap")
    _need(all(caps["per_run"][k] <= caps["per_day"][k] for k in _CAP_KEYS["per_run"]), "def_cap_nesting")
    ks = d["kill_switch"]
    _need(ks.get("levels") == list(KILL_LEVELS) and ks.get("unreachable") == "engaged"
          and ks.get("cache_max_age_s") == 0, "def_kill_switch")
    _need(d["triggers"].get("start_tainted") is True, "def_triggers")
    exp = d["expiry_days"]
    _need(_int(exp.get("default")) and _int(exp.get("max")) and 0 < exp["default"] <= exp["max"], "def_expiry")
    return d


def _aware(t) -> bool:
    return isinstance(t, datetime) and t.tzinfo is not None and t.utcoffset() is not None


def grant_expiry(defn: dict, grant: dict) -> datetime:
    """When the grant ends: its own date, or the default lifetime from its issue time."""
    exp, issued = grant["expires_at"], grant.get("issued_at")
    if exp is None:
        _need(_aware(issued), "grant_expiry")
        exp = issued + timedelta(days=defn["expiry_days"]["default"])
    else:
        _need("issued_at" not in grant or _aware(issued), "grant_keys")
    _need(_aware(exp), "grant_expiry")
    return exp


def check_grant(defn: dict, grant: dict, tool_defs: dict, now: datetime) -> datetime:
    """The grant may only narrow the definition (ALP-013, ALP-017, ALP-031) and names one tenant and one human owner.
    Returns the effective expiry."""
    _need(isinstance(grant, dict) and _GRANT_KEYS <= set(grant) <= _GRANT_KEYS | _GRANT_OPTIONAL, "grant_keys")
    _need(grant["definition"] == f"{defn['id']}.v{defn['version']}", "grant_definition")
    _need(type(grant["version"]) is int and grant["version"] > 0, "grant_version")
    tenant = grant["tenant_id"]
    _need(isinstance(tenant, str) and _TENANT.fullmatch(tenant), "grant_tenant")
    _need(isinstance(grant["owner_id"], str) and grant["owner_id"].startswith("u_"), "grant_owner")
    _need(isinstance(grant["agent_id"], str) and grant["agent_id"].startswith("ag_"), "grant_agent")
    tools = grant["tools"]
    _need(isinstance(tools, list) and all(isinstance(t, str) for t in tools)
          and set(tools) <= set(defn["tools"]), "grant_tool_outside_definition")
    for t in tools:
        td = tool_defs.get(t) if isinstance(tool_defs, dict) else None
        _need(isinstance(td, dict) and td.get("kind") == "read" and td.get("risk_class") == "R0",
              "grant_tool_not_r0_read")
    caps = grant["caps"]
    _need(isinstance(caps, dict) and set(caps) == set(_CAP_KEYS)
          and all(isinstance(caps[w], dict) and set(caps[w]) == _CAP_KEYS[w] for w in _CAP_KEYS), "grant_keys")
    _need(all(_int(caps[w][k]) and caps[w][k] <= defn["caps"][w][k] for w in _CAP_KEYS for k in _CAP_KEYS[w]),
          "grant_cap_above_definition")
    _need(_aware(now), "clock_untrusted")
    exp, issued = grant_expiry(defn, grant), grant.get("issued_at")
    _need(grant["expires_at"] is not None or issued <= now, "grant_expiry")
    _need(exp - now <= timedelta(days=defn["expiry_days"]["max"]), "grant_expiry_over_max")
    return exp


def kill_engaged(kill, defn: dict, grant: dict) -> bool:
    """True when any level is engaged, the store fails, or it answers anything but a strict bool."""
    keys = (("platform", "*"), ("platform", defn.get("id")), ("tenant", grant.get("tenant_id")),
            ("agent", grant.get("agent_id")))
    try:
        for level, key in keys:
            v = kill.get(level, key)
            if v is not False:
                return True
    except Exception:  # noqa: BLE001 - any store fault is "engaged" (SEC-020 section 16)
        return True
    return False


def check_run(defn: dict, grant: dict, tool_defs: dict, *, current_version, now, kill, meter=None,
              session_tenant=None) -> dict:
    """Gate before a run: kill switch, grant shape, session tenant, state, version, trusted clock, expiry and the day's
    metered usage. Returns the usage read, so the caller can limit rows, tool calls and drafts to what is left.
    A run may start only while every daily counter is under its cap (at the cap is refused)."""
    _need(not kill_engaged(kill, defn, grant if isinstance(grant, dict) else {}), "killed")
    _need(_aware(now), "clock_untrusted")
    exp = check_grant(defn, grant, tool_defs, now)
    _need(isinstance(session_tenant, str) and session_tenant == grant["tenant_id"], "tenant_mismatch")
    _need(grant["state"] == "active", "grant_not_active")
    _need(type(current_version) is int and current_version == grant["version"], "grant_version_stale")
    _need(now < exp, "grant_expired")
    try:
        usage = (meter if meter is not None else UnreachableMeter()).today(grant["tenant_id"], grant["agent_id"])
    except Exception:  # noqa: BLE001 - an unreachable store refuses the run
        raise AgentRefused("usage_unreadable") from None
    _need(isinstance(usage, dict) and set(usage) == _CAP_KEYS["per_day"] and all(_int(v) for v in usage.values()),
          "usage_unreadable")
    day = grant["caps"]["per_day"]
    _need(all(usage[k] < day[k] for k in ("runs", "tool_calls", "rows_read", "drafts"))
          and usage["model_cost_micro_usd"] <= day["model_cost_micro_usd"], "daily_cap_reached")
    return usage
