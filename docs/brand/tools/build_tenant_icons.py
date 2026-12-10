#!/usr/bin/env python3
"""BRD-008: favicon and icon set generated from a tenant's logo (docs/brand/12-tenant-theming.md section 5).
Reuses the deterministic rasteriser, PNG writer and SVG subset parser of build_icons.py; stdlib only, except the
optional monogram glyph, which needs fontTools and the Cairo font (SESHNA_FONT_CAIRO), the same switch build_logo.py uses.

Source of the icon, in order: the tenant's square mark (SVG subset: rect and M/L/A/Z paths, already sanitised by SEC-006),
otherwise a monogram (first letter or digit of the display name, see monogram_letter; Cairo 600). Tile fill is the tenant primary (light) and the glyph
is one colour with 4.5:1 against it. Nothing here is hand tuned per tenant.

Output (name -> bytes): favicon.ico (16, 32, 48), apple-touch-icon.png 180, icon-192.png, icon-512.png, maskable-512.png
(mark inside the 80% safe circle, UNVERIFIED rule), icon-1024.png. Also a report the Branding preview shows:
  source: "mark" | "monogram"; label: glyph colour; warnings: codes only (the UI maps them to EN and AR strings):
  monogram_fallback   no usable square mark was supplied
  mark_unreadable     a mark was supplied but is not in the safe subset; the monogram was used instead
  fine_detail_small   many separate shapes; may not read at 16 px (heuristic, UNVERIFIED threshold)
  label_low_contrast  neither white nor Carbon reaches 4.5:1 on the primary (best available label is used)

  python3 tools/build_tenant_icons.py --name "Nile Foods" --primary "#0F766E" [--mark mark.svg] --out DIR
"""
import argparse, json, math, os, pathlib, re, struct, sys, threading, unicodedata

import build_icons as B
import themelib as L

T = 64                      # tile units, as in build_logo.py
TILE_RX = 14                # rounded app icon, about 22%
GLYPH_SHARE, MASKABLE_SHARE = 0.62, 0.5
MAX_COORD = 10000           # largest absolute coordinate or size accepted in a mark (viewBox units)
MAX_POINTS = 20000          # total polygon points accepted before rasterising (budget, not a quality rule)
FINE_DETAIL_SHAPES = 6      # more separate shapes than this: warn (UNVERIFIED threshold)
GEOM_ATTR = re.compile(r'\b(?:d|x|y|width|height|rx|viewBox)="([^"]*)"')
GEOM_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
SAFE_D = re.compile(r"^[MLAZ0-9eE.,\s+-]+$")
UNSAFE = re.compile(r"<\s*(script|style|image|use|foreignObject|a|animate|set)\b|\bhref\s*=|\bon\w+\s*=|<!DOCTYPE|<!ENTITY|url\(", re.I)
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class MonogramUnavailable(RuntimeError):
    """No mark and no glyph source (font): refuse rather than write a blank icon."""


def label_for(primary):
    """White or Carbon, whichever has the higher contrast on the primary. Returns (colour, meets_4_5)."""
    best = max((L.WHITE, L.CARBON_DEEP), key=lambda c: L.ratio(c, primary))
    return best, L.ratio(best, primary) >= 4.5


class _OverBudget(Exception):
    pass


_BUDGET = threading.local()   # per-thread running total; absent or None means no budget (other callers are untouched)


def _install_sampler():
    """Wrap B.arc_points once, at import. The wrapper counts points only for a thread that is inside _parse_budgeted
    (its own thread-local total), so another thread calling B.parse, B.rounded_rect or B.render is never affected."""
    real = B.arc_points
    if getattr(real, "_tenant_budget", False):
        return

    def counted(cx, cy, r, a0, a1):
        spent = getattr(_BUDGET, "spent", None)
        if spent is not None:
            _BUDGET.spent = spent + max(8, math.ceil(abs(a1 - a0) * r / 0.25))
            if _BUDGET.spent > MAX_POINTS:
                raise _OverBudget()
        return real(cx, cy, r, a0, a1)

    counted._tenant_budget = True
    B.arc_points = counted


