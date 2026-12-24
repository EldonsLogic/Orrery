"""Child process of icons.py: decodes and draws one uploaded logo under CPU and memory limits (the parent holds the
wall clock). Reads a JSON line and the file from stdin; writes a JSON line and the icon files to stdout. It runs as a
script with `python -I`, so it puts its own package's parent folder on the path."""
from __future__ import annotations

import io
import json
import math
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tokens.brand_tools import load_icon_generator  # noqa: E402

TILE_RADIUS = 14 / 64                       # as the generator's TILE_RX on its 64 unit tile
SHARE = 0.82                                # logo box inside a normal tile
MASKABLE_DIAGONAL = 0.78                    # corners of the logo box stay inside the 80% safe circle
WIDE = 2                                    # wider or taller than this: may not read at 16 px (UNVERIFIED threshold)
LIGHT_ON_WHITE = 1.5                        # a transparent logo with less contrast than this on white gets a dark tile


class _Refused(Exception):
    pass


def _limit(cpu_seconds, memory_bytes):
    try:
        import resource
    except ImportError:                     # Windows: the parent's wall clock is the only limit
        return
    for kind, value in ((resource.RLIMIT_CPU, cpu_seconds), (resource.RLIMIT_AS, memory_bytes)):
        try:
            resource.setrlimit(kind, (value, value))
        except (ValueError, OSError):       # macOS does not take an address space limit
            pass


def _decode(data, fmt, size, max_pixels):
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = max_pixels
    image = Image.open(io.BytesIO(data), formats=[fmt])
    if list(image.size) != size:
        raise _Refused("logo_broken")
    if getattr(image, "n_frames", 1) != 1:
        raise _Refused("logo_animated")
    image.load()
    image = ImageOps.exif_transpose(image)
    if image.mode.startswith("I"):          # 16-bit grey would otherwise clip to white
        image = image.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    return image.convert("RGBA")


def _picture_set(data, fmt, size, max_pixels):
    from PIL import Image, ImageDraw
    logo = _decode(data, fmt, size, max_pixels)
    alpha = logo.getchannel("A")
    box = alpha.getbbox()
    flat = alpha.getextrema() == (255, 255) and all(lo == hi for lo, hi in logo.convert("RGB").getextrema())
    if box is None or flat:
        raise _Refused("logo_blank")
    logo = logo.crop(box)
    logo.thumbnail((1024, 1024), Image.LANCZOS)
    tools = load_icon_generator()
    tile = tools.L.WHITE
    if alpha.getextrema()[0] < 255:
        raw = logo.resize((64, 64)).tobytes()
        pixels = [raw[i:i + 4] for i in range(0, len(raw), 4) if raw[i + 3]]
        weight = sum(p[3] for p in pixels) or 1
        mean = "#" + "".join(f"{round(sum(p[c] * p[3] for p in pixels) / weight):02X}" for c in range(3))
        if tools.L.ratio(tools.L.WHITE, mean) < LIGHT_ON_WHITE:
            tile = tools.L.CARBON_DEEP

    def draw(px, rounded, maskable=False):
        w, h = logo.size
        k = px * (MASKABLE_DIAGONAL / math.hypot(w, h) if maskable else SHARE / max(w, h))
        fitted = logo.resize((max(1, int(w * k)), max(1, int(h * k))), Image.LANCZOS)
        canvas = Image.new("RGBA", (px, px), tile)
        canvas.alpha_composite(fitted, ((px - fitted.width) // 2, (px - fitted.height) // 2))
        if rounded:
            mask = Image.new("L", (px * 4, px * 4), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, px * 4 - 1, px * 4 - 1), px * 4 * TILE_RADIUS, fill=255)
            canvas.putalpha(mask.resize((px, px), Image.LANCZOS))
        return canvas

    def encoded(image, fmt="PNG", **options):
        out = io.BytesIO()
        image.save(out, fmt, **options)
        return out.getvalue()

    small = {px: draw(px, True) for px in (16, 32, 48)}
    files = {
        "favicon.ico": encoded(small[48], "ICO", sizes=[(16, 16), (32, 32), (48, 48)], append_images=[small[16], small[32]]),
        "apple-touch-icon.png": encoded(draw(180, False)),
        "icon-192.png": encoded(draw(192, True)),
        "icon-512.png": encoded(draw(512, True)),
        "maskable-512.png": encoded(draw(512, False, maskable=True)),
        "icon-1024.png": encoded(draw(1024, True)),
    }
    return files, (["fine_detail_small"] if max(logo.size) > WIDE * min(logo.size) else [])


def _svg_set(data, name, primary):
    files, report = load_icon_generator().build_tenant_icons(name, primary, mark_svg=data.decode("utf-8-sig"),
                                                        glyph=lambda letter: [[(0, 0), (1, 0), (1, 1)]])
    if report["source"] != "mark":          # the generator fell back: never show a letter in place of the logo
        raise _Refused("logo_svg_unsupported")
    return files, report["warnings"]


def main():
    head = json.loads(sys.stdin.buffer.readline())
    _limit(head["cpu_seconds"], head["memory_bytes"])
    data = sys.stdin.buffer.read()
    try:
        if head["kind"] == "SVG":
            files, warnings = _svg_set(data, head["name"], head["primary"])
        else:
            files, warnings = _picture_set(data, head["kind"], head["size"], head["max_pixels"])
        reply = {"files": [[n, len(d)] for n, d in files.items()], "warnings": warnings}
    except _Refused as refused:
        files, reply = {}, {"refused": str(refused)}
    except MemoryError:
        files, reply = {}, {"refused": "logo_timeout"}
    except ImportError:                     # a broken install is not the file's fault
        raise
    except Exception:
        files, reply = {}, {"refused": "logo_broken"}
    sys.stdout.buffer.write(json.dumps(reply).encode() + b"\n" + b"".join(files.values()))


if __name__ == "__main__":
    main()
