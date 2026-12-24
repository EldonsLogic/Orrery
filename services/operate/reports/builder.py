"""ReportBuilder. See package docstring and README.md.

`drafter(principal, request_text, catalog) -> dict` is an injected port. It sees the caller's metric catalog
(ids, label keys, units, grains) and the user's request as data, never the events. Its output is untrusted:
it is checked against the Blueprint `report` shape and the caller's own permissions before anything is returned.
A drafter carries a filter, split or schedule the person asked for into the draft, so it is refused in clear words
(RPT-009) and never dropped in silence.
"""
from __future__ import annotations

import copy
import re
import unicodedata

from metrics import MetricError, Principal
from metrics.registry import MINOR_UNITS

from .errors import ReportError

_ID = re.compile(r"[a-z][a-z0-9_]{1,63}")
_REF = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}")
_DISPLAYS = ("table", "kpi", "line", "bar", "pie")
_KEYS = {"id", "kind", "labels", "entity", "metrics", "filters", "visibleToRoles", "schedule", "provenance"}
_DRAFT_KEYS = _KEYS - {"provenance"}
_METRIC_KEYS = {"ref", "display", "groupBy"}
MAX_REQUEST = 5000
PROVENANCE = {"source": "interview", "ref": "report_builder", "humanEdited": False}
# A number token: optional sign (only at a word start), then digits with comma thousands groups only, then decimals.
_NUM = re.compile(r"(?<![\w.,])([-\u2212]?)([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.([0-9]+))?(?![\w])")
_DATE = re.compile(r"(?<![\w-])[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?(?![\w-])")
_WORDS = re.compile(r"[^\W\d_]+")
# Best-effort list; "one" alone is left out (too common). The guarantee is for digits; humans review prose.
_NUMBER_WORDS = frozenset("""zero two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million
billion half double doubled triple tripled twice thrice dozen percent
صفر اثنان اثنين ثلاثة ثلاث اربعة أربعة اربع أربع خمسة خمس ستة ست سبعة سبع ثمانية ثماني تسعة تسع عشرة عشر مئة مائة
ألف الف آلاف مليون ملايين نصف ضعف أضعاف اضعاف بالمئة بالمائة""".split())
_LABEL_NUM = re.compile(r"[0-9]+(?:[.,][0-9]+)*")
_CODE_BEFORE = re.compile(r"(?<![A-Za-z])([A-Za-z]{3})\s*$")
_CODE_AFTER = re.compile(r"^\s*([A-Za-z]{3})(?![A-Za-z])")
_SYMBOLS = "$€£¥﷼"
# Currency codes we do not compute in but that must never pass as the row's unit (best effort, not the whole ISO list).
_OTHER_CODES = frozenset("""USD EUR GBP JPY CNY CAD AUD NZD CHF HKD SGD INR PKR TRY RUB ZAR SEK NOK DKK PLN KRW BRL MXN
EGP QAR OMR BHD KWD JOD LBP IQD YER IRR SYP MAD TND DZD LYD SDG""".split())
# Codes that are also ordinary English words ("Try 2 invoices"): a unit only when written in capitals.
_WORD_CODES = frozenset({"TRY", "MAD", "RUB", "CAD"})
# The currencies each symbol can mean; a symbol beside a figure must include the row's currency.
_SYMBOL_CURRENCIES = {
    "$": frozenset({"USD", "CAD", "AUD", "NZD", "HKD", "SGD"}),
    "€": frozenset({"EUR"}),
    "£": frozenset({"GBP", "EGP"}),
    "¥": frozenset({"JPY", "CNY"}),
    "﷼": frozenset({"SAR", "QAR", "OMR", "YER", "IRR"}),
}


def _text(v) -> bool:
    """A model-written label: bounded, and no figures. Small whole numbers ("Top 10") are fine; anything
    larger, decimal, grouped or a percentage could pass for a computed figure and is refused."""
    if not (isinstance(v, str) and 1 <= len(v) <= 200):
        return False
    if any(w in _NUMBER_WORDS for w in _WORDS.findall(v.lower())):  # same number-word policy as narratives
        return False
    d = _digits(v)
    for m in _LABEL_NUM.finditer(d):
        t = m.group()
        if not t.isdigit() or len(t) > 2 or d[m.end():m.end() + 1] == "%":
            return False
    return "%" not in d and "٪" not in v


