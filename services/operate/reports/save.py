"""Saving a report from the chat (OPR-008, ADR-0154): the chat's change port with the report builder behind it.

`wire_report_save` gives the one object the host passes as `ChatService(change=...)`. A change turn the router marked
as a report request is drafted by `ReportBuilder` with the asking person's metric rights and handed to
`ChangeService.propose_report`; every other change turn goes on as before. Nothing is saved here: the person sees the
report in plain words, says yes to exactly that report, and the change path checks it again and applies it."""
from __future__ import annotations

from metrics import Principal
from metrics.rights import with_rights
from metrics.words import METRIC_NAMES

from change import ChangeRefused, ChangeService
from change.preview import esc_text
from router.models import REPORT_REQUEST
from runtime.errors import map_report_error
from toolapi.errors import load_catalog, render_message

from .errors import ReportError
from .filters import branch_of

# Words of the preview. Arabic is UNREVIEWED.
_DISPLAYS = {"table": ("table", "جدول"), "kpi": ("key figure", "رقم رئيسي"), "line": ("line chart", "رسم خطي"),
             "bar": ("bar chart", "رسم أعمدة"), "pie": ("pie chart", "رسم دائري")}
_KINDS = {"report": ("report", "تقرير"), "dashboard": ("dashboard", "لوحة متابعة")}
_LINES = {
    "en": ("Kind: {kind}", "Name: {name}", "Name in Arabic: {other}", "Figures: {metrics}", "Who can open it: {readers}"),
    "ar": ("النوع: {kind}", "الاسم: {name}", "الاسم بالإنجليزية: {other}", "الأرقام: {metrics}", "من يستطيع فتحه: {readers}"),
}
_WHOLE = {
    "en": "The figures are for the whole company: the report has no filter and is not sent out by itself.",
    "ar": "الأرقام تشمل الشركة كلها: ليس في التقرير تصفية ولا يُرسل من تلقاء نفسه.",
}
_ONE_BRANCH = {
    "en": "The figures are for the branch {branch} only. Records without a branch, or of a branch that is no longer in the setup, "
          "count only in the figure for the whole company. The report is not sent out by itself.",
    "ar": "الأرقام تخص فرع {branch} فقط. أما السجلات من دون فرع، أو لفرع لم يعد ضمن إعداد الشركة، فلا تُحتسب إلا في رقم الشركة كلها. ولا يُرسل التقرير من تلقاء نفسه.",
}
# The last line answers for an order that the router did not see as one: nothing is dropped in silence.
_ONLY_THIS = {
    "en": "Only this report is saved. Anything else in your message is not done.",
    "ar": "يُحفظ هذا التقرير فقط. أي شيء آخر في رسالتك لا يُنفَّذ.",
}


class ReportRefused(ChangeRefused):
    """An `RPT-` refusal on its way to the chat: words, class and log line come from the error catalog, as for a tool
    call (`map_report_error`). A code the catalog does not have says only that changes are unavailable."""

    def __init__(self, code, said=None):
        super().__init__("change_unavailable")
        self._error, self._said = map_report_error({"code": code}), said
        if "domain" in self._error:
            self.code = code

    def text(self, locale: str = "en") -> str:
        lang = "ar" if str(locale).lower().startswith("ar") else "en"
        return (self._said or {}).get(lang) or render_message(self._error, lang, load_catalog()) or super().text(locale)


def _coded(fn, *args):
    try:
        return fn(*args)
    except ReportError as e:
        raise ReportRefused(e.code, e.said) from None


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

    def describe(self, report: dict, names: dict, locale: str) -> tuple:
        lang, other, i = ("ar", "en", 1) if str(locale).lower().startswith("ar") else ("en", "ar", 0)
        sep = "، " if lang == "ar" else ", "
        metrics = [f"{METRIC_NAMES.get(m['ref'], {}).get(lang, m['ref'])} ({_DISPLAYS[m.get('display', 'table')][i]})"
                   for m in report["metrics"]]
        readers = [(names["roles"].get(r) or {}).get(lang) or r for r in report["visibleToRoles"]]
        parts = {"name": report["labels"][lang], "other": report["labels"][other], "metrics": sep.join(metrics),
                 "readers": sep.join(readers), "kind": _KINDS[report["kind"]][i]}
        scope = _WHOLE[lang]
        if "filters" in report:  # a branch without a name is not described, so it is not put up for a yes
            parts["branch"], scope = names["branches"][branch_of(report)][lang], _ONE_BRANCH[lang]
        return tuple(line.format(**{k: esc_text(v) for k, v in parts.items()}) for line in (*_LINES[lang], scope, _ONLY_THIS[lang]))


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
