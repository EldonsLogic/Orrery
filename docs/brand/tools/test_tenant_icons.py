#!/usr/bin/env python3
"""Plain-assert tests for build_tenant_icons.py and build_social.py. Run: python3 tools/test_tenant_icons.py
Uses a synthetic monogram glyph so no font file is needed."""
import struct
import build_tenant_icons as T
import build_social as S
import themelib as L

def fake_glyph(letter):
    """A plain square 'letter' (y down) so tests need no font."""
    return [[(0, 0), (60, 0), (60, 100), (0, 100)]] if letter else None

def png_size(b):
    assert b[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    return struct.unpack(">II", b[16:24])

def px(b, x, y):
    """RGBA of one pixel from our own PNGs (filter 0 rows, fixed-Huffman deflate): use zlib to read back."""
    import zlib
    w, h = png_size(b)
    i, idat = 8, b""
    while i < len(b):
        n = struct.unpack(">I", b[i:i + 4])[0]
        if b[i + 4:i + 8] == b"IDAT":
            idat += b[i + 8:i + 8 + n]
        i += 12 + n
    raw = zlib.decompress(idat)
    row = raw[y * (w * 4 + 1) + 1:(y + 1) * (w * 4 + 1)]
    return tuple(row[x * 4:x * 4 + 4])

PRIMARY = "#0F766E"
SQUARE_MARK = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect x="20" y="20" width="60" height="60" fill="#123456"/></svg>'

# 1. Monogram fallback when no mark: whole set, report says so
files, rep = T.build_tenant_icons("Nile Foods", PRIMARY, glyph=fake_glyph)
assert rep["source"] == "monogram" and "monogram_fallback" in rep["warnings"], rep
for name, size in [("apple-touch-icon.png", 180), ("icon-192.png", 192), ("icon-512.png", 512), ("maskable-512.png", 512), ("icon-1024.png", 1024)]:
    assert png_size(files[name]) == (size, size), name
ico = files["favicon.ico"]
assert struct.unpack("<HHH", ico[:6]) == (0, 1, 3), "favicon.ico must hold 16, 32, 48"
assert [ico[6 + 16 * i] for i in range(3)] == [16, 32, 48]

# 2. Label colour meets 4.5:1 on the tenant primary
assert rep["label"] in ("#FFFFFF", "#0E1117") and L.ratio(rep["label"], PRIMARY) >= 4.5
_, light_rep = T.build_tenant_icons("A", "#F5C518", glyph=fake_glyph)
assert light_rep["label"] == "#0E1117" and L.ratio("#0E1117", "#F5C518") >= 4.5

# 3. Full-bleed tiles: apple-touch and maskable corners are the primary colour; the centre is the label colour
for n in ("apple-touch-icon.png", "maskable-512.png"):
    w, _ = png_size(files[n])
    assert px(files[n], 0, 0)[:3] == tuple(L.h2rgb(PRIMARY)) and px(files[n], 0, 0)[3] == 255, n
    assert px(files[n], w // 2, w // 2)[:3] == tuple(L.h2rgb(rep["label"])), n

# 4. Rounded app icon leaves transparent corners
assert px(files["icon-512.png"], 0, 0)[3] == 0

# 5. Maskable: mark stays inside the 80% safe circle (corner of the mark box is within radius 0.4 of the side)
w = 512; c = w / 2
ys = [y for y in range(w) for x in (w // 2,) if px(files["maskable-512.png"], x, y)[:3] == tuple(L.h2rgb(rep["label"]))]
assert ys and (max(ys) - min(ys)) / w <= 0.8 + 1e-9, "mark outside safe zone"

# 6. A supplied square mark wins over the monogram and is recoloured to the label colour
f2, r2 = T.build_tenant_icons("Nile Foods", PRIMARY, mark_svg=SQUARE_MARK, glyph=fake_glyph)
assert r2["source"] == "mark" and "monogram_fallback" not in r2["warnings"]
assert px(f2["icon-512.png"], 256, 256)[:3] == tuple(L.h2rgb(r2["label"]))

# 7. Unreadable or unsafe mark falls back to the monogram with a warning, never raises
for bad in ["not svg", '<svg viewBox="0 0 10 10"><image href="x.png"/></svg>', '<svg viewBox="0 0 10 10"><circle r="3"/></svg>']:
    _, r3 = T.build_tenant_icons("Nile Foods", PRIMARY, mark_svg=bad, glyph=fake_glyph)
    assert r3["source"] == "monogram" and "mark_unreadable" in r3["warnings"], (bad, r3)

# 8. Fine detail warning (preview shows it) for a busy mark
busy = '<svg viewBox="0 0 100 100">' + "".join(f'<rect x="{i * 6}" y="10" width="3" height="80" fill="#000"/>' for i in range(16)) + "</svg>"
_, r4 = T.build_tenant_icons("Nile Foods", PRIMARY, mark_svg=busy, glyph=fake_glyph)
assert "fine_detail_small" in r4["warnings"], r4
assert "fine_detail_small" not in r2["warnings"]

# 9. Monogram letter: first letter of the display name, trimmed; Arabic works; empty name falls back to a neutral letter
seen = []
def spy(letter):
    seen.append(letter); return fake_glyph(letter)
T.build_tenant_icons("  nile", PRIMARY, glyph=spy); T.build_tenant_icons("مطعم النيل", PRIMARY, glyph=spy); T.build_tenant_icons("", PRIMARY, glyph=spy)
assert seen[0] == "N" and seen[1] == "م" and seen[2] == "?", seen

# 10. Deterministic bytes
a, _ = T.build_tenant_icons("Nile Foods", PRIMARY, glyph=fake_glyph)
assert a == files, "output must be deterministic"

# 11. No glyph source and no mark: explicit error, not a blank icon
try:
    T.build_tenant_icons("Nile", PRIMARY, glyph=lambda ch: None)
    raise SystemExit("expected MonogramUnavailable")
except T.MonogramUnavailable:
    pass

# 12. Bad primary colour is refused
try:
    T.build_tenant_icons("Nile", "teal", glyph=fake_glyph); raise SystemExit("expected ValueError")
except ValueError:
    pass

# 13. Social sizes: names, dimensions, light and dark
sets = S.build()
for key, (w, h) in S.SIZES.items():
    for mode in ("", "-dark"):
        n = f"{key}{mode}.png"
        assert n in sets and png_size(sets[n]) == (w, h), n
assert S.SIZES["og-1200x630"] == (1200, 630) and S.SIZES["square-1080"] == (1080, 1080)
assert px(sets["og-1200x630.png"], 2, 2)[:3] == (0xF3, 0xF4, 0xF6)
assert px(sets["og-1200x630-dark.png"], 2, 2)[:3] == (0x0E, 0x11, 0x17)

print("all tenant icon and social tests passed")