class ReportBuilder:
    def __init__(self, metric_service, drafter):
        self._svc = metric_service
        self._drafter = drafter

    # ---- draft -------------------------------------------------------------------------------------------
    def draft(self, principal, request_text) -> dict:
        p = self._principal(principal)
        if not isinstance(request_text, str) or not request_text.strip() or len(request_text) > MAX_REQUEST:
            raise ReportError("RPT-001")
        try:
            catalog = self._svc.catalog(p)
            allowed = {m["id"] for m in catalog}
        except Exception:  # as in run(): one broken metric entry refuses every id alike, coded
            raise ReportError("RPT-007") from None
        if not catalog:
            raise ReportError("RPT-002")
        try:
            raw = self._drafter(p, request_text, copy.deepcopy(catalog))
        except Exception:
            raise ReportError("RPT-006") from None
        if not isinstance(raw, dict):
            raise ReportError("RPT-006")
        report = {k: copy.deepcopy(v) for k, v in raw.items() if k != "provenance"}
        if _asks_more(report):
            raise ReportError("RPT-009")
        self._shape(report, _DRAFT_KEYS)
        self._permitted(p, report, allowed)
        report["provenance"] = dict(PROVENANCE)
        return report

    def check_save(self, principal, report) -> None:
        """The checks of `draft()` once more on a definition about to be saved, with the rights `principal` has now."""
        p = self._principal(principal)
        r = self.check_definition(report)
        if report.get("provenance") != PROVENANCE:
            raise ReportError("RPT-001")
        try:
            allowed = {m["id"] for m in self._svc.catalog(p)}
        except Exception:
            raise ReportError("RPT-007") from None
        self._permitted(p, r, allowed)

    def _permitted(self, p, report, allowed) -> None:
        for m in report["metrics"]:
            # unknown and unreadable look the same, so a caller cannot probe which metric ids exist
            if m["ref"] not in allowed:
                raise ReportError("RPT-004")
        # visibility may not widen access: each viewer role must be able to read every metric in the report
        for ref in (m["ref"] for m in report["metrics"]):
            if not set(report["visibleToRoles"]) <= self._definition(p, ref)["roles"]:
                raise ReportError("RPT-005")

    # ---- run ---------------------------------------------------------------------------------------------
    def run(self, principal, report, params, *, events=None, cache=True, checkpoint=None) -> dict:
        """`events`, `cache`: passed to `MetricService.get` (one snapshot per request; a route run sets
        cache=False). `checkpoint()` is called before each metric; if it raises (a deadline), the run refuses
        RPT-007. A cross-tenant event (MET-004) is raised as is, never folded into RPT-007 (ADR-0126 item 5)."""
        p = self._principal(principal)
        r = self.check_definition(report)
        if not isinstance(params, dict):
            raise ReportError("RPT-001")
        if not (p.role_ids & set(r["visibleToRoles"])):
            raise ReportError("RPT-005")
        try:
            readable = {c["id"] for c in self._svc.catalog(p)}
        except Exception:
            raise ReportError("RPT-007") from None
        rows = []
        for m in r["metrics"]:
            if m["ref"] not in readable:  # unknown and unreadable look the same, as in draft()
                raise ReportError("RPT-004")
            d = self._definition(p, m["ref"])
            keys = {"period" if d["grain"] == "month" else "as_of"} | ({"currency"} if d["unit"] == "money" else set())
            try:
                if checkpoint is not None:
                    checkpoint()
                res = self._svc.get(p, m["ref"], {k: v for k, v in params.items() if k in keys},
                                    events=events, cache=cache)
            except MetricError as e:
                code = getattr(e, "code", None)
                if type(code) is str and code == "MET-004":
                    raise
                raise ReportError(_refusal(code)) from None
            except Exception:  # event loader or other port failure: coded, no data in the message
                raise ReportError("RPT-007") from None
            rows.append({"metric_id": res["metric_id"], "label_key": res["label_key"], "unit": res["unit"],
                         "display": m.get("display", "table"), "params": copy.deepcopy(res["params"]),
                         "currency": res["currency"], "value": res["value"], "watermark": res["watermark"]})
        return {"report_id": r["id"], "labels": r["labels"], "rows": rows}

    # ---- narrative check ---------------------------------------------------------------------------------
    @staticmethod
    def check_narrative(result, text) -> bool:
        """Every figure the model wrote must equal a computed figure of the result, sign included.

        Digits are normalised (Arabic-Indic digits and separators). Commas count only as thousands groups
        ("1,234" yes, "1,50" no). The period or as-of date is accepted only in date shape (2026-11), never as
        loose digits. Number words (best-effort English and Arabic list) are refused. Anything else: RPT-008."""
        if not isinstance(result, dict) or not isinstance(text, str):
            raise ReportError("RPT-008")
        try:
            rows = result["rows"]
            if not isinstance(rows, list) or not rows:
                raise ValueError("rows")
            figures, dates = {}, set()  # canonical figure -> [(unit, currency)] of the rows that hold it
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row["params"], dict):
                    raise ValueError("row")
                figures.setdefault(_canon(str(row["value"])), []).append((row.get("unit"), row.get("currency")))
                for v in row["params"].values():
                    if isinstance(v, str) and _DATE.fullmatch(v):
                        dates.add(v)
        except (KeyError, TypeError, AttributeError, ValueError):
            raise ReportError("RPT-008") from None
        body = _digits(text)
        for d in _DATE.findall(body):
            if d not in dates:
                raise ReportError("RPT-008")
        body = _DATE.sub(" ", body)
        for w in _WORDS.findall(body.lower()):
            if w in _NUMBER_WORDS:
                raise ReportError("RPT-008")
        spans = []
        for m in _NUM.finditer(body):
            tok = ("-" if m.group(1) else "") + m.group(2).replace(",", "") + ("." + m.group(3) if m.group(3) else "")
            if tok not in figures or not _unit_ok(body, m.start(), m.end(), figures[tok]):
                raise ReportError("RPT-008")
            spans.append((m.start(), m.end()))
        # every digit must belong to a checked figure or date: digits glued to letters ("x150", "2invoices")
        # are unparsed spans and are refused, not skipped
        rest = list(body)
        for a, b in spans:
            rest[a:b] = " " * (b - a)
        if any(ch.isdigit() for ch in rest):
            raise ReportError("RPT-008")
        return True

    # ---- helpers -----------------------------------------------------------------------------------------
    def _definition(self, p, ref) -> dict:
        """One metric definition, read with the rights of `p`. Call it only for an id in the catalog of `p`: for
        any other id a failure here (RPT-007) would tell `p` that the id exists. Any doubt refuses. Each field is
        read once; the caller gets a fresh dict of exactly the values that were checked."""
        try:
            d = self._svc.definition(p, ref)
            if type(d) is not dict:
                raise ReportError("RPT-007")
            ident, grain, unit, roles = d["id"], d["grain"], d["unit"], d["roles"]
            if not (type(ident) is str and ident == ref and type(grain) is str and grain in ("month", "as_of")
                    and type(unit) is str and unit in ("money", "count") and type(roles) in (set, frozenset)):
                raise ReportError("RPT-007")
            roles = frozenset(roles)
            if not all(type(x) is str for x in roles):
                raise ReportError("RPT-007")
        except MetricError as e:
            raise ReportError(_refusal(getattr(e, "code", None))) from None
        except Exception:
            raise ReportError("RPT-007") from None
        return {"grain": grain, "unit": unit, "roles": roles}

    @staticmethod
    def _principal(principal):
        if not isinstance(principal, Principal) or not principal.tenant_id or not principal.user_id:
            raise ReportError("RPT-007")
        return principal

    @staticmethod
    def check_definition(report) -> dict:
        """The valid-definition check of a stored report (provenance ignored); RPT-001 if invalid. The report
        routes list and run a report only when it passes (ADR-0126 item 4 (g)). Returns the checked definition."""
        if not isinstance(report, dict):
            raise ReportError("RPT-001")
        r = {k: v for k, v in report.items() if k != "provenance"}
        ReportBuilder._shape(r, _DRAFT_KEYS)
        return r

    @staticmethod
    def _shape(r, allowed_keys):
        if set(r) - allowed_keys or not {"id", "kind", "labels", "metrics", "visibleToRoles"} <= set(r):
            raise ReportError("RPT-001")
        if not isinstance(r["id"], str) or not _ID.fullmatch(r["id"]) or r["kind"] not in ("report", "dashboard"):
            raise ReportError("RPT-001")
        lab = r["labels"]
        if not isinstance(lab, dict) or set(lab) != {"ar", "en"} or not all(_text(v) for v in lab.values()):
            raise ReportError("RPT-001")
        ms = r["metrics"]
        if not isinstance(ms, list) or not ms or len(ms) > 20:
            raise ReportError("RPT-001")
        for m in ms:
            if not isinstance(m, dict) or set(m) - _METRIC_KEYS or not isinstance(m.get("ref"), str) \
                    or not _REF.fullmatch(m["ref"]) or m.get("display", "table") not in _DISPLAYS:
                raise ReportError("RPT-001")
            if "groupBy" in m:  # no dimensions are sliceable in v0 (semantic layer), so none may be requested
                raise ReportError("RPT-001")
        roles = r["visibleToRoles"]
        if not isinstance(roles, list) or not roles or not all(isinstance(x, str) and _ID.fullmatch(x) for x in roles):
            raise ReportError("RPT-001")
        if "filters" in r or "schedule" in r or "entity" in r:  # v0: metric refs only; filters need dimensions
            raise ReportError("RPT-001")