_install_sampler()


def _parse_budgeted(svg):
    """B.parse with the point budget enforced inside the arc sampler, on the radius it really uses (a path arc's
    radius is raised to half its chord), so an over-budget mark is refused before the points are allocated."""
    _BUDGET.spent = 0
    try:
        return B.parse(svg)
    finally:
        _BUDGET.spent = None


def _mark_polys(svg):
    """Flat polygons of a safe-subset SVG, or None when it is not readable."""
    if len(svg) > 200 * 1024 or UNSAFE.search(svg):
        return None
    try:
        for d in re.findall(r'\bd="([^"]*)"', svg):
            if not SAFE_D.match(d):
                return None
        for attr in GEOM_ATTR.findall(svg):       # before parse: a huge radius would make the arc sampler allocate millions
            for num in GEOM_NUM.findall(attr):
                if not math.isfinite(float(num)) or abs(float(num)) > MAX_COORD:
                    return None
        if sum(len(re.findall(r"[ML]", d)) for d in re.findall(r'\bd="([^"]*)"', svg)) > MAX_POINTS:
            return None                            # each M or L is one point; refuse long chains before parse copies them
        _, layers = _parse_budgeted(svg)
    except Exception:
        return None
    polys = [p for _, ps in layers for p in ps if len(p) >= 3]
    if sum(len(p) for p in polys) > MAX_POINTS:
        return None
    if not all(math.isfinite(x) and math.isfinite(y) and abs(x) <= MAX_COORD and abs(y) <= MAX_COORD for p in polys for x, y in p):
        return None
    return polys or None


def _font_glyph(letter):
    """Monogram outline from the Cairo font at weight 600 (y down), or None when no font is configured."""
    path = os.environ.get("SESHNA_FONT_CAIRO")
    if not path:
        return None
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    from fontTools.pens.basePen import BasePen
    f = TTFont(path)
    if "fvar" in f:
        f = instancer.instantiateVariableFont(f, {"wght": 600})
    name = f.getBestCmap().get(ord(letter))
    if not name:
        return None
    gs = f.getGlyphSet()

    class Flat(BasePen):
        def __init__(s):
            super().__init__(gs); s.polys, s.cur = [], []
        def _moveTo(s, p): s.cur = [(p[0], -p[1])]
        def _lineTo(s, p): s.cur.append((p[0], -p[1]))
        def _curveToOne(s, a, b, c):
            x0, y0 = s.cur[-1][0], -s.cur[-1][1]
            for i in range(1, 13):
                t = i / 12; u = 1 - t
                s.cur.append((u**3 * x0 + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t**3 * c[0],
                              -(u**3 * y0 + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t**3 * c[1])))
        def _qCurveToOne(s, a, b):
            x0, y0 = s.cur[-1][0], -s.cur[-1][1]
            for i in range(1, 9):
                t = i / 8; u = 1 - t
                s.cur.append((u * u * x0 + 2 * u * t * a[0] + t * t * b[0], -(u * u * y0 + 2 * u * t * a[1] + t * t * b[1])))
        def _closePath(s):
            if s.cur: s.polys.append(s.cur)
            s.cur = []
    pen = Flat()
    gs[name].draw(pen)
    return pen.polys or None


def _fit(polys, share):
    """Scale and centre polygons into a share*T box in the tile."""
    xs = [x for p in polys for x, _ in p]; ys = [y for p in polys for _, y in p]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    span = max(x1 - x0, y1 - y0) or 1.0
    k = share * T / span
    ox, oy = (T - (x1 - x0) * k) / 2 - x0 * k, (T - (y1 - y0) * k) / 2 - y0 * k
    return [[(x * k + ox, y * k + oy) for x, y in p] for p in polys]


