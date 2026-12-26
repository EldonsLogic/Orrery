"""What a company may set for its printed documents, checked on the server (WEB-009).

The shape is the Blueprint's `branding.documentHeader`, and an `assetRef` for a logo that only the documents use
(contracts/blueprint.schema.json, which has no field for that logo yet: ADR-0162 item 1); a test runs accepted values
through that schema. Without one the documents use the logo of Settings > Branding. The browser sends only the id of a logo: its type, size and check result come from the
company's own asset record, never from the request."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Optional

FOOTER_MAX = 200  # characters per language, as in the Blueprint contract
LOCALES = ("ar", "en")
POSITIONS = ("start", "center", "end")
FLAGS = ("showLogo", "showAddress", "accentOnDocuments")
DEFAULTS = {"showLogo": True, "logoPosition": "start", "showAddress": True, "accentOnDocuments": False}
# Documents print PNG and JPEG only: an SVG logo has no print form yet (ADR-0145 item 4.3).
LOGO_TYPES = frozenset({"image/png", "image/jpeg"})
LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_PX = range(64, 4097)
ASSET_ID = re.compile(r"[a-z0-9][a-z0-9-]{7,63}")
_SHA256 = re.compile(r"[a-f0-9]{64}")
# What hides or turns text: control, direction, private use and the like, and the letters and marks that Unicode draws as
# nothing (Default_Ignorable_Code_Point outside those categories; the standard library has no such list).
_HIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
_UNSEEN = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180d\u180f\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")
# Two of them are part of ordinary text: the sign that draws a symbol as emoji or as text, directly behind a symbol, and
# the joiner that keeps two Arabic vowel marks in order. web/app/src/settings/documents/footer.ts has the same rule.
_STYLE = "\ufe0e\ufe0f"
_MARKS_JOINED = re.compile("(?<=[\u064b-\u065f\u0670])\u034f(?=[\u064b-\u065f\u0670])")


class SettingsRefused(Exception):
    """`code` is a DTP code of contracts/document-templates.md. Nothing was saved."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _line_ok(text: Any) -> bool:
    """One line of plain text that a person can see: no hidden character, not blank, not too long."""
    if not isinstance(text, str) or text.strip() == "" or len(text) > FOOTER_MAX:
        return False
    rest = "".join(ch for before, ch in zip(" " + text, _MARKS_JOINED.sub(" ", text))
                   if not (ch in _STYLE and unicodedata.category(before) == "So"))
    return not _UNSEEN.search(rest) and not any(unicodedata.category(ch) in _HIDDEN for ch in rest)


def check_header(raw: Any) -> dict:
    """The whole `documentHeader`, every key said; `footerText` only when both languages are filled in."""
    if not isinstance(raw, dict) or set(raw) - {"footerText"} != set(DEFAULTS):
        raise SettingsRefused("DTP-003")
    if any(type(raw[k]) is not bool for k in FLAGS) or raw["logoPosition"] not in POSITIONS:
        raise SettingsRefused("DTP-003")
    out = {k: raw[k] for k in DEFAULTS}
    if "footerText" in raw:
        footer = raw["footerText"]
        if not isinstance(footer, dict) or set(footer) != set(LOCALES) or not all(map(_line_ok, footer.values())):
            raise SettingsRefused("DTP-003")
        out["footerText"] = {k: footer[k] for k in LOCALES}
    return out


def check_logo(asset_id: Any, record_of: Optional[Callable[[str], Any]]) -> dict:
    """The asset record of the chosen logo in the contract's `assetRef` shape."""
    if not isinstance(asset_id, str) or not ASSET_ID.fullmatch(asset_id):
        raise SettingsRefused("DTP-004")
    record = record_of(asset_id) if record_of is not None else None
    if not isinstance(record, dict) or record.get("assetId") != asset_id or record.get("sanitised") is not True \
            or not isinstance(record.get("sha256"), str) or not _SHA256.fullmatch(record["sha256"]):
        raise SettingsRefused("DTP-004")  # not this company's, or its safety check has not passed
    size, sides = record.get("bytes"), (record.get("widthPx"), record.get("heightPx"))
    if record.get("mediaType") not in LOGO_TYPES or type(size) is not int or not 1 <= size <= LOGO_MAX_BYTES \
            or any(type(px) is not int or px not in LOGO_PX for px in sides):
        raise SettingsRefused("DTP-005")
    return {k: record[k] for k in ("assetId", "mediaType", "bytes", "sha256", "widthPx", "heightPx", "sanitised")}


def from_blueprint(blueprint: dict) -> dict:
    """The settings a company starts with: what its Blueprint says. A footer that these rules refuse is left out, so
    the person writes it again instead of saving hidden characters."""
    branding = blueprint.get("branding")
    stated = branding.get("documentHeader") if isinstance(branding, dict) else None
    stated = stated if isinstance(stated, dict) else {}
    header, footer = {**DEFAULTS, **{k: v for k, v in stated.items() if k in DEFAULTS}}, stated.get("footerText")
    if isinstance(footer, dict) and all(_line_ok(footer.get(k)) for k in LOCALES):
        header["footerText"] = {k: footer[k] for k in LOCALES}
    return {"documentHeader": check_header(header), "logo": None}
