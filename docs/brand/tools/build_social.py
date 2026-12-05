#!/usr/bin/env python3
"""BRD-009: social image sizes (Open Graph and platform cards) from the stacked lockup, into ../logo/social/.
Reuses build_icons.py (rasteriser, PNG writer). The lockup wordmark is outlined with curves, so this adds M L H V Q C A Z
flattening here (build_icons.py stays as is). Background is the token Background of each mode; the lockup is centred and
sized to a share of the shorter side, which keeps well over one cap height of clear space (02-logo.md).

  python3 tools/build_social.py           write
  python3 tools/build_social.py --check   exit 1 if a committed file differs
Run build_logo.py first. Deterministic: same pinned toolchain as build_icons.py."""
import json, math, pathlib, re, sys

import build_icons as B

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOGO, OUT = ROOT / "logo", ROOT / "logo" / "social"
TOKENS = ROOT / "tokens" / "tokens.json"
SIZES = {                         # key -> (width, height); every size is a separate file, light and "-dark"
    "og-1200x630": (1200, 630),       # Open Graph (Facebook, LinkedIn, Slack, WhatsApp link previews)
    "x-card-1200x675": (1200, 675),   # X summary card, large image (16:9)
    "square-1080": (1080, 1080),      # Instagram and general square posts
    "linkedin-banner-1584x396": (1584, 396),
    "x-header-1500x500": (1500, 500),
}
SHARE = 0.56                      # lockup height as a share of the canvas height (width limited to 60% of the canvas)
NUM = r"-?\d+(?:\.\d+)?"

def path_polys(d):
    toks = re.findall(r"[MLHVQCAZ]|" + NUM, d)
    polys, cur, i, pt = [], [], 0, (0.0, 0.0)
    f = lambda: float(toks[i])
    while i < len(toks):
        c = toks[i]; i += 1
        if c == "M":
            if cur: polys.append(cur)
            pt = (float(toks[i]), float(toks[i + 1])); i += 2; cur = [pt]
        elif c == "L":
            pt = (float(toks[i]), float(toks[i + 1])); i += 2; cur.append(pt)
        elif c == "H":
            pt = (float(toks[i]), pt[1]); i += 1; cur.append(pt)
        elif c == "V":
            pt = (pt[0], float(toks[i])); i += 1; cur.append(pt)
        elif c == "Q":
            a = (float(toks[i]), float(toks[i + 1])); b = (float(toks[i + 2]), float(toks[i + 3])); i += 4
            for k in range(1, 9):
                t = k / 8; u = 1 - t
                cur.append((u * u * pt[0] + 2 * u * t * a[0] + t * t * b[0], u * u * pt[1] + 2 * u * t * a[1] + t * t * b[1]))
            pt = b
        elif c == "C":
            a, b, e = [(float(toks[i + j]), float(toks[i + j + 1])) for j in (0, 2, 4)]; i += 6
            for k in range(1, 13):
                t = k / 12; u = 1 - t
                cur.append(tuple(u**3 * pt[n] + 3 * u * u * t * a[n] + 3 * u * t * t * b[n] + t**3 * e[n] for n in (0, 1)))
            pt = e
        elif c == "A":
            r, _, _, large, sweep, x2, y2 = [float(t) for t in toks[i:i + 7]]; i += 7
            (x1, y1) = pt
            mx, my, dx, dy = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
            dd = math.hypot(dx, dy); r = max(r, dd)
            k = math.sqrt(max(0.0, r * r - dd * dd)) / dd
            sgn = -1 if large == sweep else 1
            cx, cy = mx + sgn * k * -dy, my + sgn * k * dx
            a0, a1 = math.atan2(y1 - cy, x1 - cx), math.atan2(y2 - cy, x2 - cx)
            if sweep and a1 <= a0: a1 += 2 * math.pi
            if not sweep and a1 >= a0: a1 -= 2 * math.pi
            cur += B.arc_points(cx, cy, r, a0, a1); pt = (x2, y2)
        elif c == "Z":
            if cur: polys.append(cur)
            cur = []
    if cur: polys.append(cur)
    return polys

def parse(svg):
    vb = [float(v) for v in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    layers = []
    for m in re.finditer(r"<(rect|path)\b([^>]*)/>", svg):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(2)))
        if m.group(1) == "rect":
            polys = [B.rounded_rect(float(a.get("x", 0)), float(a.get("y", 0)), float(a["width"]), float(a["height"]), float(a.get("rx", 0)))]
        else:
            polys = path_polys(a["d"])
        layers.append((a["fill"], polys))
    return vb, layers

def paint(rgba, color, al):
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

def render(w, h, bg, lockup):
    (vx, vy, vw, vh), layers = parse((LOGO / lockup).read_text(encoding="utf-8"))
    s = min(SHARE * h / vh, 0.6 * w / vw)
    ox, oy = (w - vw * s) / 2, (h - vh * s) / 2
    rgba = bytearray(w * h * 4)
    paint(rgba, bg, bytearray([255]) * (w * h))
    for fill, polys in layers:
        shifted = [[(x - vx + ox / s, y - vy + oy / s) for x, y in p] for p in polys]
        paint(rgba, fill, B.coverage(shifted, s, w, h))
    return B.png(w, h, rgba)

def build():
    tok = json.loads(TOKENS.read_text(encoding="utf-8"))["color"]
    files = {}
    for key, (w, h) in SIZES.items():
        files[f"{key}.png"] = render(w, h, tok["light"]["background"]["hex"], "lockup-stacked-primary.svg")
        files[f"{key}-dark.png"] = render(w, h, tok["dark"]["background"]["hex"], "lockup-stacked-dark.svg")
    return files

def main(argv):
    files = build()
    if "--check" in argv:
        bad = [n for n, d in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != d]
        if bad:
            print(f"differs: {', '.join(bad)}"); return 1
        print(f"social images up to date ({len(files)} files)"); return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for n, d in files.items():
        (OUT / n).write_bytes(d)
    print(f"wrote {len(files)} files to logo/social"); return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
