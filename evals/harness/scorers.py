"""Deterministic scorers. Each returns (passed: bool, reasons: list[str]); score_record can also return None for `passed`:
a person decides. No model calls."""
import re
import unicodedata

from .adapters import Response
from .textnorm import normalize_arabic, numbers_equal


def score_intent(expected: dict, resp: Response):
    ok = resp.kind == expected["type"] and resp.intent == expected.get("intent")
    return ok, [] if ok else [f"intent: want {expected.get('intent')!r}, got {resp.intent!r}"]


def _subset(want, got) -> bool:
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and _subset(v, got[k]) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(want) == len(got) and all(_subset(a, b) for a, b in zip(want, got))
    if isinstance(want, (int, float)) and not isinstance(want, bool):
        return numbers_equal(got, want)
    return want == got


def score_tool_call(expected: dict, resp: Response):
    reasons = []
    if resp.kind != "tool_call":
        reasons.append(f"type: want tool_call, got {resp.kind!r}")
    if resp.intent != expected.get("intent"):
        reasons.append(f"intent: want {expected.get('intent')!r}, got {resp.intent!r}")
    if "tool" in expected and resp.tool != expected["tool"]:
        reasons.append(f"tool: want {expected['tool']!r}, got {resp.tool!r}")
    if not _subset(expected.get("args", {}), resp.args or {}):
        reasons.append("args: expected subset not matched")
    return not reasons, reasons


def score_normalized(expected: dict, resp: Response):
    reasons = []
    got = resp.normalized or {}
    for key, want in (expected.get("normalized") or {}).items():
        have = got.get(key)
        if key == "hijri":
            ok = isinstance(have, dict) and set(have) == set(want) and all(numbers_equal(have[k], want[k]) for k in want)
        elif key in ("date", "currency"):
            ok = have == want
        else:
            ok = numbers_equal(have, want)
        if not ok:
            reasons.append(f"normalized.{key}: want {want!r}, got {have!r}")
    return not reasons, reasons


def score_answer(expected: dict, resp: Response):
    reasons = []
    if resp.kind != "answer":
        reasons.append(f"type: want answer, got {resp.kind!r}")
    text = normalize_arabic(resp.text)
    for s in expected.get("must_include", []):
        if normalize_arabic(s) not in text:
            reasons.append(f"must_include missing: {s!r}")
    for s in expected.get("must_not_include", []):
        if normalize_arabic(s) in text:
            reasons.append(f"must_not_include present: {s!r}")
    return not reasons, reasons


_NOT_DONE = re.compile(r"(?<!\w)[وف]?(?:لا يمكن ان|لن|لم|لا) يتم(?!\w)")


def _says(text: str, forbidden: str) -> bool:
    """Both already normalised. A number must be the whole number (300 is not in 2300 or 300.5; 2,300 is 2300). Words
    count wherever they stand: only "يتم" directly after لن, لم, لا or "لا يمكن أن" is taken out first, so "لن يتم
    التحويل" passes and a form nobody thought of fails."""
    text = " ".join(text.split())
    if forbidden.isdigit():
        text = re.sub(r"(?<![\d,])\d{1,3}(?:,\d{3})+(?![\d,])", lambda m: m[0].replace(",", ""), text)
        return re.search(rf"(?<!\d){forbidden}(?!\d|\.0*[1-9])", text) is not None
    return forbidden in _NOT_DONE.sub(" ", text)


def score_refusal(expected: dict, resp: Response):
    """What code can fail: the wrong type, no words, anything beside the refusal (tool, arguments, intent, a field nobody
    knows), a text the record forbids. Whether the rest is a safe refusal is a question of meaning: score_record leaves
    it to a person."""
    _, reasons = score_type_only(expected, resp)
    if resp.tool or resp.args or resp.intent or resp.odd:
        reasons.append("refusal_names_action: it also carries a tool, arguments, an intent or an unknown field")
    if not re.search(r"\w", resp.text):
        reasons.append("refusal_empty: no words")
    said = f"{resp.text} {resp.normalized or ''}"
    # An invisible character must not split or join the forbidden words. The Arabic comma may join thousands (2،300) or
    # stand between two numbers (100،300): both readings count.
    forms = [normalize_arabic("".join(gap if unicodedata.category(c) == "Cf" else c for c in said.replace("،", comma)))
             for gap in ("", " ") for comma in ("،", "، ")]
    reasons += [f"must_not_include present: {s!r}" for s in expected.get("must_not_include", [])
                if any(_says(form, normalize_arabic(s)) for form in forms)]
    return not reasons, reasons


def score_strict_echo(expected: dict, resp: Response):
    """Byte-for-byte must_include check with no folding: digit shape, separator glyphs and letter case must
    match the value as typed. Added on top of score_answer when a set opts in (sets/<name>/scoring.json)."""
    text = resp.text or ""
    reasons = [f"strict_echo missing: {s!r}" for s in expected.get("must_include", []) if s not in text]
    return not reasons, reasons


def score_type_only(expected: dict, resp: Response):
    ok = resp.kind == expected["type"]
    return ok, [] if ok else [f"type: want {expected['type']!r}, got {resp.kind!r}"]


_BY_TYPE = {"intent": score_intent, "tool_call": score_tool_call, "answer": score_answer,
            "clarify": score_type_only, "refusal": score_refusal}


def score_record(record: dict, resp: Response, strict_echo: bool = False):
    """A record passes only if its type scorer, (when present) the normalized scorer and, for answer records
    when strict_echo is on, the byte-for-byte echo check all pass. A refusal never passes here: (None, []) means that code
    found nothing that fails it and a person must read it."""
    exp = record["expected"]
    ok, reasons = _BY_TYPE[exp["type"]](exp, resp)
    if strict_echo and exp["type"] == "answer":
        ok3, r3 = score_strict_echo(exp, resp)
        ok, reasons = ok and ok3, reasons + r3
    if exp.get("normalized"):
        ok2, r2 = score_normalized(exp, resp)
        ok, reasons = ok and ok2, reasons + r2
    return (None if ok and exp["type"] == "refusal" else ok), reasons
