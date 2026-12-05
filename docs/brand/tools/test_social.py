#!/usr/bin/env python3
"""Plain-assert tests for build_social.py. Run: python3 docs/brand/tools/test_social.py"""
import struct
import build_social as S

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

sets = S.build()
for key, (w, h) in S.SIZES.items():
    for mode in ("", "-dark"):
        n = f"{key}{mode}.png"
        assert n in sets and png_size(sets[n]) == (w, h), n
assert S.SIZES["og-1200x630"] == (1200, 630) and S.SIZES["square-1080"] == (1080, 1080)
assert px(sets["og-1200x630.png"], 2, 2)[:3] == (0xF3, 0xF4, 0xF6)
assert px(sets["og-1200x630-dark.png"], 2, 2)[:3] == (0x0E, 0x11, 0x17)
print("all social tests passed")
