"""The accountant's view of the approved plan (WEB-062, slice E2): the six parts of the accountant review (DSC-016) in words. It shows
what the plan sets. No accountant has read it, so no state of a sign-off is in the answer."""
from __future__ import annotations

from decimal import Decimal

from services.discovery.accountant_view import AccountantViewError, build_review, labels

from .build import STAND_IN, PracticeError, checked_output
from . import approved_plan
from .tool_list import company_name

WORDS = {lang: labels(lang) for lang in ("en", "ar")}
ORDER = ("approval_thresholds", "tax_vat", "e_invoicing", "numbering", "posting_rules", "chart_of_accounts")   # what the owner decided first
TEXTS = {
    "posting_rules": {"en": "What a document writes to the books follows fixed rules of Seshna, outside this plan.",
                      "ar": "ما يُقيَّد في الدفاتر عن كل مستند يتبع قواعد ثابتة في Seshna، خارج هذه الخطة."},
    "numbering": {"en": "The first number your plan sets for each type of record. The practice company's records are numbered differently, "
                        "such as CUST-001 and INV-0001.",
                  "ar": "الرقم الأول الذي تحدده خطتك لكل نوع من السجلات. سجلات الشركة التجريبية مرقّمة بشكل مختلف، مثل CUST-001 وINV-0001."},
}
CHART = {   # the page shows no accounts; the one list that exists is the Saudi one (CMP-006), a draft that no accountant has signed
    "SA": {"en": "This page does not show the list of accounts. Seshna has a draft list for Saudi Arabia, outside this plan. "
                 "An accountant must sign it before a company uses real data.",
           "ar": "لا تعرض هذه الصفحة دليل الحسابات. لدى Seshna مسودة دليل للسعودية، خارج هذه الخطة. ويجب أن يوقّع عليها محاسب قبل أن تستخدم أي شركة بيانات حقيقية."},
    "other": {"en": "This page shows no list of accounts: your plan holds none, and the one list Seshna has is a draft for Saudi Arabia. "
                    "An accountant must sign a company's list of accounts before it uses real data.",
              "ar": "لا تعرض هذه الصفحة دليل حسابات: ليس في خطتك دليل، والدليل الوحيد لدى Seshna مسودة خاصة بالسعودية. "
                    "ويجب أن يوقّع محاسب على دليل حسابات الشركة قبل أن تستخدم بيانات حقيقية."},
}
EINVOICING = {   # what the plan sets is not what runs (CMP-004, CMP-011): not covered, as the approval page says (ADR-0174)
    "zatca_phase2": {"en": "Your plan sets phase 2, but it is not covered: the part that sends e-invoices is not in our library, and Seshna sends no "
                           "invoice to a tax authority. It has only the phase 1 QR code, which has not been checked with the authority's test tools. "
                           "“Sandbox” means the plan is set for testing, not for live invoices.",
                     "ar": "تحدد خطتك المرحلة الثانية، لكن هذا غير مغطى: الجزء الذي يرسل الفواتير الإلكترونية ليس في مكتبتنا، ولا ترسل Seshna أي فاتورة "
                           "إلى هيئة ضريبية. المتوفر اليوم هو رمز QR للمرحلة الأولى فقط، ولم يُختبر بأدوات الاختبار لدى الهيئة. "
                           "و«تجريبي» يعني أن الخطة مضبوطة للاختبار لا للفواتير الفعلية."},
    "other": {"en": "Your plan sets this, but it is not covered: the part that sends e-invoices is not in our library, and Seshna sends no invoice to a "
                    "tax authority. “Sandbox” means the plan is set for testing, not for live invoices.",
              "ar": "هذا ما تحدده خطتك، لكنه غير مغطى: الجزء الذي يرسل الفواتير الإلكترونية ليس في مكتبتنا، ولا ترسل Seshna أي فاتورة إلى هيئة "
                    "ضريبية. و«تجريبي» يعني أن الخطة مضبوطة للاختبار لا للفواتير الفعلية."},
}
NO_NUMBER = {"en": "E-invoicing is off, because your plan has no VAT number. To switch it on, give the number in the chat and approve the plan again.",
             "ar": "الفوترة الإلكترونية متوقفة، لأن خطتك ليس فيها رقم ضريبي. لتشغيلها، اكتب الرقم في المحادثة واعتمد الخطة من جديد."}
