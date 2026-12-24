"""BRD-008: the tenant's uploaded logo in, the favicon and app icon set out.

Order, every step failing closed: byte limit, scan of the upload, real file type from the content, structure and pixel
limits read from the header, then decoding and drawing in a separate process with a time, CPU and memory limit
(icon_worker.py), then a scan of every produced file. A logo that cannot be used is refused with a reason code; the
monogram is made only when there is no logo or the owner chose it.

The scanner is a port and has no implementation here: the real one is SEC-006. There is no default, so without one
every logo is refused. Nothing is stored or cached; the result belongs to the tenant id passed in, which the caller
takes from the session. The worker process is not a network or filesystem sandbox (SEC-006 and hosting).
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Protocol, Tuple

from .brand_tools import load_icon_generator

WORKER = Path(__file__).resolve().parent / "icon_worker.py"
HEX = re.compile(r"#[0-9A-Fa-f]{6}")
PNG_MAGIC, JPEG_MAGIC = b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"
SVG_START = re.compile(rb"(?:\xef\xbb\xbf)?\s*<(?:\?xml|svg[\s/>]|!--|!DOCTYPE\s+svg)")
JPEG_NEXT = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")      # the next marker after entropy-coded data
SVG_NS = "{http://www.w3.org/2000/svg}"
SVG_TAGS = {"svg", "g", "title", "desc", "rect", "path"}  # what the generator draws, plus wrappers and labels
SVG_BANNED_ATTRS = ("transform", "style", "href", "opacity", "fill-opacity", "fill-rule", "clip-path", "mask",
                    "filter", "display", "visibility")


@dataclass(frozen=True)
class Limits:
    """SEC-018 proposals (decision BD-3), in one place. Tenants cannot change them."""
    raster_bytes: int = 2 * 1024 * 1024
    svg_bytes: int = 200 * 1024
    max_side: int = 4096
    max_pixels: int = 4096 * 4096
    min_side: int = 128
    max_aspect: int = 8
    wall_seconds: float = 20.0
    cpu_seconds: int = 15
    memory_bytes: int = 512 * 1024 * 1024       # address space; the kernel enforces it on Linux, not on macOS


LIMITS = Limits()

# Message catalogue (web/app/messages/{en,ar}.json) key and placeholders per refusal code.
_REFUSALS: Dict[str, Tuple[str, Dict[str, int]]] = {
    "logo_empty": ("logoEmpty", {}),
    "logo_too_large": ("logoTooLarge", {"raster": LIMITS.raster_bytes // (1024 * 1024), "svg": LIMITS.svg_bytes // 1024}),
    "logo_not_verified": ("logoNotVerified", {}),
    "logo_type": ("logoType", {}),
    "logo_broken": ("logoBroken", {}),
    "logo_animated": ("logoAnimated", {}),
    "logo_dimensions": ("logoDimensions", {"min": LIMITS.min_side, "max": LIMITS.max_side, "aspect": LIMITS.max_aspect}),
    "logo_blank": ("logoBlank", {}),
    "logo_svg_unsupported": ("logoSvgUnsupported", {}),
    "logo_timeout": ("logoTimeout", {}),
    "colour_invalid": ("colourInvalid", {}),
    "monogram_unavailable": ("monogramUnavailable", {}),
}
MESSAGE_KEYS = {code: f"branding.favicon.refused.{key}" for code, (key, _) in _REFUSALS.items()}


class IconRefused(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code, self.params = code, dict(_REFUSALS[code][1])


class ScanPort(Protocol):
    def scan(self, tenant_id: str, data: bytes) -> str:
        """Return exactly "clean" for a clean file. Anything else, or an exception, refuses it (BAU-062)."""


@dataclass(frozen=True)
class IconSet:
    tenant_id: str
    files: Dict[str, bytes]
    source: str                   # "mark" (from the logo) or "monogram"
    warnings: Tuple[str, ...]     # codes of branding.favicon.warning
    logo_sha256: Optional[str]    # of the upload the set came from


def _scan(scanner: Optional[ScanPort], tenant_id: str, data: bytes) -> None:
    try:
        verdict = scanner.scan(tenant_id, data)
    except Exception:
        verdict = None
    if type(verdict) is not str or verdict != "clean":
        raise IconRefused("logo_not_verified")


def _png_size(data: bytes) -> Tuple[int, int]:
    """Width and height, after walking the chunks: IHDR first, no animation, nothing after IEND."""
    i, size = len(PNG_MAGIC), None
    while i + 12 <= len(data):
        length, kind = struct.unpack(">I4s", data[i:i + 8])
        end = i + 12 + length
        if end > len(data) or (size is None) != (kind == b"IHDR"):
            break
        if kind == b"IHDR":
            if length != 13:
                break
            size = struct.unpack(">II", data[i + 8:i + 16])
        elif kind == b"acTL":
            raise IconRefused("logo_animated")
        elif kind == b"IEND":
            if end == len(data):
                return size
            break
        i = end
    raise IconRefused("logo_broken")


def _jpeg_size(data: bytes) -> Tuple[int, int]:
    """Width and height, after walking the markers: one baseline, extended or progressive frame, nothing after EOI."""
    i, size, n = 2, None, len(data)
    while i + 2 <= n and data[i] == 0xFF:
        marker = data[i + 1]
        if marker == 0xFF:                      # fill byte
            i += 1
        elif marker == 0xD9:
            if size and i + 2 == n:
                return size
            break
        elif marker == 0x01 or 0xD0 <= marker <= 0xD7:
            i += 2
        else:
            if i + 4 > n:
                break
            length = struct.unpack(">H", data[i + 2:i + 4])[0]
            end = i + 2 + length
            if length < 2 or end > n:
                break
            if marker in (0xC0, 0xC1, 0xC2):
                if size or length < 8:
                    break
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                size = (w, h)
            i = end
            if marker == 0xDA:
                found = JPEG_NEXT.search(data, i)
                if not found:
                    break
                i = found.start()
    raise IconRefused("logo_broken")


def _check_size(width: int, height: int, limits: Limits) -> None:
    short, long = sorted((width, height))
    if short < limits.min_side or long > limits.max_side or width * height > limits.max_pixels or long > short * limits.max_aspect:
        raise IconRefused("logo_dimensions")


def _check_svg(data: bytes) -> str:
    """The text of an SVG the generator can draw completely: it silently skips what it does not know, so refuse that
    here. UNSAFE (scripts, DTDs, entities, links, url()) is the generator's own rule, checked before any XML parsing."""
    refuse = IconRefused("logo_svg_unsupported")
    try:
        svg = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise IconRefused("logo_type") from None
    tools = load_icon_generator()
    if "\x00" in svg or tools.UNSAFE.search(svg):
        raise refuse
    try:
        elements = list(ET.fromstring(svg).iter())
    except (ET.ParseError, ValueError):
        raise refuse from None
    tags = [e.tag[len(SVG_NS):] if e.tag.startswith(SVG_NS) else e.tag for e in elements]
    if tags[0] != "svg" or not set(tags) <= SVG_TAGS:
        raise refuse
    for element, tag in zip(elements, tags):
        for name, value in element.attrib.items():
            value = value.strip().lower()
            if name.rsplit("}", 1)[-1] in SVG_BANNED_ATTRS or "url(" in value or "\\" in value:
                raise refuse
            if name == "stroke" and value != "none" or name == "fill" and value == "none" and tag in ("rect", "path"):
                raise refuse
    shapes = sum(t in ("rect", "path") for t in tags)
    if shapes != len(re.findall(r"<(?:rect|path)\b[^>]*/>", svg)):   # the generator reads only self-closing shapes
        raise refuse
    return svg


