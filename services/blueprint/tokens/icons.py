"""BRD-008: the tenant's cleaned logo file in, the favicon and app icon set out.

`cleaned_logo` is the file the upload check (SEC-006) has sanitised or re-encoded, never the raw upload (BAU-080).
Order, every step failing closed: byte limit, scan of that file, real file type from the content, structure and pixel
limits of a PNG or JPEG read from the header; then, in a separate process with a time, CPU and memory limit and an empty
environment (icon_worker.py), decoding or the whole SVG check, and drawing; then a scan of every produced file. A logo that cannot be used is refused with a reason code; the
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
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Protocol, Tuple

from .brand_tools import load_icon_generator

WORKER = Path(__file__).resolve().parent / "icon_worker.py"
HEX = re.compile(r"#[0-9A-Fa-f]{6}")
PNG_MAGIC, JPEG_MAGIC = b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"
SVG_START = re.compile(rb"(?:\xef\xbb\xbf)?\s*<(?:\?xml|svg[\s/>]|!--|!DOCTYPE\s+svg)")
JPEG_NEXT = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")      # the next marker after entropy-coded data
UTF16_STARTS = (b"\xff\xfe", b"\xfe\xff", b"<\x00", b"\x00<")
ICON_FILES = ("favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "maskable-512.png", "icon-1024.png")
WORKER_WARNINGS = {"fine_detail_small", "label_low_contrast"}


@dataclass(frozen=True)
class Limits:
    """In one place; tenants cannot change them. SEC-018 section 4 (decision BD-3) unless the line says otherwise."""
    raster_bytes: int = 2 * 1024 * 1024
    svg_bytes: int = 200 * 1024
    max_side: int = 4096
    max_pixels: int = 4096 * 4096
    min_side: int = 128                         # SEC-018's minimum for a mark; its 512 px for a logo is SEC-006's
    max_aspect: int = 8
    wall_seconds: float = 20.0
    cpu_seconds: int = 2                        # PNG and JPEG
    memory_bytes: int = 512 * 1024 * 1024       # over SEC-018's 256 MB: the largest pictures take up to 336 MB
    svg_cpu_seconds: int = 15                   # over SEC-018's 2 s: drawing an SVG takes 2 to 5 s
    svg_memory_bytes: int = 256 * 1024 * 1024   # memory is address space; enforced on Linux, not on macOS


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
    cleaned_logo_sha256: Optional[str]    # of the cleaned file the set came from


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


def _in_worker(request: dict, payload: bytes, limits: Limits) -> Tuple[Dict[str, bytes], List[str]]:
    """Run the child with no environment (a picture reader may be broken into, so it holds no server secret) and accept
    only a whole answer: exit code 0, the six known files in order and lengths that add up."""
    svg = request["kind"] == "SVG"
    head = dict(request, cpu_seconds=limits.svg_cpu_seconds if svg else limits.cpu_seconds,
                memory_bytes=limits.svg_memory_bytes if svg else limits.memory_bytes, max_pixels=limits.max_pixels)
    try:
        done = subprocess.run([sys.executable, "-I", "-B", str(WORKER)], input=json.dumps(head).encode() + b"\n" + payload,
                              capture_output=True, timeout=limits.wall_seconds, check=False, env={})
    except subprocess.TimeoutExpired:
        raise IconRefused("logo_timeout") from None
    if done.returncode < 0:                     # killed by a limit
        raise IconRefused("logo_timeout")
    failed = RuntimeError("icon worker failed")     # a broken install or answer, not the file's fault
    if done.returncode != 0:
        raise failed
    line, _, body = done.stdout.partition(b"\n")
    try:
        reply = json.loads(line)
        if "refused" in reply:
            raise IconRefused(reply["refused"])     # an unknown code is a KeyError: a broken answer
        names = tuple(name for name, _ in reply["files"])
        lengths = [length for _, length in reply["files"]]
        warnings = list(reply["warnings"])
        if (names != ICON_FILES or any(type(n) is not int or n <= 0 for n in lengths) or sum(lengths) != len(body)
                or not set(warnings) <= WORKER_WARNINGS):
            raise failed
    except (ValueError, TypeError, KeyError):
        raise failed from None
    files, at = {}, 0
    for name, length in zip(names, lengths):
        files[name], at = body[at:at + length], at + length
    return files, warnings


def build_icon_set(*, tenant_id: str, display_name: str, primary: str, cleaned_logo: Optional[bytes], scanner: Optional[ScanPort],
                   monogram_chosen: bool = False, glyph: Optional[Callable] = None, limits: Limits = LIMITS) -> IconSet:
    """The icon set for one tenant. `cleaned_logo` is the file the upload check (SEC-006) has sanitised or re-encoded
    (BAU-080), as `bytes`, or None when the tenant has no logo; its name and declared type are not taken. `glyph`
    replaces the Cairo font for the monogram (tests). The caller holds the share per company, at most 2 at once
    (SEC-018 section 4), before this is connected."""
    if not isinstance(tenant_id, str) or not tenant_id:
        raise ValueError("tenant_id is required")
    if not isinstance(primary, str) or not HEX.fullmatch(primary):
        raise IconRefused("colour_invalid")

    if cleaned_logo is None or monogram_chosen:
        tools = load_icon_generator()
        try:
            files, report = tools.build_tenant_icons(display_name, primary, glyph=glyph)
        except Exception:                       # no font configured, or the font cannot be read
            raise IconRefused("monogram_unavailable") from None
        warnings = [w for w in report["warnings"] if not (monogram_chosen and w == "monogram_fallback")]
        source, digest = "monogram", None
    else:
        logo = cleaned_logo
        if type(logo) is not bytes:             # a buffer could change between the verdict and the drawing
            raise TypeError("cleaned_logo must be bytes")
        if not logo:
            raise IconRefused("logo_empty")
        raster = logo.startswith((PNG_MAGIC, JPEG_MAGIC))
        utf16 = logo.startswith(UTF16_STARTS)
        is_svg = not raster and (utf16 or bool(SVG_START.match(logo[:1024])))
        if len(logo) > (limits.svg_bytes if is_svg else limits.raster_bytes):
            raise IconRefused("logo_too_large")
        _scan(scanner, tenant_id, logo)         # before anything parses it (BAU-061)
        if raster:
            fmt = "PNG" if logo.startswith(PNG_MAGIC) else "JPEG"
            width, height = (_png_size if fmt == "PNG" else _jpeg_size)(logo)
            _check_size(width, height, limits)
            files, warnings = _in_worker({"kind": fmt, "size": [width, height]}, logo, limits)
        elif utf16:
            raise IconRefused("logo_svg_unsupported")
        elif is_svg:
            files, warnings = _in_worker({"kind": "SVG", "name": display_name, "primary": primary}, logo, limits)
        else:
            raise IconRefused("logo_type")
        source, digest = "mark", hashlib.sha256(logo).hexdigest()

    for data in files.values():                 # derived files pass the scan again (BAU-081)
        _scan(scanner, tenant_id, data)
    return IconSet(tenant_id, files, source, tuple(warnings), digest)
