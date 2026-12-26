"""The UAE standard VAT rate, read from the one reviewed UAE VAT file the AE pack names (CMP-046).

Both founders chose this on 2026-12-24 (Q-945, option C; ADR-0142 point 3): the pack's
``tax.taxCodesRef`` names one reviewed file, and the pack itself holds no rate (Q-657). This module
is the only code that follows that reference. It computes nothing (ADR-0031): it answers which rate
the file records for a date, and the callers only compare the posted rate with it.

* The reference must equal one entry of a closed list, exactly: never a free path, so no ``..``,
  no absolute path and no other country's file. Nothing is fetched from a network.
* The file is read strictly: a duplicate key, an unknown or missing field, a wrong type, any JSON
  number (rates are text such as ``"0.05"``), or two rates valid on one date refuse the whole file.
* A rate is usable only when the file is ``reviewed`` with both the accountant's and the lawyer's
  sign-off (ADR-0031 condition 3, RULES 33) and its evidence is ``VERIFIED-OFFICIAL``. There is no
  dev or test exemption: a draft file gives no rate anywhere. A reviewed file also needs its
  treatment marked ``reviewed``, and no sign-off or ``accessed`` date after today.
* The file's version and SHA-256 are pinned below (``PINNED_FILES``). A file whose bytes or version
  differ from the pin gives no rate, so a sign-off (which changes the file) must change the pin in
  the same reviewed PR. The pin does not make a draft usable. Its third value says whether the
  pinned file is signed: from then on posting refuses a taxed invoice whose rate cannot be used
  (``uae_invoice_facts.rate_refusals``, Eldon's Medium 1 on #982). It must equal the file's status:
  a reviewed file whose pin says unsigned gives no rate either (Eldon's item 1 on #1027).

Standard library only: the engine app is installed without the rest of the repository, and this
module must not import the router or the facts module (both import it).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Iterable

from .rules_stamp import note

# The closed list: the pack's reference, per country, and the only file it may name.
ALLOWED_FILES = {"AE": "apps/engine/compliance/uae/vat_treatments.json"}
# The pin: the version and the SHA-256 of the exact bytes of the file the reviewers saw. Changing the
# file without changing this line in the same PR gives no rate. A hash, not a rate or a date. The
# last value: the pinned file is signed (a test keeps it equal to the file's status).
PINNED_FILES = {"AE": ("0.1.0", "db08742678cb11a3682d89967ce7b1c0e52dd594c99583a48548264f68a35d22", False)}
UNAVAILABLE = "uae_standard_rate_unavailable"
NOT_IN_FORCE = "uae_standard_rate_not_in_force"
_COMPONENTS_ROOT_VAR = "PLATFORM_COMPONENTS_ROOT"  # as in the router and change_engine.compliance
_MAX_BYTES = 64 * 1024
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_RATE_RE = re.compile(r"0\.[0-9]{1,4}")
_SEMVER_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_TREATMENTS = {"domestic_sale_standard": "S"}  # the only treatment this slice reads
_REVIEW = frozenset({"unreviewed", "reviewed"})
_EVIDENCE = frozenset({"VERIFIED-OFFICIAL", "UNVERIFIED"})
_TOP_KEYS = frozenset({"status", "version", "review", "country", "signoffs", "treatments"})
_SIGNOFF_KEYS = frozenset({"name", "ref", "date"})
_TREATMENT_KEYS = frozenset({"label", "review", "invoice_category", "rates"})
_RATE_KEYS = frozenset({"rate", "valid_from", "valid_to", "evidence", "source"})
_SOURCE_KEYS = frozenset({"title", "rate_article", "start_article", "url", "sha256", "accessed", "note"})


class VatFileRefused(ValueError):
    """The file or the reference cannot be used; the message names the field, never a value."""


def _today() -> date:
    """The one clock of this module; tests replace it so they do not depend on the calendar."""
    return date.today()


def _no_number(text: str) -> Any:
    raise VatFileRefused("a JSON number; rates and dates are text")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise VatFileRefused(f"duplicate key {key!r}")
        out[key] = value
    return out


def _object(value: Any, keys: frozenset[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        raise VatFileRefused(f"{where}: not an object with exactly the expected fields")
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise VatFileRefused(f"{where}: not a text")
    return value


def _day(value: Any, where: str) -> date:
    # fromisoformat alone accepts other forms (20180101, week dates): the pattern comes first.
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        raise VatFileRefused(f"{where}: not a YYYY-MM-DD date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise VatFileRefused(f"{where}: not a date") from exc


def _not_after(value: Any, today: date, where: str) -> date:
    """A sign-off or access date: a real day, and not after today."""
    day = _day(value, where)
    if day > today:
        raise VatFileRefused(f"{where}: after today")
    return day


def _signoff(value: Any, where: str, today: date) -> bool:
    if value is None:
        return False
    signoff = _object(value, _SIGNOFF_KEYS, where)
    _text(signoff["name"], f"{where}.name")
    _text(signoff["ref"], f"{where}.ref")
    _not_after(signoff["date"], today, f"{where}.date")
    return True


def _periods(rates: Any, where: str, today: date) -> list[tuple[date, date | None, Decimal, bool]]:
    if not isinstance(rates, list) or not rates:
        raise VatFileRefused(f"{where}: no rates")
    periods = []
    for index, raw in enumerate(rates):
        at = f"{where}[{index}]"
        entry = _object(raw, _RATE_KEYS, at)
        rate = entry["rate"]
        if not isinstance(rate, str) or not _RATE_RE.fullmatch(rate) or Decimal(rate) == 0:
            raise VatFileRefused(f"{at}.rate: not a fraction above zero written as text")
        start = _day(entry["valid_from"], f"{at}.valid_from")
        end = None if entry["valid_to"] is None else _day(entry["valid_to"], f"{at}.valid_to")
        if end is not None and end < start:
            raise VatFileRefused(f"{at}: ends before it starts")
        if entry["evidence"] not in _EVIDENCE:
            raise VatFileRefused(f"{at}.evidence: unknown label")
        source = _object(entry["source"], _SOURCE_KEYS, f"{at}.source")
        for key in _SOURCE_KEYS - {"url", "sha256", "accessed"}:
            _text(source[key], f"{at}.source.{key}")
        if not _text(source["url"], f"{at}.source.url").startswith("https://"):
            raise VatFileRefused(f"{at}.source.url: not an https address")
        if not isinstance(source["sha256"], str) or not _SHA256_RE.fullmatch(source["sha256"]):
            raise VatFileRefused(f"{at}.source.sha256: not a SHA-256")
        _not_after(source["accessed"], today, f"{at}.source.accessed")
        periods.append((start, end, Decimal(rate), entry["evidence"] == "VERIFIED-OFFICIAL"))
    ordered = sorted(periods, key=lambda p: p[0])
    for (_, end, _, _), (start, _, _, _) in zip(ordered, ordered[1:]):
        if end is None or end >= start:
            raise VatFileRefused(f"{where}: two rates valid on one date")
    return ordered


def parse_vat_file(text: str, country: str, today: date | None = None) -> dict[str, Any]:
    """The checked content: ``version``, ``reviewed`` and the standard treatment's periods. Raises
    ``VatFileRefused`` on anything this module does not know. ``today`` defaults to the clock."""
    today = _today() if today is None else today
    if type(today) is not date:
        raise VatFileRefused("today: not a date")
    try:
        doc = json.loads(text, object_pairs_hook=_unique, parse_float=_no_number,
                         parse_int=_no_number, parse_constant=_no_number)
    except VatFileRefused:
        raise
    except (ValueError, RecursionError) as exc:
        raise VatFileRefused("not readable JSON") from exc
    doc = _object(doc, _TOP_KEYS, "file")
    if doc["country"] != country:
        raise VatFileRefused("country: not the pack's country")
    if doc["status"] not in ("draft", "reviewed") or doc["review"] not in _REVIEW:
        raise VatFileRefused("status or review: unknown value")
    if not isinstance(doc["version"], str) or not _SEMVER_RE.fullmatch(doc["version"]):
        raise VatFileRefused("version: not a semantic version")
    signoffs = _object(doc["signoffs"], frozenset({"accountant", "lawyer"}), "signoffs")
    signed = [_signoff(signoffs[who], f"signoffs.{who}", today) for who in ("accountant", "lawyer")]
    reviewed = doc["status"] == "reviewed"
    if reviewed and not (all(signed) and doc["review"] == "reviewed"):
        raise VatFileRefused("status: reviewed without both sign-offs")
    treatments = doc["treatments"]
    if not isinstance(treatments, dict) or set(treatments) != set(_TREATMENTS):
        raise VatFileRefused("treatments: not exactly the known treatments")
    found: dict[str, list[tuple[date, date | None, Decimal, bool]]] = {}
    for name, category in _TREATMENTS.items():
        at = f"treatments.{name}"
        treatment = _object(treatments[name], _TREATMENT_KEYS, at)
        label = _object(treatment["label"], frozenset({"ar", "en"}), f"{at}.label")
        _text(label["ar"], f"{at}.label.ar")
        _text(label["en"], f"{at}.label.en")
        if treatment["review"] not in _REVIEW:
            raise VatFileRefused(f"{at}.review: unknown value")
        if reviewed and treatment["review"] != "reviewed":
            raise VatFileRefused(f"{at}.review: the file is reviewed, the treatment is not")
        if treatment["invoice_category"] != category:
            raise VatFileRefused(f"{at}.invoice_category: not {category}")
        found[name] = _periods(treatment["rates"], f"{at}.rates", today)
    return {"version": doc["version"], "reviewed": reviewed,
            "standard": found["domestic_sale_standard"]}


def search_roots() -> list[Path]:
    """Where the repository's files may sit: the configured components folder (or its parent), then
    the folders above this module, as the router looks for the AE pack."""
    env_root = os.environ.get(_COMPONENTS_ROOT_VAR)
    env_path = Path(env_root).expanduser().resolve() if env_root else None
    return ([env_path, env_path.parent] if env_path else []) + list(Path(__file__).resolve().parents)


def read_vat_file(ref: Any, country: str, roots: Iterable[Path],
                  today: date | None = None, seen: dict[str, Any] | None = None) -> dict[str, Any]:
    """Follow the pack's reference to the allowed file, compare it with its pin and parse it.
    Raises ``VatFileRefused``. ``seen``: the identity of the bytes read goes there for the rules
    stamp (``rules_stamp``): their SHA-256, and the version and signed state once they are the
    pinned file."""
    allowed, pin = ALLOWED_FILES.get(country), PINNED_FILES.get(country)
    if allowed is None or pin is None or not isinstance(ref, str) or ref != allowed:
        raise VatFileRefused("tax.taxCodesRef: not the allowed file for this country")
    for root in roots:
        path = root / allowed
        if path.is_file():
            if not path.resolve().is_relative_to(root.resolve()):
                raise VatFileRefused("the file leaves its folder")
            data = path.read_bytes()
            read = note(seen, "rateFile", sha256=hashlib.sha256(data).hexdigest(), version=None, signed=False)
            if len(data) > _MAX_BYTES:
                raise VatFileRefused("the file is too large")
            if read["sha256"] != pin[1]:
                raise VatFileRefused("the file is not the pinned file")
            try:
                content = parse_vat_file(data.decode("utf-8"), country, today)
            except UnicodeDecodeError as exc:
                raise VatFileRefused("not UTF-8") from exc
            if content["version"] != pin[0]:
                raise VatFileRefused("version: not the pinned version")
            read.update(version=content["version"], signed=content["reviewed"] and pinned_signed(country))
            return content
    raise VatFileRefused("the file is not installed")


def pinned_signed(country: str = "AE") -> bool:
    """True once the pinned VAT file is a signed one: a rate that cannot be used then refuses."""
    pin = PINNED_FILES.get(country)
    return bool(pin and len(pin) > 2 and pin[2] is True)


def standard_rate(ref: Any, supply: date, country: str = "AE", roots: Iterable[Path] | None = None,
                  seen: dict[str, Any] | None = None) -> tuple[Decimal | None, str | None]:
    """``(rate, None)`` with the usable standard rate valid on the date of supply, otherwise
    ``(None, code)``: ``UNAVAILABLE`` when the file is missing, unreadable, draft, its pin does not
    say signed, or its rate is not verified, ``NOT_IN_FORCE`` when no rate is recorded for that
    date. A date of supply that is not a ``date`` (a ``datetime``, a text) gives ``UNAVAILABLE``."""
    if type(supply) is not date:
        return None, UNAVAILABLE
    try:
        content = read_vat_file(ref, country, search_roots() if roots is None else roots, seen=seen)
    except (VatFileRefused, OSError):
        return None, UNAVAILABLE
    if not content["reviewed"] or not pinned_signed(country):  # Eldon's item 1 on #1027
        return None, UNAVAILABLE
    for start, end, rate, verified in content["standard"]:
        if start <= supply and (end is None or supply <= end):
            return (rate, None) if verified else (None, UNAVAILABLE)
    return None, NOT_IN_FORCE


__all__ = ["ALLOWED_FILES", "NOT_IN_FORCE", "PINNED_FILES", "UNAVAILABLE", "VatFileRefused", "parse_vat_file",
           "pinned_signed", "read_vat_file", "search_roots", "standard_rate"]
