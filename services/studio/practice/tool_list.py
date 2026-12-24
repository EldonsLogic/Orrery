"""What the assistant may do in the judge's company (WEB-062, slice E2): every action of the approved plan with its risk level, who may
use it, who approves it, and whether the assistant may prepare it. The levels and the rights are those of the plan's own tool list
(ADR-0048). This is a list: nothing can be run from it. No name, schema or description of a tool leaves this module."""
from __future__ import annotations

from services.operate.toolapi.policy import VERB_LABELS

from .build import STAND_IN, PracticeError, check_plan, checked_output, make_tools

COMPANY = {"en": "The whole company", "ar": "الشركة كلها"}
STATUS = {"en": "Change its status", "ar": "تغيير حالته"}   # an action with several moves; the moves are named below it
# Plainer words on these pages for three names of the shared tool list, which other screens keep.
CONFIRM = {"en": "Confirm", "ar": "تأكيد"}
PLAIN = {"blueprint.propose_change": {"en": "Propose a change to the plan", "ar": "اقتراح تعديل على الخطة"},
         "metric.query": {"en": "Look up a figure", "ar": "الاطلاع على رقم"}}


def approved_plan(blueprint: dict, approved_digest: str) -> dict:
    """The plan, when it is the one the owner approved. Raises PracticeError."""
    plan, digest = check_plan(blueprint)
    if digest != approved_digest:
        raise PracticeError("PRACTICE-PLAN", "plan: not the approved one")
    return plan


def company_name(plan: dict) -> dict:
    return {lang: plan["company"]["legalName"][lang] for lang in ("en", "ar")}


def _label(tool: dict) -> dict:
    """The words of the action without its record type, which stands above it."""
    moves, action = tool.get("transitions", []), tool["name"].split(".")[1]
    verb = VERB_LABELS.get(action)
    if moves:
        return dict(moves[0]["labels"]) if len(moves) == 1 else dict(STATUS)
    if tool["entity"] and verb:
        return dict(CONFIRM) if action == "submit" else {"en": verb["en"].removesuffix(" of"), "ar": verb["ar"]}
    return dict(PLAIN.get(tool["name"], tool["labels"]))


def _assistant(tool: dict, level: int) -> str:
    """never: only a person. asks: the assistant prepares it and a person decides. does, reads: for someone whose role may do it.
    Risk 3 and above is a person's, even with an approval (contracts/tool-api.md section 4.1, ADR-0048 item 3)."""
    if not tool["agent_creatable"] or level > 2:
        return "never"
    return "reads" if level == 0 else "asks" if level > 1 or tool["approval"]["agent_required"] else "does"


def tool_rows(blueprint: dict, *, approved_digest: str) -> dict:
    """`approved_digest` is the digest of the plan the owner approved. Roles are positions in `roles`. Raises PracticeError."""
    plan = approved_plan(blueprint, approved_digest)
    tools = make_tools(plan)["tools"]
    used = {r for t in tools for r in t["requires"]["roles"] + t["approval"]["approver_roles"]}
    roles = [r for r in plan["roles"] if r["id"] in used]
    place = {r["id"]: i for i, r in enumerate(roles)}
    found: dict = {}
    usable = 0
    for t in tools:
        level, moves = int(t["risk_class"][1]), t.get("transitions", [])
        assistant = _assistant(t, level)
        usable += assistant != "never"
        found.setdefault(t["entity"], []).append({
            "label": _label(t), "level": level, "assistant": assistant, "conditional": t["approval"]["conditional"],
            "roles": sorted(place[r] for r in t["requires"]["roles"]), "approvers": sorted(place[r] for r in t["approval"]["approver_roles"]),
            "moves": [{"label": m["labels"], "person": not m["agent_creatable"]} for m in moves] if len(moves) > 1 else []})
    types = [(e["id"], e["labels"]) for e in plan["entities"]] + [(None, COMPANY)]
    levels = [a["level"] for rows in found.values() for a in rows]
    return checked_output({
        **STAND_IN, "company": company_name(plan), "roles": [r["labels"] for r in roles], "total": len(tools),
        "assistant": usable, "levels": [levels.count(n) for n in range(5)],
        "types": [{"label": label, "actions": sorted(found[i], key=lambda a: a["level"])} for i, label in types if i in found]})
