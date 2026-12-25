"""BRD-008: the upload-side adapter in front of the tenant icon generator (tokens/icons.py).

The scanner is a fake port: the real one is SEC-006. Every file here is synthetic."""
import hashlib
import io
import json
import os
import re
import struct
import sys
import threading
import time
import xml.etree.ElementTree as ET
import zlib

import pytest
from PIL import Image

from conftest import REPO
from tokens import brand_tools as B
from tokens import icon_worker as W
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
    return I.build_icon_set(tenant_id=tenant, display_name="Nile Foods", primary=PRIMARY, cleaned_logo=logo,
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


def test_sixteen_bit_grey_is_not_clipped_to_white():
    im = Image.new("I;16", (256, 256), 40000)
    im.paste(Image.new("I;16", (256, 128), 10000), (0, 0))
    out = io.BytesIO()
    im.save(out, "PNG")
    big = png_of(build(out.getvalue()), "icon-1024.png")
    assert near(big.getpixel((512, 250)), (39, 39, 39)) and near(big.getpixel((512, 800)), (156, 156, 156))


@pytest.mark.parametrize("verdict", [
    lambda d: "infected", lambda d: None, lambda d: True, lambda d: "CLEAN", lambda d: 1 / 0])
def test_only_an_exact_clean_verdict_passes_and_nothing_is_decoded(monkeypatch, verdict):
    monkeypatch.setattr(I, "_in_worker", lambda *a, **k: pytest.fail("decoded an unscanned file"))
    assert refused(picture(), scanner=FakeScanner(verdict)) == "logo_not_verified"


def test_no_scanner_is_refused():
    with pytest.raises(I.IconRefused) as e:
        I.build_icon_set(tenant_id="t-a", display_name="N", primary=PRIMARY, cleaned_logo=picture(), scanner=None)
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
    wrap('<path d="M0 0 L90 0 L90 90 Z" fill="#000" stroke="#000"/>'),
    wrap('<path d="M0 0 C1 1 2 2 3 3 Z" fill="#000"/>'),
    wrap(""),
    wrap(BOX) + "<html>",
    "<svg" + " broken",
])
def test_unsafe_or_unsupported_svg_is_refused(svg):
    assert refused(svg.encode()) == "logo_svg_unsupported"


@pytest.mark.parametrize("data", [
    b"<svg>\xff\xfe</svg>",                                             # not UTF-8
    '<svg xmlns="http://www.w3.org/2000/svg"/>'.encode("utf-16"),       # with a byte order mark
    "<svg/>".encode("utf-16-le"), "<svg/>".encode("utf-16-be"),
])
def test_svg_in_another_encoding_is_refused_as_svg(data):
    assert refused(data) == "logo_svg_unsupported"


L_SHAPE = 'M10 10 L40 10 L40 60 L90 60 L90 90 L10 90 Z'


def path(d, fill="#000"):
    return f'<path d="{d}" fill="{fill}"/>'


@pytest.mark.parametrize("svg", [
    wrap('<rect width="100" height="100" fill="#1d4ed8"/>' + path("M30 20 L50 20 L50 80 Z", "#ffffff")),     # two colours
    wrap(path("M10 10 L90 90 60 90 60 40 Z")),                                          # points after one L
    wrap(path("M10 50 A40 15 0 0 1 90 50 Z")),                                          # ellipse
    wrap(path("M.5 10 L90 10 L90 90 Z")),                                               # number without a leading digit
    wrap(path("M10 10 L90.5.5 L90 90 Z")),
    wrap("<rect x='60' y='10' width='30' height='30' fill='#000'/>"),                   # single quotes
    wrap('<svg x="70" y="70">' + BOX + "</svg>"),                                       # inner svg
    wrap('<!-- <rect x="1" y="1" width="9" height="9" fill="#000"/> -->'
         '<rect x="10" y="10" width="50" height="50" fill="#000"></rect>'),             # the comment would be drawn
    wrap('<rect width="100" height="100" fill="transparent"/>' + path(L_SHAPE)),
], ids=["two-colours", "points-after-l", "ellipse", "dot-number", "double-dot", "single-quotes", "inner-svg",
        "comment", "transparent"])