NOT_GIVEN = {"en": "Not given", "ar": "غير مذكور"}
NOT_SAID = {"en": "Not said", "ar": "لم يُذكر"}
VAT_OPEN = {"en": "You have not said whether you are registered for VAT. Your plan keeps the tax invoice and the VAT report, but it has "
                  "no VAT registration and no e-invoicing. Check this with your accountant.",
            "ar": "لم تذكر هل شركتك مسجلة في ضريبة القيمة المضافة. وتحتفظ الخطة بالفاتورة الضريبية وتقرير الضريبة، لكن ليس فيها "
                  "تسجيل ضريبي ولا فوترة إلكترونية. تأكد من ذلك مع محاسبك."}


CONFIRM = {"en": "Confirm", "ar": "تأكيد"}   # "submit" in the plainer word the tool list uses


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
    action, steps = CONFIRM if rule["action"] == "submit" else _say(f"acv.action_type.{rule['action']}"), []
    for s in rule["steps"]:
        then = s["escalateToRole"] if s["timeoutHours"] and s["escalateToRole"] != s["approverRole"] else None
        steps.append({"role": roles[s["approverRole"]], "mode": _say(f"acv.mode.{s['mode']}"),
                      "hours": s["timeoutHours"] if then else None, "then": roles[then] if then else None})
    when = [{lang: f"{fields[c['field']][lang]} {op[lang]} {value[lang]}" for lang in WORDS}
            for c in rule["conditions"] for op, value in [(_say(f"acv.op.{c['op']}"), VALUES[c["kind"]](c))]]
    return {"label": rule["labels"], "applies": {lang: f"{entity['labels'][lang]}: {action[lang]}" for lang in WORDS}, "when": when, "steps": steps}


def _vat_open(plan: dict) -> bool:
    """Nobody has said whether the company is registered. The interview takes the VAT report out of the plan for an owner's own No and
    for a country where we found no VAT, so a plan that holds the report without a registration waits for a person."""
    return plan["compliance"]["vat"]["registered"] is False and any(r["id"] == "vat_summary" for r in plan["reports"])


def accountant_rows(blueprint: dict, *, approved_digest: str) -> dict:
    """Six parts, each with a title and what the plan sets: `rows`, `rules` or a `text`. Raises PracticeError."""
    plan, _ = approved_plan(blueprint, approved_digest)
    try:
        mode = plan["compliance"]["eInvoicing"]["mode"]
        off = NO_NUMBER if plan["compliance"]["vat"]["registered"] and not plan["company"].get("vatNumber") else None
        texts = {**TEXTS, "e_invoicing": off if mode == "none" else EINVOICING.get(mode, EINVOICING["other"]),
                 "tax_vat": VAT_OPEN if _vat_open(plan) else None, "chart_of_accounts": CHART["SA" if plan["company"]["country"] == "SA" else "other"]}
        parts = {s["id"]: s for s in build_review(plan, tenant_id="practice")["sections"]}
        sections = [{"title": _say(parts[i]["labelKey"]), "text": texts.get(i), "rows": _facts(parts[i]["items"]) if "items" in parts[i] else [
                        {"label": n["labels"], "value": _both(n["example"]) if n["configured"] else _say("acv.numbering.not_configured")}
                        for n in parts[i].get("entities", [])],
                     "rules": [_rule(r, plan) for r in parts[i].get("rules", [])]} for i in ORDER]
        if texts["tax_vat"]:
            sections[ORDER.index("tax_vat")]["rows"][0]["value"] = dict(NOT_SAID)
    except (AccountantViewError, KeyError, TypeError, ValueError, StopIteration) as exc:
        raise PracticeError("PRACTICE-PLAN", f"accountant: {type(exc).__name__}") from None
    return checked_output({**STAND_IN, "company": company_name(plan), "sections": sections})