def _in_worker(request: dict, payload: bytes, limits: Limits) -> Tuple[Dict[str, bytes], List[str]]:
    head = dict(request, cpu_seconds=limits.cpu_seconds, memory_bytes=limits.memory_bytes, max_pixels=limits.max_pixels)
    try:
        done = subprocess.run([sys.executable, "-I", "-B", str(WORKER)], input=json.dumps(head).encode() + b"\n" + payload,
                              capture_output=True, timeout=limits.wall_seconds, check=False)
    except subprocess.TimeoutExpired:
        raise IconRefused("logo_timeout") from None
    line, _, body = done.stdout.partition(b"\n")
    try:
        reply = json.loads(line)
    except ValueError:
        if done.returncode < 0:                 # killed by a limit
            raise IconRefused("logo_timeout") from None
        raise RuntimeError("icon worker failed") from None      # a broken install, not the file's fault
    if "refused" in reply:
        raise IconRefused(reply["refused"])
    files, at = {}, 0
    for name, length in reply["files"]:
        files[name], at = body[at:at + length], at + length
    return files, reply["warnings"]


def build_icon_set(*, tenant_id: str, display_name: str, primary: str, logo: Optional[bytes], scanner: Optional[ScanPort],
                   monogram_chosen: bool = False, glyph: Optional[Callable] = None, limits: Limits = LIMITS) -> IconSet:
    """The icon set for one tenant. `logo` is the uploaded bytes, or None when no logo exists; the file's name and
    declared type are not taken. `glyph` replaces the Cairo font for the monogram (tests)."""
    if not isinstance(tenant_id, str) or not tenant_id:
        raise ValueError("tenant_id is required")
    if not isinstance(primary, str) or not HEX.fullmatch(primary):
        raise IconRefused("colour_invalid")

    if logo is None or monogram_chosen:
        tools = load_icon_generator()
        try:
            files, report = tools.build_tenant_icons(display_name, primary, glyph=glyph)
        except Exception:                       # no font configured, or the font cannot be read
            raise IconRefused("monogram_unavailable") from None
        warnings = [w for w in report["warnings"] if not (monogram_chosen and w == "monogram_fallback")]
        source, digest = "monogram", None
    else:
        if not logo:
            raise IconRefused("logo_empty")
        raster = logo.startswith((PNG_MAGIC, JPEG_MAGIC))
        is_svg = not raster and bool(SVG_START.match(logo[:1024]))
        if len(logo) > (limits.svg_bytes if is_svg else limits.raster_bytes):
            raise IconRefused("logo_too_large")
        _scan(scanner, tenant_id, logo)         # before anything parses it (BAU-061)
        if raster:
            fmt = "PNG" if logo.startswith(PNG_MAGIC) else "JPEG"
            width, height = (_png_size if fmt == "PNG" else _jpeg_size)(logo)
            _check_size(width, height, limits)
            files, warnings = _in_worker({"kind": fmt, "size": [width, height]}, logo, limits)
        elif is_svg:
            _check_svg(logo)
            files, warnings = _in_worker({"kind": "SVG", "name": display_name, "primary": primary}, logo, limits)
        else:
            raise IconRefused("logo_type")
        source, digest = "mark", hashlib.sha256(logo).hexdigest()

    for data in files.values():                 # derived files pass the scan again (BAU-081)
        _scan(scanner, tenant_id, data)
    return IconSet(tenant_id, files, source, tuple(warnings), digest)