def test_svg_the_generator_would_draw_wrongly_is_refused(svg):
    assert refused(svg.encode()) == "logo_svg_unsupported"


@pytest.mark.parametrize("svg", [
    wrap('<rect x = "60" y="10" width="30" height="30" fill="#000"/>'),
    wrap('<rect x="10" width="30" height="30" ry="9" fill="#000"/>'),
    wrap('<rect x="10" width="30" height="30" rx="29" fill="#000"/>'),
    wrap('<rect x="80" width="60" height="30" fill="#000"/>'),                          # outside the viewBox
    wrap(path("M10 10 L90 10 L90 90 Z L50 50")),                                        # drawing on after Z
    wrap(path("M10 10 L90 10 L90 90 L10 90 Z") + path("M30 30 L30 70 L70 70 L70 30 Z")),    # opposite turns
    wrap(f"<title>{BOX}</title>"),
    wrap(BOX, 'fill="#fff"'),
])
def test_svg_other_inexact_drawings_are_refused(svg):
    assert refused(svg.encode()) == "logo_svg_unsupported"


@pytest.mark.parametrize("svg", [
    "<?xml version='1.0' encoding='UTF-8'?>" + wrap(BOX),
    wrap(path("M10 10\n  L 90,10\tL90-0 A 20 20 0 0 1 60 40 Z M5 5 L9 5 L9 9 Z")),
    wrap('<g><rect x="5" y="5" width="40" height="40" rx="8" fill="#AbC"/></g><title>Logo</title>'
         '<path d="M50 50 L90 50 L90 90 Z" fill="#abc"/>'),
])
def test_svg_control_shapes_still_pass(svg):
    assert build(svg.encode()).source == "mark"


def test_svg_check_is_quick_on_a_long_comment_and_runs_in_the_child(monkeypatch):
    svg = wrap(BOX + "<!--" + "<rect " * 33000 + "-->").encode()
    assert 190_000 < len(svg) <= 200 * 1024
    W.check_svg(wrap(BOX).encode())                                     # loads the generator outside the clock
    started = time.process_time()
    W.check_svg(svg)
    assert time.process_time() - started < 0.5
    monkeypatch.setattr(W, "check_svg", lambda data: pytest.fail("checked in the calling process"))
    assert build(svg).source == "mark"


def test_no_letter_in_place_of_a_logo_the_generator_cannot_read(monkeypatch):
    monkeypatch.setattr(W, "check_svg", lambda data: wrap(""))        # as if the check had let a bad file through
    with pytest.raises(W.Refused, match="logo_svg_unsupported"):
        W._svg_set(b"", "Nile Foods", PRIMARY)


def test_doctype_never_reaches_the_xml_reader(monkeypatch):
    monkeypatch.setattr(ET, "fromstring", lambda *a, **k: pytest.fail("parsed a DOCTYPE"))
    with pytest.raises(W.Refused):
        W.check_svg(('<!DOCTYPE svg [<!ENTITY a "b">]>' + wrap(BOX)).encode())


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_only_the_reader_of_the_checked_type_opens_the_file(monkeypatch, fmt):
    seen, real = [], Image.open
    monkeypatch.setattr(Image, "open", lambda f, *a, **k: seen.append(k.get("formats")) or real(f, *a, **k))
    W._decode(picture(fmt), fmt, [256, 256], 4096 * 4096)
    assert seen == [[fmt]]


def test_the_child_checks_size_and_frame_count_itself():
    with pytest.raises(W.Refused, match="logo_broken"):
        W._decode(picture(), "PNG", [200, 200], 4096 * 4096)
    out = io.BytesIO()
    Image.new("RGB", (256, 256), RED).save(out, "PNG", save_all=True, append_images=[Image.new("RGB", (256, 256), (0, 0, 0))])
    with pytest.raises(W.Refused, match="logo_animated"):
        W._decode(out.getvalue(), "PNG", [256, 256], 4096 * 4096)


def test_the_header_check_refuses_animation_before_the_child():
    out = io.BytesIO()
    Image.new("RGB", (256, 256), RED).save(out, "PNG", save_all=True, append_images=[Image.new("RGB", (256, 256), (0, 0, 0))])
    with pytest.raises(I.IconRefused) as e:
        I._png_size(out.getvalue())
    assert e.value.code == "logo_animated"


