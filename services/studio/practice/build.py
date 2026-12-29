"""The practice build: the plan's own build steps, carried out on the in-memory stand-in (QA-009).

It reuses the Studio session (real compiler, real adapter contract) and names the stand-in in code, so STUDIO_ENGINE and
ADAPTER_HARNESS are never read here. The stand-in asks for a team review id; the session makes one up, which is allowed on a sandbox
of synthetic data only, and the output says that the team check was skipped."""
from __future__ import annotations

import copy
import hashlib
import json
import threading
from collections import OrderedDict
from pathlib import Path

from .. import _paths as P
from ..digests import content_digest  # the digest the owner approves
from ..engine import FAKE_UNSUPPORTED_FIELD_TYPES, Engine
from ..server import ENGINE_NAME
from ..session import Session, StudioError
from adapter.harness import FakeHarness  # type: ignore  # noqa: E402
from build_state.canon import plain  # type: ignore  # noqa: E402
from build_state.errors import BuildStateError  # type: ignore  # noqa: E402
from registry import Registry  # type: ignore  # noqa: E402
from simulator.plan import AUTO_RUN  # type: ignore  # noqa: E402
from validator import ValidationContext, accepted, validate  # type: ignore  # noqa: E402
from services.operate.toolapi.generate import generate_tool_api  # noqa: E402  (services/operate stays off the import path)

MAPPING = Path(__file__).with_name("mapping.json")
REPORT_PARTS = P.BLUEPRINT_DIR / "library" / "reports"
MAX_PLAN_CHARS = 250_000     # the interview's largest plan (50 branches) is under 120,000
STAND_IN = {"standIn": True, "realSystemBuilt": False}

# Arabic is a draft until a native reader has checked it.
NOTICES = {
    "company": {"en": "Sample records for your plan. No real system has been built.",
                "ar": "سجلات تجريبية لخطتك. لم يُبنَ أي نظام حقيقي بعد."},
    "build": {"en": "Built on a practice system inside this demo, to show the steps. The real build runs on our business system.",
              "ar": "بُني على نظام تجريبي داخل هذا العرض لتوضيح الخطوات. البناء الحقيقي يتم على نظام الأعمال لدينا."},
    "teamCheck": {"en": "In real use our team checks the plan before building. This demo skips that check.",
                  "ar": "في الاستخدام الفعلي يراجع فريقنا الخطة قبل البناء. هذا العرض يتجاوز هذه المراجعة."},
    "month": {"en": "A made-up month, run on the same practice system. It shows how we test a plan. It does not test the real system.",
              "ar": "شهر تجريبي على النظام التجريبي نفسه. يوضح كيف نختبر الخطة، ولا يختبر النظام الحقيقي."},
}
STEP_LABELS = {
    "settings.set": {"en": "Company, tax and language settings", "ar": "إعدادات الشركة والضريبة واللغة"},
    "component.enable": {"en": "Parts switched on", "ar": "أجزاء تم تفعيلها"},
    "location.branch": {"en": "Branches", "ar": "الفروع"},
    "location.warehouse": {"en": "Warehouses", "ar": "المستودعات"},
    "location.department": {"en": "Departments", "ar": "الأقسام"},
    "entity.add": {"en": "Kinds of records", "ar": "أنواع السجلات"},
    "entity.lines": {"en": "Kinds of lines inside the records", "ar": "أنواع البنود داخل السجلات"},
    "role.upsert": {"en": "Roles and what they may do", "ar": "الأدوار وصلاحياتها"},
    "workflow.upsert": {"en": "Steps a record goes through", "ar": "المراحل التي يمر بها السجل"},
    "approval.upsert": {"en": "Approval rules", "ar": "قواعد الاعتماد"},
    "report.upsert": {"en": "Reports", "ar": "التقارير"},
}
OTHER_STEPS = {"en": "Other settings", "ar": "إعدادات أخرى"}
SETTINGS = {   # what each setting of the build is called
    "/company/country": {"en": "Country", "ar": "الدولة"},
    "/company/industry": {"en": "Line of business", "ar": "نشاط الشركة"},
    "/company/languages": {"en": "Languages of the company", "ar": "لغات الشركة"},
    "/company/legalName": {"en": "Company name", "ar": "اسم الشركة"},
    "/company/locale": {"en": "Currency", "ar": "العملة"},
    "/company/vatNumber": {"en": "VAT number", "ar": "الرقم الضريبي"},
    "/compliance/country": {"en": "Country whose tax rules apply", "ar": "الدولة التي تُطبَّق قواعدها الضريبية"},
    "/compliance/countryPack": {"en": "Tax rules of that country", "ar": "القواعد الضريبية لتلك الدولة"},
    "/compliance/documentLanguages": {"en": "Languages of documents", "ar": "لغات المستندات"},
    "/compliance/eInvoicing": {"en": "E-invoicing", "ar": "الفوترة الإلكترونية"},
    "/compliance/hijriDisplay": {"en": "Hijri dates", "ar": "التاريخ الهجري"},
    "/compliance/payroll": {"en": "Payroll rules", "ar": "قواعد الرواتب"},
    "/compliance/vat": {"en": "VAT", "ar": "ضريبة القيمة المضافة"},
    "/i18n/defaultLocale": {"en": "First language of the screens", "ar": "لغة الشاشات الأولى"},
    "/i18n/labelOverrides": {"en": "Names of records in both languages", "ar": "أسماء السجلات باللغتين"},
}
ERRORS = {
    "PRACTICE-PLAN": {"en": "This plan can't be built in the demo. Go back to the chat, check your answers and approve the plan again.",
                      "ar": "لا يمكن بناء هذه الخطة في العرض. ارجع إلى المحادثة وراجع إجاباتك ثم اعتمد الخطة من جديد."},
    "PRACTICE-SIZE": {"en": "This company is too large for the online demo. Go back to the chat, give a smaller number of branches and approve the plan again.",
                      "ar": "هذه الشركة أكبر من أن يتسع لها العرض التجريبي. ارجع إلى المحادثة واكتب عددًا أقل من الفروع ثم اعتمد الخطة من جديد."},
    "PRACTICE-MONTH": {"en": "The sample month doesn't fit this plan, so the test month was not run.",
                       "ar": "الشهر التجريبي لا يناسب هذه الخطة، لذلك لم يُشغَّل."},
    "PRACTICE-RELEASE": {"en": "One of the chosen items is not waiting for a decision. Nothing was entered in the books. Reload the list and choose again.",
                         "ar": "أحد العناصر المختارة لا ينتظر قرارًا. لم يُقيَّد أي شيء في الدفاتر. أعد تحميل القائمة واختر من جديد."},
    "PRACTICE-PAYMENT": {"en": "A payment can't be approved before its invoice. Choose the invoice too and try again. Nothing was entered in the books.",
                         "ar": "لا يمكن اعتماد دفعة قبل فاتورتها. اختر الفاتورة أيضًا وحاول مرة أخرى. لم يُقيَّد أي شيء في الدفاتر."},
    "PRACTICE-TEXT": {"en": "A name in the plan or the sample month can't be shown. Change the name and try again.",
                      "ar": "يوجد اسم في الخطة أو الشهر التجريبي لا يمكن عرضه. غيّر الاسم وحاول مرة أخرى."},
}


