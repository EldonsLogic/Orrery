"""The accountant's view of the approved plan (WEB-062, slice E2): the six parts of the accountant review (DSC-016) in words. It shows
what the plan sets. No accountant has read it, so no state of a sign-off is in the answer."""
from __future__ import annotations

import copy
from decimal import Decimal

from services.discovery.accountant_view import AccountantViewError, build_review, labels

from .build import STAND_IN, PracticeError, checked_output
from .tool_list import approved_plan, company_name

WORDS = {lang: labels(lang) for lang in ("en", "ar")}
ORDER = ("approval_thresholds", "tax_vat", "e_invoicing", "numbering", "posting_rules", "chart_of_accounts")   # what the owner decided first
TEXTS = {
    "posting_rules": {"en": "What a document writes to the books follows fixed rules of Seshna, outside this plan.",
                      "ar": "ما يُقيَّد في الدفاتر عن كل مستند يتبع قواعد ثابتة في Seshna، خارج هذه الخطة."},
    "chart_of_accounts": {"en": "The list of accounts comes with the settings of your country, outside this plan.",
                          "ar": "يأتي دليل الحسابات مع إعدادات بلدك، خارج هذه الخطة."},
    "numbering": {"en": "The first number of each record type.", "ar": "الرقم الأول لكل نوع من السجلات."},
}
NOT_GIVEN = {"en": "Not given", "ar": "غير مذكور"}


def _say(key: str) -> dict:
    return {lang: words[key] for lang, words in WORDS.items()}


def _both(text: str) -> dict:
    return {"en": text, "ar": text}


def _percent(points: int) -> dict:
    return _both(f"{Decimal(points).scaleb(-2).normalize():f}%")


VALUES = {   # how a value of the review reads; a kind that is not here is refused, never left out or shown as it is stored
    "bool": lambda i: _say("acv.yes" if i["value"] else "acv.no"), "percent_bp": lambda i: _percent(i["value"]), "enum": lambda i: _say(i["valueLabelKey"]),
    "text": lambda i: _both(i["value"]) if i["value"] else dict(NOT_GIVEN), "money": lambda i: _both(f"{i['value']['currency']} {Decimal(i['value']['text']):,}"),
}


def _facts(items: list) -> list:
    """A part that is switched off is one row: the rest of its settings change nothing."""
    shown = items[:1] if items[0]["value"] in (False, "none") else items
    return [{"label": _say(i["labelKey"]), "value": VALUES[i["kind"]](i)} for i in shown if i["kind"] not in ("ref", "id")]


def _rule(rule: dict, plan: dict) -> dict:
    entity = next(e for e in plan["entities"] if e["id"] == rule["entity"])
    fields, roles = {f["id"]: f["labels"] for f in entity["fields"]}, {r["id"]: r["labels"] for r in plan["roles"]}
    action, steps = _say(f"acv.action_type.{rule['action']}"), []
    for s in rule["steps"]:
        then = s["escalateToRole"] if s["timeoutHours"] and s["escalateToRole"] != s["approverRole"] else None
        steps.append({"role": roles[s["approverRole"]], "mode": _say(f"acv.mode.{s['mode']}"),
                      "hours": s["timeoutHours"] if then else None, "then": roles[then] if then else None})
    when = [{lang: f"{fields[c['field']][lang]} {op[lang]} {value[lang]}" for lang in WORDS}
            for c in rule["conditions"] for op, value in [(_say(f"acv.op.{c['op']}"), VALUES[c["kind"]](c))]]
    return {"label": rule["labels"], "applies": {lang: f"{entity['labels'][lang]}: {action[lang]}" for lang in WORDS}, "when": when, "steps": steps}


def _readable(plan: dict) -> dict:
    """The interview writes a typed percent as text ("12.5"), which the review refuses. The same number, as a number."""
    plan = copy.deepcopy(plan)
    percents = {(e["id"], f["id"]) for e in plan["entities"] for f in e["fields"] if f["type"] == "percent"}
    for rule in plan["approvals"]:
        for c in rule.get("conditions", []):
            if (rule["appliesTo"]["entity"], c["field"]) in percents and isinstance(c.get("value"), str):
                c["value"] = float(c["value"])
    return plan


def accountant_rows(blueprint: dict, *, approved_digest: str) -> dict:
    """Six parts, each with a title and what the plan sets: `rows`, `rules` or a `text`. Raises PracticeError."""
    plan = approved_plan(blueprint, approved_digest)
    try:
        parts = {s["id"]: s for s in build_review(_readable(plan), tenant_id="practice")["sections"]}
        sections = [{"title": _say(parts[i]["labelKey"]), "text": TEXTS.get(i), "rows": _facts(parts[i]["items"]) if "items" in parts[i] else [
                        {"label": n["labels"], "value": _both(n["example"]) if n["configured"] else _say("acv.numbering.not_configured")}
                        for n in parts[i].get("entities", [])],
                     "rules": [_rule(r, plan) for r in parts[i].get("rules", [])]} for i in ORDER]
    except (AccountantViewError, KeyError, TypeError, ValueError, StopIteration) as exc:
        raise PracticeError("PRACTICE-PLAN", f"accountant: {type(exc).__name__}") from None
    return checked_output({**STAND_IN, "company": company_name(plan), "sections": sections})