def many_passes(count=4000):
    data = picture("JPEG", size=(2048, 2048), progressive=True)
    last = data.rindex(b"\xff\xda")
    assert len(data) - 2 > last
    return data[:last] + data[last:-2] * count + data[-2:]


@pytest.mark.skipif(os.name == "nt", reason="no resource limits")
def test_processor_time_limit_stops_a_slow_file():
    logo = many_passes()
    assert len(logo) <= 2 * 1024 * 1024
    started = time.time()
    assert refused(logo, limits=I.Limits(cpu_seconds=1, wall_seconds=60)) == "logo_timeout"
    assert time.time() - started < 30


def test_each_kind_of_file_gets_its_own_limits(monkeypatch, tmp_path):
    seen = tmp_path / "seen.jsonl"
    script = tmp_path / "worker.py"
    script.write_text(f"import sys\nopen({str(seen)!r}, 'ab').write(sys.stdin.buffer.readline())\nsys.exit(1)\n", encoding="utf-8")
    monkeypatch.setattr(I, "WORKER", script)
    for logo in (picture(), SVG.encode()):
        with pytest.raises(RuntimeError):
            build(logo)
    raster, svg = [json.loads(line) for line in seen.read_text().splitlines()]
    assert (raster["cpu_seconds"], raster["memory_bytes"]) == (2, 512 * 1024 * 1024)        # SEC-018: 2 s
    assert (svg["cpu_seconds"], svg["memory_bytes"]) == (15, 256 * 1024 * 1024)             # SEC-018: 256 MB


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux takes an address space limit")
def test_memory_limit_stops_a_large_file():
    assert refused(picture(size=(4096, 4096)), limits=I.Limits(memory_bytes=160 * 1024 * 1024)) in ("logo_timeout", "logo_broken")


def stand_in(monkeypatch, tmp_path, source):
    script = tmp_path / "worker.py"
    script.write_text("import json, os, sys\nsys.stdin.buffer.read()\n" + source, encoding="utf-8")
    monkeypatch.setattr(I, "WORKER", script)


ANSWER = """
names = %r
body = b"x" * len(names)
sys.stdout.buffer.write(json.dumps({"files": [[n, 1] for n in names], "warnings": []}).encode() + b"\\n" + body)
"""


@pytest.mark.parametrize("source", [
    ANSWER % (["../../other-tenant/favicon.ico"],),
    ANSWER % (list(I.ICON_FILES[:5]),),
    (ANSWER % (list(I.ICON_FILES),)).replace('b"x" * len(names)', 'b"x" * 3'),                      # cut off
    ANSWER % (list(I.ICON_FILES),) + "sys.stdout.flush(); sys.exit(3)\n",
    'sys.stdout.write("not json\\n")\n',
    'sys.stdout.write(json.dumps({"refused": "anything"}) + "\\n")\n',
    (ANSWER % (list(I.ICON_FILES),)).replace('"warnings": []', '"warnings": ["anything"]'),
])
def test_only_a_whole_answer_from_the_child_is_taken(monkeypatch, tmp_path, source):
    stand_in(monkeypatch, tmp_path, source)
    with pytest.raises(RuntimeError, match="icon worker failed"):
        build(picture())


def test_a_child_killed_half_way_gives_no_set(monkeypatch, tmp_path):
    stand_in(monkeypatch, tmp_path, ANSWER % (list(I.ICON_FILES),) + "sys.stdout.flush(); os.kill(os.getpid(), 9)\n")
    assert refused(picture()) == "logo_timeout"


def test_the_child_sees_no_server_secret_and_runs_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_DB_PASSWORD", "not-a-real-secret")
    seen = tmp_path / "seen.json"
    stand_in(monkeypatch, tmp_path, f"open({str(seen)!r}, 'w').write(json.dumps([sorted(os.environ), sys.flags.isolated]))\n"
             + ANSWER % (list(I.ICON_FILES),))
    build(picture())
    names, isolated = json.loads(seen.read_text())
    assert "FAKE_DB_PASSWORD" not in names and "HOME" not in names and "PATH" not in names and isolated == 1