class PracticeError(ValueError):
    """A refusal with a stable code, the place it was found (for our log) and a plain message in both languages."""

    def __init__(self, code: str, where: str = ""):
        super().__init__(f"{code} {where}".strip())
        self.code, self.where = code, where

    def body(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": dict(ERRORS[self.code])}}


def _manifests(folder: Path) -> list:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def library() -> list:
    """The component manifests of the demo: the Studio's own and the report parts the interview's plan uses."""
    return _manifests(P.REGISTRY_DIR) + _manifests(REPORT_PARTS)


class Passed:
    """The digests of the last plans that passed the validator. One approval asks for the same check three times, and it is most of
    the work. A digest says nothing about the plan; it covers all of the plan and all of the component library, the two things that
    the check is given. The rules and the schema are read once per process, and this memory ends with the process."""

    def __init__(self, most: int):
        self._most, self._seen, self._lock = most, OrderedDict(), threading.Lock()

    def __contains__(self, key: str) -> bool:
        with self._lock:
            if key in self._seen:
                self._seen.move_to_end(key)
            return key in self._seen

    def add(self, key: str) -> None:
        with self._lock:
            self._seen[key] = None
            while len(self._seen) > self._most:
                self._seen.popitem(last=False)


PASSED = Passed(200)


def check_plan(blueprint) -> tuple:
    """(own copy, digest). Plain data within the size limit that the validator accepts with the component library, as the
    compiler asks it to: `release` builds nothing, so it must refuse here what `practise` refuses."""
    try:
        plan = plain(blueprint)
        if len(json.dumps(plan, ensure_ascii=False)) > MAX_PLAN_CHARS:
            raise PracticeError("PRACTICE-SIZE", "plan: size")
        digest = content_digest(plan)
    except BuildStateError as exc:
        raise PracticeError("PRACTICE-PLAN", f"plan: {exc}") from None
    parts = library()
    key = hashlib.sha256(f"{digest}\n{json.dumps(parts, sort_keys=True)}".encode("utf-8")).hexdigest()
    if key not in PASSED:
        found = validate(plan, ValidationContext(registry=Registry.from_manifests(parts).as_validation_context_registry())).errors
        if found:
            raise PracticeError("PRACTICE-PLAN", f"plan: {found[0].code}")
        PASSED.add(key)
    return plan, digest


def make_tools(plan: dict) -> dict:
    """The plan's tool list with a risk level for each tool."""
    try:
        made = generate_tool_api(plan)
        return made.definition_set() if made.ok else _refuse("tools")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:   # a plan the generator cannot read at all
        raise exc if isinstance(exc, PracticeError) else PracticeError("PRACTICE-PLAN", f"tools: {type(exc).__name__}") from None


def _refuse(where: str):
    raise PracticeError("PRACTICE-PLAN", where)


class PracticeSession(Session):
    """One Studio session for one plan, on the in-memory stand-in only."""

    def __init__(self, plan: dict):
        super().__init__(Engine("fake", FakeHarness, FAKE_UNSUPPORTED_FIELD_TYPES))
        self._manifests = library()
        self.registry = Registry.from_manifests(copy.deepcopy(self._manifests))
        self.mapping = json.loads(MAPPING.read_text(encoding="utf-8"))
        # `unmapped` names every field of the full template that is not mapped. The owner may have answered that a part is
        # not used; the compiler refuses a list that names a field the plan does not have.
        have = {(e["id"], f["id"]) for e in plan["entities"] for f in e["fields"]}
        self.mapping["unmapped"] = [u for u in self.mapping["unmapped"] if (u["blueprintEntity"], u["blueprintField"]) in have]
        self.blueprint = plan


def _left_out(plan: dict) -> list:
    return [{"en": f"{e['labels']['en']}: {f['labels']['en']}. The practice system can't hold files.",
             "ar": f"{e['labels']['ar']}: {f['labels']['ar']}. النظام التجريبي لا يحفظ الملفات."}
            for e in plan["entities"] for f in e["fields"] if f.get("type") in FAKE_UNSUPPORTED_FIELD_TYPES]


def _thing(step: dict, parts: dict, own: dict) -> tuple:
    """(the row a build step is counted in, the name of what it set up). A part for one kind of record has the plan's own name of it."""
    kind, what = step["kind"], step["params"].get("definition", {})
    if kind == "settings.set":
        name = SETTINGS.get(step["pointer"] + step["params"]["property"], OTHER_STEPS)
    elif kind == "component.enable":
        part = step["subject"]["id"]
        # without the library's own remark: the page marks a sample part in its own words, see `samples` in `build_plan`
        name = own.get(part.split(".")[-1]) or {k: v.removesuffix(" (fixture)").removesuffix(" (تجريبي)") for k, v in parts[part].items()}
    else:
        name = what.get("pluralLabels") or what["labels"]
        kind = f"location.{what['kind']}" if kind == "location.upsert" else "entity.lines" if what.get("kind") == "child" else kind
    return kind, name


def build_plan(plan: dict, tools: dict) -> dict:
    try:
        session = PracticeSession(copy.deepcopy(plan))
        res = session.apply({})
    except StudioError as exc:
        raise PracticeError("PRACTICE-PLAN", f"build: {exc.code}") from None
    if not res["ok"]:
        raise PracticeError("PRACTICE-PLAN", "build: " + (res.get("refusals") or [{"code": res.get("status")}])[0]["code"])
    left_out = _left_out(plan)
    if len(left_out) != res["droppedFields"]:   # never report a build as fuller than it was
        raise PracticeError("PRACTICE-PLAN", "build: fields left out")
    rows, parts = {}, {m["id"]: m["name"] for m in session._manifests}   # row -> the names of what it set up, in the order the build first meets them
    own = {e["id"]: e.get("pluralLabels") or e["labels"] for e in plan["entities"]}
    ours, samples = {m["id"] for m in _manifests(REPORT_PARTS)}, []   # a manifest has no field for it: a part is a sample unless it stands in our library
    for step in session.last_applied["steps"]:
        kind, name = _thing(step, parts, own)
        rows.setdefault(kind, []).append(name)
        if kind == "component.enable" and step["subject"]["id"] not in ours:
            samples.append(len(rows[kind]) - 1)
    checks, risks = res["postConditions"], [t["risk_class"] for t in tools["tools"]]
    return {**STAND_IN, "teamCheck": "skipped",
            "steps": [{"kind": k, "label": dict(STEP_LABELS.get(k, OTHER_STEPS)), "count": len(names),
                       "names": {lang: [n[lang] for n in names] for lang in ("en", "ar")},   # short: it is stored with every company
                       **({"samples": samples} if k == "component.enable" else {})} for k, names in rows.items()],   # which of the names, counted from 0
            "stepCount": res["stepStatus"].get("applied", 0), "checks": {"total": checks["total"], "passed": checks["passed"]},
            "leftOut": left_out,
            "tools": {"total": len(risks), "readOnly": risks.count("R0"), "needPerson": sum(1 for r in risks if r not in AUTO_RUN)}}


def checked_output(out: dict) -> dict:
    """The engine is invisible (ADR-0016): a name typed into the plan or the month must not bring it back. Own copy."""
    text = json.dumps(out, ensure_ascii=False)
    if ENGINE_NAME.search(text):
        raise PracticeError("PRACTICE-TEXT")
    return json.loads(text)
