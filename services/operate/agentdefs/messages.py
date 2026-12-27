"""What the person who set the agent up reads about a run (OPR-016): what happened and what they can do, in English or
Arabic. Every reason the scheduler, the desk or the host can give has a text; a new one falls back to "our side"."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_FILE = Path(__file__).resolve().parent / "i18n" / "pilot.json"
_BY_TEXT = {
    "stopped": "kill_switch_engaged killed",
    "no_permission": "grant_not_active grant_expired grant_version_stale grant_keys grant_definition "
                     "grant_version grant_tenant grant_owner grant_agent "
                     "grant_tool_outside_definition grant_tool_not_r0_read "
                     "grant_cap_above_definition grant_expiry grant_expiry_over_max tool_not_in_grant",
    "right_lost": "permission_denied",
    "record_gone": "record_gone",
    "role_lost": "owner_permission_lost",
    "limit_day": "daily_cap_reached",
    "limit_run": "run_cap_reached run_cap_exceeded",
    "still_running": "overlap run_claimed",
    "our_side": "platform_unavailable port_refused clock_fault clock_untrusted audit_unavailable roles_unavailable "
                "tenant_budget_missing tenant_mismatch usage_unreadable usage_unrecordable bad_answer "
                "draft_not_from_run",
    "agent_failed": "run_failed tool_not_allowed draft_only no_model invalid_arguments",
    "too_long": "run_timeout",
    "changed": "schedule_changed",
    "not_practice": "not_practice_company",
    "off": "off",
    "time_zone": "time_zone_unknown",
    "market": "market_unknown market_not_approved",
    "not_found": "not_found",
    "not_yours": "owner_mismatch",
    "role_not_yours": "role_escalation",
    "too_many": "schedule_limit",
    "already_on": "already_active",
    "setup_wrong": "invalid_schedule",
    "data_class": "data_class_missing data_class_above_owner",
    "spent": "budget_exhausted",
}
RESULTS = ("done", "done_none", "done_part", "no_room", "more", "left_out")
UNREAD = {"kill_switch_engaged": "switch_unreadable", "grant_not_active": "permission_unclear"}
WHY = {code: text for text, codes in _BY_TEXT.items() for code in codes.split()}


@lru_cache(maxsize=1)
def _texts() -> dict:
    return json.loads(_FILE.read_text(encoding="utf-8"))


def explain(code: str, detail: str, locale: str, **values) -> str:
    texts = _texts()["ar" if locale == "ar" else "en"]
    if detail == "unreachable" and code in UNREAD:
        return texts[UNREAD[code]]
    if code == "port_refused":
        code = detail if detail in WHY else "port_refused"
    return texts[code if code in RESULTS else WHY.get(code, "our_side")].format(**values)