def test_only_bytes_are_taken():
    with pytest.raises(TypeError):
        build(bytearray(picture()))


def test_the_result_names_the_file_it_came_from():
    logo = picture()
    assert build(logo).cleaned_logo_sha256 == hashlib.sha256(logo).hexdigest()


def test_first_use_from_several_threads_writes_no_bytecode(monkeypatch):
    for cache in (B.TOOLS_DIR / "__pycache__").glob("build_*.pyc"):
        cache.unlink()
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    real = B._exec

    def slow(name, at):
        time.sleep(0.02)
        return real(name, at)

    monkeypatch.setattr(B, "_exec", slow)
    for _ in range(3):
        monkeypatch.setattr(B, "_icon_generator", None)
        monkeypatch.setattr(B, "_loaded", None)
        errors, got = [], []

        def load(loader):
            try:
                got.append(loader())
            except Exception as e:
                errors.append(repr(e))

        threads = [threading.Thread(target=load, args=(f,)) for f in (B.load_icon_generator, B.load) * 3]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert not errors, errors
    assert not list((B.TOOLS_DIR / "__pycache__").glob("build_*.pyc"))
    assert sys.dont_write_bytecode is False


def two_tone(second, size=(400, 150)):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    im.paste((37, 99, 235, 255), (0, 25, 100, 125))
    im.paste(second, (130, 55, 390, 95))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def test_a_white_name_beside_a_mark_stays_visible():
    tile = png_of(build(two_tone((255, 255, 255, 255))), "apple-touch-icon.png").getpixel((2, 2))
    assert tile[:3] != (255, 255, 255)


def test_a_dark_name_beside_a_mark_keeps_the_white_tile():
    tile = png_of(build(two_tone((15, 17, 23, 255))), "apple-touch-icon.png").getpixel((2, 2))
    assert tile[:3] == (255, 255, 255)


def test_the_largest_accepted_picture_fits_the_limits():
    assert set(build(picture(size=(4096, 4096))).files) == NAMES


def test_time_limit():
    assert refused(picture(), limits=I.Limits(wall_seconds=0.001)) == "logo_timeout"


def test_monogram_only_without_a_logo_or_by_choice():
    none = build(None)
    assert none.source == "monogram" and none.warnings == ("monogram_fallback",) and set(none.files) == NAMES and none.cleaned_logo_sha256 is None
    scanner = FakeScanner()
    chosen = build(b"rubbish", scanner=scanner, monogram_chosen=True)
    assert chosen.source == "monogram" and chosen.warnings == () and all(d != b"rubbish" for _, d in scanner.calls)


def test_no_font_is_a_plain_refusal():
    with pytest.raises(I.IconRefused) as e:
        I.build_icon_set(tenant_id="t-a", display_name="N", primary=PRIMARY, cleaned_logo=None, scanner=FakeScanner(), glyph=lambda c: None)
    assert e.value.code == "monogram_unavailable"


def test_bad_colour_and_tenant():
    with pytest.raises(I.IconRefused) as e:
        I.build_icon_set(tenant_id="t-a", display_name="N", primary="teal", cleaned_logo=None, scanner=FakeScanner(), glyph=glyph)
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


def test_a_shape_that_crosses_itself_under_another_leaves_no_hole():
    crossing = '<path d="M30 10L90 50L10 80L70 90Z" fill="#000"/>'
    over = '<rect x="40" y="60" width="30" height="30" fill="#000"/>'
    assert refused(wrap(crossing + over).encode()) == "logo_svg_unsupported"
    assert build(wrap(crossing).encode()).source == "mark"       # alone it is drawn as a browser draws it


def test_shapes_that_overlap_and_turn_the_same_way_are_drawn():
    squares = '<rect x="10" y="10" width="50" height="50" fill="#000"/><rect x="35.5" y="35.5" width="50" height="50" fill="#000"/>'
    assert build(wrap(squares).encode()).source == "mark"


@pytest.mark.parametrize("d", ["M10 10L50 10L90 10Z", "M10 10L50 50L90 90Z"])
def test_a_line_without_an_area_is_blank(d):
    assert refused(wrap(path(d)).encode()) == "logo_blank"