def _asks_more(draft) -> bool:
    """A filter, a split or a schedule: well meant, but a saved report cannot hold it yet (README, Limits)."""
    metrics = draft.get("metrics")
    return bool(draft.get("filters") or draft.get("schedule")
                or any(isinstance(m, dict) and m.get("groupBy") for m in (metrics if isinstance(metrics, list) else ())))


def _refusal(code) -> str:
    """The report code for the `code` of a MetricError. A code that is not plain text is never compared."""
    return "RPT-004" if type(code) is str and code in ("MET-001", "MET-002") else "RPT-007"


def _digits(s: str) -> str:
    """Arabic-Indic digits and separators to ASCII. Signs and hyphens are left alone."""
    out = []
    for ch in s:
        if ch == "٫":
            out.append(".")
        elif ch == "٬":
            out.append(",")
        elif ch.isdigit() and unicodedata.digit(ch, None) is not None:
            out.append(str(unicodedata.digit(ch)))
        else:
            out.append(ch)
    return "".join(out)


def _canon(value: str) -> str:
    """A computed figure as the exact string a narrative must use (sign kept, no thousands commas)."""
    v = _digits(value).replace("\u2212", "-")
    if not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", v):
        raise ValueError("figure")
    return v


def _unit_ok(body: str, start: int, end: int, holders) -> bool:
    """The unit written next to a figure must fit the computed row(s) that hold it. Metrics have units money
    and count only: a percent sign is never right; a currency (ISO code or symbol) is right only on a money
    row, and an ISO code must be that row's currency. No unit written: accepted (prose is human-reviewed)."""
    before, after = body[:start], body[end:]
    if after[:1] in ("%", "٪") or before.rstrip()[-1:] in ("%", "٪") or after.lstrip()[:1] in ("%", "٪"):
        return False
    # Every code and every symbol beside the figure, on both sides, must fit the row: one that cannot be the
    # row's currency refuses the figure ("USD 150.50 SAR", "$150.50﷼").
    codes = set()
    for rx, part in ((_CODE_AFTER, after), (_CODE_BEFORE, before)):
        m = rx.search(part)
        code = m.group(1).upper() if m else ""  # any case: "usd" is a code too; only known codes are units
        if code in _WORD_CODES and m.group(1) != code:  # "try", "Try": a word, not Turkish lira
            continue
        if code in MINOR_UNITS or code in _OTHER_CODES:  # "2 VAT invoices" is prose
            codes.add(code)
    syms = {ch for ch in (after.lstrip()[:1], before.rstrip()[-1:]) if ch and ch in _SYMBOLS}
    if not codes and not syms:
        return True
    return any(u == "money" and all(c == code for code in codes) and all(c in _SYMBOL_CURRENCIES[sy] for sy in syms)
               for u, c in holders)