def _paint(rgba, color, al):
    r, g, b = B.hexrgb(color)
    for i, a in enumerate(al):
        if not a: continue
        o = i * 4; da = rgba[o + 3]
        if a == 255 or not da:
            rgba[o:o + 4] = bytes((r, g, b, a)); continue
        oa = a + da * (255 - a) / 255
        for c, sc in enumerate((r, g, b)):
            rgba[o + c] = round((sc * a + rgba[o + c] * da * (255 - a) / 255) / oa)
        rgba[o + 3] = round(oa)


def render_tile(px, primary, label, glyph, rx, share):
    s = px / T
    rgba = bytearray(px * px * 4)
    _paint(rgba, primary, B.coverage([B.rounded_rect(0, 0, T, T, rx)], s, px, px))
    _paint(rgba, label, B.coverage(_fit(glyph, share), s, px, px))
    return B.png(px, px, rgba)


def monogram_letter(name):
    """NFC, then the first letter or digit, upper-cased; bidi and zero-width controls, punctuation and emoji are skipped;
    "?" if there is none. upper() can give two characters (sharp s -> SS): keep the first. The web preview
    (web/app/src/settings/branding/favicon.ts, monogramLetter) applies the same rule."""
    for ch in unicodedata.normalize("NFC", name or ""):
        if unicodedata.category(ch)[0] in "LN":
            return ch.upper()[:1]
    return "?"


def build_tenant_icons(name, primary, mark_svg=None, glyph=None):
    """Return (files, report). glyph(letter) -> polygons (y down) or None; default is the Cairo font."""
    if not HEX.match(primary or ""):
        raise ValueError("primary must be a #RRGGBB colour")
    primary = primary.upper()
    warnings, polys, source = [], None, "mark"
    if mark_svg is not None:
        polys = _mark_polys(mark_svg)
        if polys is None:
            warnings.append("mark_unreadable")
    if polys is None:
        source = "monogram"
        if "mark_unreadable" not in warnings:
            warnings.append("monogram_fallback")
        letter = monogram_letter(name)
        polys = (glyph or _font_glyph)(letter) or (glyph or _font_glyph)("?")
        if not polys:
            raise MonogramUnavailable("no mark and no glyph source (set SESHNA_FONT_CAIRO)")
    elif len(polys) > FINE_DETAIL_SHAPES:
        warnings.append("fine_detail_small")
    label, label_ok = label_for(primary)
    if not label_ok:
        warnings.append("label_low_contrast")
    files = {}
    ico = [(px, render_tile(px, primary, label, polys, TILE_RX, GLYPH_SHARE)) for px in (16, 32, 48)]
    head = struct.pack("<HHH", 0, 1, len(ico)); offset = 6 + 16 * len(ico); body = b""; table = b""
    for px, data in ico:
        table += struct.pack("<BBBBHHII", px, px, 0, 0, 1, 32, len(data), offset + len(body)); body += data
    files["favicon.ico"] = head + table + body
    files["apple-touch-icon.png"] = render_tile(180, primary, label, polys, 0, GLYPH_SHARE)
    files["icon-192.png"] = render_tile(192, primary, label, polys, TILE_RX, GLYPH_SHARE)
    files["icon-512.png"] = render_tile(512, primary, label, polys, TILE_RX, GLYPH_SHARE)
    files["maskable-512.png"] = render_tile(512, primary, label, polys, 0, MASKABLE_SHARE)
    files["icon-1024.png"] = render_tile(1024, primary, label, polys, TILE_RX, GLYPH_SHARE)
    return files, {"source": source, "label": label, "warnings": warnings}


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True); ap.add_argument("--primary", required=True)
    ap.add_argument("--mark"); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    svg = pathlib.Path(a.mark).read_text(encoding="utf-8") if a.mark else None
    try:
        files, report = build_tenant_icons(a.name, a.primary, svg)
    except (ValueError, MonogramUnavailable) as e:
        print(f"error: {e}", file=sys.stderr); return 2
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for n, data in files.items():
        (out / n).write_bytes(data)
    print(json.dumps(report)); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
