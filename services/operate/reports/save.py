"""Saving a report from the chat (OPR-008, ADR-0154): the chat's change port with the report builder behind it.

`wire_report_save` gives the one object the host passes as `ChatService(change=...)`. A change turn the router marked
as a report request is drafted by `ReportBuilder` with the asking person's metric rights and handed to
`ChangeService.propose_report`; every other change turn goes on as before. Nothing is saved here: the person sees the
report in plain words, says yes to exactly that report, and the change path checks it again and applies it."""
from __future__ import annotations

from metrics import Principal
from metrics.rights import with_rights

from change import ChangeRefused, ChangeService
from change.preview import esc_text
from router.models import REPORT_REQUEST
from runtime.errors import map_report_error
from toolapi.errors import load_catalog, render_message

from .errors import ReportError

# Names of the platform's metrics in the preview; a metric without one is shown by its id. Arabic is UNREVIEWED.
METRIC_NAMES = {
    "sales.revenue": {"en": "Sales revenue", "ar": "إيرادات المبيعات"},
    "sales.revenue_net": {"en": "Sales revenue before VAT", "ar": "إيرادات المبيعات قبل ضريبة القيمة المضافة"},
    "sales.order_count": {"en": "Number of sales invoices issued", "ar": "عدد فواتير المبيعات الصادرة"},
    "finance.receivables_outstanding": {"en": "Receivables outstanding", "ar": "المستحقات غير المحصّلة"},
}
_DISPLAYS = {"table": ("table", "جدول"), "kpi": ("key figure", "رقم رئيسي"), "line": ("line chart", "رسم خطي"),
             "bar": ("bar chart", "رسم أعمدة"), "pie": ("pie chart", "رسم دائري")}
_KINDS = {"report": ("report", "تقرير"), "dashboard": ("dashboard", "لوحة متابعة")}
# The last line answers for an order that the router did not see as one: nothing is dropped in silence.
_LINES = {
    "en": ("Kind: {kind}", "Name: {name}", "Name in Arabic: {other}", "Figures: {metrics}", "Who can open it: {readers}",
           "The figures are for the whole company: the report has no filter and is not sent out by itself.",
           "Only this report is saved. Anything else in your message is not done."),
    "ar": ("النوع: {kind}", "الاسم: {name}", "الاسم بالإنجليزية: {other}", "الأرقام: {metrics}", "من يستطيع فتحه: {readers}",
           "الأرقام تشمل الشركة كلها: ليس في التقرير تصفية ولا يُرسل من تلقاء نفسه.",
           "يُحفظ هذا التقرير فقط. أي شيء آخر في رسالتك لا يُنفَّذ."),
}


class ReportRefused(ChangeRefused):
    """An `RPT-` refusal on its way to the chat: words, class and log line come from the error catalog, as for a tool
    call (`map_report_error`). A code the catalog does not have says only that changes are unavailable."""

    def __init__(self, code):
        super().__init__("change_unavailable")
        self._error = map_report_error({"code": code})
        if "domain" in self._error:
            self.code = code

    def text(self, locale: str = "en") -> str:
        lang = "ar" if str(locale).lower().startswith("ar") else "en"
        return render_message(self._error, lang, load_catalog()) or super().text(locale)


def _coded(fn, *args):
    try:
        return fn(*args)
    except ReportError as e:
        raise ReportRefused(e.code) from None


def _reader(principal, blueprints) -> Principal:
    """The verified chat caller with the rights the live setup gives them at this moment (`metrics/rights.py`)."""
    person = Principal(tenant_id=principal.tenant_id, user_id=principal.subject, role_ids=frozenset(principal.role_ids))
    try:
        return with_rights(person, blueprints.current(person.tenant_id), chat=True)[0]
    except Exception:  # noqa: BLE001  a setup that cannot be read gives nobody a right
        raise ChangeRefused("change_unavailable") from None


class ReportChecks:
    """`change.models.ReportPort` over the report builder."""

    def __init__(self, builder, blueprints):
        self._builder, self._blueprints = builder, blueprints

    def check(self, principal, report: dict) -> None:
        _coded(self._builder.check_save, _reader(principal, self._blueprints), report)

    def describe(self, report: dict, role_names: dict, locale: str) -> tuple:
        lang, other, i = ("ar", "en", 1) if str(locale).lower().startswith("ar") else ("en", "ar", 0)
        sep = "، " if lang == "ar" else ", "
        metrics = [f"{METRIC_NAMES.get(m['ref'], {}).get(lang, m['ref'])} ({_DISPLAYS[m.get('display', 'table')][i]})"
                   for m in report["metrics"]]
        readers = [(role_names.get(r) or {}).get(lang) or r for r in report["visibleToRoles"]]
        parts = {"name": report["labels"][lang], "other": report["labels"][other], "metrics": sep.join(metrics),
                 "readers": sep.join(readers), "kind": _KINDS[report["kind"]][i]}
        return tuple(line.format(**{k: esc_text(v) for k, v in parts.items()}) for line in _LINES[lang])


class ReportSavePort:
    """The chat's `ChangePort`: report requests go through the builder, the rest straight to the change service."""

    def __init__(self, changes: ChangeService, builder, blueprints):
        self._changes, self._builder, self._blueprints = changes, builder, blueprints

    def propose(self, principal, session_id: str, turn: str, decision, locale: str = "en", data: tuple = ()):
        if REPORT_REQUEST not in getattr(decision, "reasons", ()):
            return self._changes.propose(principal, session_id, turn, decision, locale, data)
        self._changes.check_report_turn(principal, decision)  # before a model call is paid for
        report = _coded(self._builder.draft, _reader(principal, self._blueprints), turn)
        return self._changes.propose_report(principal, session_id, report, decision, locale)

    def confirm(self, principal, session_id: str, decision, locale: str = "en"):
        return self._changes.confirm(principal, session_id, decision, locale)

    def cancel(self, principal, session_id: str) -> None:
        self._changes.cancel(principal, session_id)


def wire_report_save(builder, *, blueprints, **change_service) -> ReportSavePort:
    """`ChatService(change=wire_report_save(builder, blueprints=..., drafter=..., clock=..., allowed_roles=...))`.
    Saving stays off until the host adds `save_reports=True`, once the engine adapter takes such a report."""
    changes = ChangeService(blueprints=blueprints, reports=ReportChecks(builder, blueprints), **change_service)
    return ReportSavePort(changes, builder, blueprints)
