"""BRD-008: the upload-side adapter in front of the tenant icon generator (tokens/icons.py).

The scanner is a fake port: the real one is SEC-006. Every file here is synthetic."""
import io
import json
import re
import struct
import threading
import zlib

import pytest
from PIL import Image

from conftest import REPO
from tokens import icons as I

PRIMARY = "#0F766E"
RED = (200, 30, 30)
NAMES = {"favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "maskable-512.png", "icon-1024.png"}
SIZES = {"apple-touch-icon.png": 180, "icon-192.png": 192, "icon-512.png": 512, "maskable-512.png": 512, "icon-1024.png": 1024}
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
       '<rect x="20" y="20" width="60" height="60" fill="#123456"/></svg>')


class FakeScanner:
    def __init__(self, verdict=lambda data: "clean"):
        self.verdict, self.calls = verdict, []

    def scan(self, tenant_id, data):
        self.calls.append((tenant_id, data))
        return self.verdict(data)


def glyph(letter):
    return [[(0, 0), (60, 0), (60, 100), (0, 100)]]


def picture(fmt="PNG", size=(256, 256), colour=RED, mode="RGB", **save):
    im = Image.new(mode, size, colour)
    if mode == "RGB":                                   # not one flat colour
        im.paste((10, 10, 10), (0, 0, size[0] // 8, size[1] // 8))
    out = io.BytesIO()
    im.save(out, fmt, **save)
    return out.getvalue()


def build(logo, scanner=None, tenant="t-a", **kw):
    return I.build_icon_set(tenant_id=tenant, display_name="Nile Foods", primary=PRIMARY, logo=logo,
                            scanner=scanner or FakeScanner(), glyph=glyph, **kw)


def refused(logo, **kw):
    with pytest.raises(I.IconRefused) as e:
        build(logo, **kw)
    return e.value.code


def png_of(result, name="icon-512.png"):
    return Image.open(io.BytesIO(result.files[name])).convert("RGBA")


def near(pixel, rgb):
    return all(abs(a - b) <= 6 for a, b in zip(pixel[:3], rgb))


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def header_only_png(w, h):
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", b"x") + chunk(b"IEND", b"")


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_raster_logo_makes_the_set_from_the_picture(fmt):
    res = build(picture(fmt))
    assert set(res.files) == NAMES and res.source == "mark" and res.tenant_id == "t-a" and res.warnings == ()
    for name, size in SIZES.items():
        assert png_of(res, name).size == (size, size), name
        assert near(png_of(res, name).getpixel((size // 2, size // 2)), RED), name
    ico = res.files["favicon.ico"]
    assert struct.unpack("<HHH", ico[:6]) == (0, 1, 3) and [ico[6 + 16 * i] for i in range(3)] == [16, 32, 48]
    assert png_of(res, "icon-512.png").getpixel((0, 0))[3] == 0                      # rounded corner
    assert png_of(res, "apple-touch-icon.png").getpixel((0, 0)) == (255, 255, 255, 255)   # full bleed


def test_progressive_jpeg_with_restart_markers_is_read():
    assert set(build(picture("JPEG", progressive=True, restart_marker_blocks=4)).files) == NAMES


def test_svg_mark_still_uses_the_generator():
    res = build(SVG.encode())
    assert res.source == "mark" and set(res.files) == NAMES
    assert near(png_of(res).getpixel((256, 256)), (255, 255, 255))       # recoloured to the label on the primary
    assert near(png_of(res).getpixel((256, 20)), (15, 118, 110))


def test_maskable_picture_stays_in_the_safe_circle():
    res = build(picture("PNG", colour=RED))
    im = png_of(res, "maskable-512.png")
    red = [(x, y) for x in range(0, 512, 4) for y in range(0, 512, 4) if near(im.getpixel((x, y)), RED)]
    assert red and all((x - 256) ** 2 + (y - 256) ** 2 <= (0.4 * 512) ** 2 for x, y in red)


def test_near_white_logo_on_transparency_gets_a_dark_tile():
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    im.paste((255, 255, 255, 255), (60, 60, 196, 196))
    out = io.BytesIO()
    im.save(out, "PNG")
    res = build(out.getvalue())
    assert png_of(res, "apple-touch-icon.png").getpixel((2, 2))[:3] != (255, 255, 255)


def test_wide_wordmark_warns():
    assert "fine_detail_small" in build(picture(size=(900, 150))).warnings


def test_exif_orientation_applied_and_metadata_gone():
    im = Image.new("RGB", (400, 200), RED)
    im.paste((0, 0, 200), (0, 0, 200, 200))            # left half blue
    exif = Image.Exif()
    exif[0x0112] = 6                                    # rotate 90 degrees clockwise to view
    exif[0x010F] = "SecretCamera"
    out = io.BytesIO()
    im.save(out, "JPEG", exif=exif.tobytes(), quality=95)
    res = build(out.getvalue())
    big = png_of(res, "icon-1024.png")
    assert near(big.getpixel((512, 300)), (0, 0, 200)) and near(big.getpixel((512, 720)), RED)
    assert all(b"SecretCamera" not in data and b"Exif" not in data for data in res.files.values())


@pytest.mark.parametrize("make", [
    lambda: picture("PNG", mode="I;16", colour=20000),
    lambda: picture("JPEG", mode="CMYK", colour=(0, 200, 200, 0)),
    lambda: picture("PNG", mode="P", colour=3),
])
def test_other_pixel_formats_are_read(make):
    data = make()
    try:
        res = build(data)
    except I.IconRefused as e:
        assert e.code == "logo_blank"                    # a flat palette or grey square has nothing to show
        return
    assert not near(png_of(res).getpixel((256, 256)), (255, 255, 255))


@pytest.mark.parametrize("verdict", [
    lambda d: "infected", lambda d: None, lambda d: True, lambda d: "CLEAN", lambda d: 1 / 0])
def test_only_an_exact_clean_verdict_passes_and_nothing_is_decoded(monkeypatch, verdict):
    monkeypatch.setattr(I, "_in_worker", lambda *a, **k: pytest.fail("decoded an unscanned file"))
    assert refused(picture(), scanner=FakeScanner(verdict)) == "logo_not_verified"


def test_no_scanner_is_refused():
    with pytest.raises(I.IconRefused) as e:
        I.build_icon_set(tenant_id="t-a", display_name="N", primary=PRIMARY, logo=picture(), scanner=None)
    assert e.value.code == "logo_not_verified"


def test_produced_files_are_scanned_too():
    logo = picture()
    scanner = FakeScanner(lambda d: "clean" if d == logo else "infected")
    assert refused(logo, scanner=scanner) == "logo_not_verified"
    ok = FakeScanner()
    res = build(logo, scanner=ok)
    assert {d for _, d in ok.calls} == {logo, *res.files.values()} and {t for t, _ in ok.calls} == {"t-a"}


@pytest.mark.parametrize("data", [b"GIF89a" + b"\x00" * 40, b"MZ\x90\x00" + b"\x00" * 60, b"PK\x03\x04junk",
                                  b"<html><script>1</script></html>", b"RIFF\x00\x00\x00\x00WEBPVP8 ", b"\x00" + b"\x89PNG"])
def test_only_the_real_type_counts(data):
    assert refused(data) == "logo_type"


@pytest.mark.parametrize("data,code", [
    (b"", "logo_empty"),
    (b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024), "logo_too_large"),
    (b"<svg " + b" " * (200 * 1024), "logo_too_large"),
])
def test_byte_limits_apply_before_the_scan(data, code):
    scanner = FakeScanner()
    assert refused(data, scanner=scanner) == code and scanner.calls == []


@pytest.mark.parametrize("data", [header_only_png(30000, 30000), header_only_png(4097, 4097), header_only_png(127, 127),
                                  header_only_png(1300, 130)])
def test_pixel_limits_apply_before_decode(monkeypatch, data):
    monkeypatch.setattr(I, "_in_worker", lambda *a, **k: pytest.fail("decoded past the pixel limit"))
    assert refused(data) == "logo_dimensions"


@pytest.mark.parametrize("make", [
    lambda: picture("PNG") + b"<script>alert(1)</script>",
    lambda: picture("JPEG") + b"<script>alert(1)</script>",
    lambda: picture("JPEG") + picture("JPEG"),
    lambda: picture("PNG")[:-20],
    lambda: picture("JPEG")[:200],
    lambda: header_only_png(256, 256),                  # sound structure, pixel data is rubbish
    lambda: b"\x89PNG\r\n\x1a\n",
    lambda: b"\xff\xd8\xff\xe0\x00\x10",
])
def test_broken_and_padded_files_are_refused(make):
    assert refused(make()) == "logo_broken"


def test_animated_png_is_refused():
    out = io.BytesIO()
    Image.new("RGB", (256, 256), RED).save(out, "PNG", save_all=True, append_images=[Image.new("RGB", (256, 256), (0, 0, 0))])
    assert refused(out.getvalue()) == "logo_animated"


@pytest.mark.parametrize("make", [
    lambda: picture("PNG", mode="RGBA", colour=(0, 0, 0, 0)),
    lambda: picture("PNG", mode="L", colour=255),
])
def test_blank_picture_is_refused_not_replaced_by_a_letter(make):
    assert refused(make()) == "logo_blank"


def wrap(body, attrs=""):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" {attrs}>{body}</svg>'


BOX = '<rect x="10" y="10" width="50" height="50" fill="#000"/>'


@pytest.mark.parametrize("svg", [
    wrap(BOX + "<script>alert(1)</script>"),
    wrap(BOX, 'onload="x()"'),
    '<!DOCTYPE svg [<!ENTITY a "b">]>' + wrap(BOX),
    wrap(BOX + '<image href="https://attacker.example/x.png"/>'),
    wrap(BOX + '<use xlink:href="https://attacker.example/#a"/>'),
    '<?xml-stylesheet href="https://attacker.example/x.css"?>' + wrap(BOX),
    wrap('<rect width="50" height="50" fill="url(https://attacker.example/x)"/>'),
    wrap('<rect width="50" height="50" fill="&#117;rl(https://attacker.example/x)"/>'),
    wrap(BOX + "<style>@import url(x)</style>"),
    wrap(BOX + '<circle cx="50" cy="50" r="10"/>'),           # would be dropped silently
    wrap(BOX + '<rect width="5" height="5" fill="#000"></rect>'),
    wrap(f'<g transform="scale(2)">{BOX}</g>'),
    wrap('<rect width="50" height="50" fill="none"/>'),
    wrap('<path d="M0 0 L10 10" fill="#000" stroke="#000"/>'),
    wrap('<path d="M0 0 C1 1 2 2 3 3 Z" fill="#000"/>'),
    wrap(""),
    wrap(BOX) + "<html>",
    "<svg" + " broken",
])
def test_unsafe_or_unsupported_svg_is_refused(svg):
    assert refused(svg.encode()) == "logo_svg_unsupported"


def test_non_utf8_svg_is_refused():
    assert refused(b"<svg>\xff\xfe</svg>") == "logo_type"


def test_the_largest_accepted_picture_fits_the_limits():
    assert set(build(picture(size=(4096, 4096))).files) == NAMES


def test_time_limit():
    assert refused(picture(), limits=I.Limits(wall_seconds=0.001)) == "logo_timeout"


def test_monogram_only_without_a_logo_or_by_choice():
    none = build(None)
    assert none.source == "monogram" and none.warnings == ("monogram_fallback",) and set(none.files) == NAMES and none.logo_sha256 is None
    scanner = FakeScanner()
    chosen = build(b"rubbish", scanner=scanner, monogram_chosen=True)
    assert chosen.source == "monogram" and chosen.warnings == () and all(d != b"rubbish" for _, d in scanner.calls)


def test_no_font_is_a_plain_refusal():
    with pytest.raises(I.IconRefused) as e:
        I.build_icon_set(tenant_id="t-a", display_name="N", primary=PRIMARY, logo=None, scanner=FakeScanner(), glyph=lambda c: None)
    assert e.value.code == "monogram_unavailable"


def test_bad_colour_and_tenant():
    with pytest.raises(I.IconRefused) as e:
        I.build_icon_set(tenant_id="t-a", display_name="N", primary="teal", logo=None, scanner=FakeScanner(), glyph=glyph)
    assert e.value.code == "colour_invalid"
    for tenant in ("", None, 7):
        with pytest.raises(ValueError):
            build(picture(), tenant=tenant)


def test_tenants_never_get_each_others_icons():
    logos = {"t-a": picture(colour=RED), "t-b": picture(colour=(20, 40, 210))}
    colours = {"t-a": RED, "t-b": (20, 40, 210)}
    scanner, got, errors = FakeScanner(), {}, []

    def run(t):
        try:
            got[t] = build(logos[t], scanner=scanner, tenant=t)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=run, args=(t,)) for t in logos]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    for t, res in got.items():
        assert res.tenant_id == t and near(png_of(res).getpixel((256, 256)), colours[t])
    for tenant, data in scanner.calls:
        other = "t-b" if tenant == "t-a" else "t-a"
        assert data != logos[other] and data not in got[other].files.values()


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_every_refusal_has_a_message_in_both_languages(lang):
    catalogue = json.loads((REPO / "web" / "app" / "messages" / f"{lang}.json").read_text(encoding="utf-8"))
    for code, key in I.MESSAGE_KEYS.items():
        node = catalogue
        for part in key.split("."):
            node = node[part]
        assert set(re.findall(r"\{(\w+)\}", node)) == set(I.IconRefused(code).params), (lang, code)
