"""Wire formats of contracts/report-routes.md: request checks, free-text cleaning, the opaque watermark and the
JSON answer. No server text ever leaves: errors are `{"code"}` only."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from agui.events import ENGINE_MARKERS

ID = re.compile(r"[a-z0-9_]{1,64}")
MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
DAY = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])")
MAX_BODY_BYTES = 1024
MAX_TEXT = 200
YEARS_BACK = 10  # proposed (ADR-0126 item 14)
RUN_KEYS = frozenset({"report_id", "period", "as_of"})
_DROP = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})  # control, format (bidi), surrogate, private use, unassigned
_WATERMARK_LABEL = b"seshna/report-routes/watermark/v1\x00"  # own label: never a cursor key (ADR-0126 item 11)
SAFE_INT = 2 ** 53 - 1
BASE_HEADERS = (("content-type", "application/json; charset=utf-8"), ("cache-control", "no-store"))


@dataclass(frozen=True)
class Response:
    status: int
    headers: tuple
    body: bytes


def answer(status: int, payload=None, extra=()) -> Response:
    data = b"" if payload is None else json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    headers = BASE_HEADERS if payload is not None else (("cache-control", "no-store"),)
    return Response(status, headers + tuple(extra), data)


def refuse(status: int, code: str, extra=()) -> Response:
    return answer(status, {"code": code}, extra)


def fmt(rx, v) -> bool:
    return isinstance(v, str) and rx.fullmatch(v) is not None


def real_day(v) -> date | None:
    if not fmt(DAY, v):
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def floor_day(today: date) -> date:
    try:
        return today.replace(year=today.year - YEARS_BACK)
    except ValueError:  # 29 February
        return today.replace(year=today.year - YEARS_BACK, day=28)


def month_ok(v, today: date) -> bool:
    if not fmt(MONTH, v):
        return False
    y, m = int(v[:4]), int(v[5:])
    low = floor_day(today)
    return (low.year, low.month) <= (y, m) <= (today.year, today.month)


def day_ok(v, today: date) -> bool:
    d = real_day(v)
    return d is not None and floor_day(today) <= d <= today


def parse_run(raw: bytes):
    """The run body as a dict with exactly RUN_KEYS (formats not yet checked), or None."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_BODY_BYTES:
        return None
    pairs_seen = []

    def no_dupes(pairs):
        keys = [k for k, _ in pairs]
        if len(keys) != len(set(keys)):
            pairs_seen.append(False)
        return dict(pairs)
    try:
        data = json.loads(bytes(raw).decode("utf-8"), object_pairs_hook=no_dupes)
    except (ValueError, RecursionError):
        return None
    if pairs_seen or not isinstance(data, dict) or set(data) != RUN_KEYS:
        return None
    return data


def clean_text(v) -> str:
    """Free text for the wire: control, bidi, surrogate, private-use and unassigned characters removed and engine
    words dropped (ADR-0097 item 7); empty when nothing printable is left."""
    if not isinstance(v, str):
        return ""
    t = "".join(ch for ch in v if unicodedata.category(ch) not in _DROP)
    t = ENGINE_MARKERS.sub("", t)
    return " ".join(t.split())[:MAX_TEXT]


def watermark(secret: bytes, tenant_id: str, metric_id: str, sequence) -> int:
    """Keyed hash of tenant, metric and event sequence as a non-negative safe integer; the raw sequence never
    leaves. The tenant key is derived from the one server secret under this module's own label."""
    key = hmac.new(secret, _WATERMARK_LABEL + tenant_id.encode(), hashlib.sha256).digest()
    mac = hmac.new(key, f"{metric_id}\x00{int(sequence)}".encode(), hashlib.sha256).digest()
    return int.from_bytes(mac[:8], "big") & SAFE_INT
