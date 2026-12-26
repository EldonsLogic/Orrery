"""The preview a user confirms. Built from the diff alone (no model prose); bilingual summary line is a template."""
from __future__ import annotations

import json
import unicodedata

from .edits import MAX_VALUE_CHARS
from .models import MAX_PREVIEW_OPS, Preview, Proposal


def _ar(locale) -> bool:
    return str(locale).lower().startswith("ar")


def _esc(s: str) -> str:
    """Line breaks, control and bidi/format characters and backslashes are shown as escapes, so a drafted value can
    never fake a row or reorder the text: what is shown is exactly what is applied."""
    return "".join(ch if ch != "\\" and unicodedata.category(ch) not in ("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn")
                   else ("\\\\" if ch == "\\" else f"\\u{ord(ch):04x}" if ord(ch) < 0x10000 else f"\\U{ord(ch):08x}")
                   for ch in s)


def esc_text(v) -> str:
    """Drafted or tenant text inside a plain-words line."""
    return _esc(str(v))


def _clip(v, n=200):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True)
    return _esc(s if len(s) <= n else s[:n] + "...")


def _shown(o) -> str:
    return _clip(o.get("after"), MAX_VALUE_CHARS) if o["code"] == "BPD-REPORT-ADDED" else _clip(o.get("after"))


# A renamed report in words: in the reader's language, for the English and the Arabic name. Arabic is UNREVIEWED.
_RENAMED = {"en": {"en": "English name of the report", "ar": "Arabic name of the report"},
            "ar": {"en": "اسم التقرير بالإنجليزية", "ar": "اسم التقرير بالعربية"}}


def _renamed(path, o, lang: str) -> str:
    if len(path) != 4 or path[0] != "reports" or path[2] != "labels" or path[3] not in _RENAMED[lang]:
        return ""
    old, new = ("الاسم الحالي", "الاسم الجديد") if lang == "ar" else ("now", "new")
    return f"{_RENAMED[lang][path[3]]}: {old} \"{o['before']}\", {new} \"{o['after']}\""


def build_preview(p: Proposal, locale: str = "en", lines: tuple = ()) -> Preview:
    ops = tuple({"code": o["code"], "impact": o["impact"], "subject": o["subject"], "property": o["property"],
                 "pointer": _esc(str(o["pointer"])), "op": o["op"], "before": _clip(o.get("before")),
                 "after": _shown(o), "labels": o.get("labels")} for o in p.diff["ops"][:MAX_PREVIEW_OPS])
    words = [_renamed(d["path"], o, "ar" if _ar(locale) else "en") for d, o in zip(p.diff["ops"], ops)]
    if not lines and any(words):
        lines = tuple(w or f"{o['pointer']}: {o['before']} -> {o['after']}" for w, o in zip(words, ops))
    risk = p.diff["risk"]
    n = len(p.diff["ops"])
    if _ar(locale):
        text = f"سيتم تطبيق {n} تغيير على الإعدادات. قل \"نعم\" للتأكيد خلال مدة محدودة."
    else:
        text = f"{n} change(s) to your configuration. Say \"yes\" to confirm, within the time limit."
    return Preview(p.action_id, p.digest, p.risk, p.expires_at, ops, dict(risk["counts"]), bool(risk["needsDdlPlanGate"]),
                   text, locale, lines)


def applied_text(n: int, locale: str) -> str:
    return f"تم تطبيق {n} تغيير." if _ar(locale) else f"Applied {n} change(s)."
