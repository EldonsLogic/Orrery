"""Child process of icons.py: checks, decodes and draws one cleaned logo file under CPU and memory limits (the parent
holds the wall clock). Reads a JSON line and the file from stdin; writes a JSON line and the icon files to stdout. It
runs as a script with `python -I`, so it puts its own package's parent folder on the path."""
from __future__ import annotations

import io
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tokens.brand_tools import load_icon_generator  # noqa: E402

TILE_RADIUS = 14 / 64                       # as the generator's TILE_RX on its 64 unit tile
SHARE = 0.82                                # logo box inside a normal tile
MASKABLE_DIAGONAL = 0.78                    # corners of the logo box stay inside the 80% safe circle
WIDE = 2                                    # wider or taller than this: may not read at 16 px (UNVERIFIED threshold)
FAINT = 1.5                                 # a logo pixel with less contrast than this on a tile cannot be seen on it

SVG_NS = "{http://www.w3.org/2000/svg}"
SVG_TAGS = {"svg", "g", "title", "desc", "rect", "path"}  # what the generator draws, plus wrappers and labels
SVG_SHAPES = ("rect", "path")
SVG_BANNED_ATTRS = ("transform", "style", "href", "opacity", "fill-opacity", "fill-rule", "clip-path", "mask",
                    "filter", "display", "visibility")
OPAQUE_FILL = re.compile(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})|(?!(?:none|transparent|inherit)$)[a-z]+")
# The generator's own reading patterns (vendor/tools/build_icons.parse), here without crossing a "<", so that a long
# run of text costs linear time.
GENERATOR_SHAPE = re.compile(r"<(rect|path)\b([^<>]*)/>")
GENERATOR_ATTR = re.compile(r'([\w-]+)="([^"]*)"')
_NUM = r"-?\d+(?:\.\d+)?"
_SEP = r"(?:\s*,\s*|\s+|(?=-))"
PATH_STEPS = {                              # exactly what the generator reads: M x y, L x y, A r r 0 f f x y, Z
    "M": re.compile(rf"M\s*{_NUM}{_SEP}{_NUM}\s*"),
    "L": re.compile(rf"L\s*{_NUM}{_SEP}{_NUM}\s*"),
    "A": re.compile(rf"A\s*({_NUM}){_SEP}({_NUM}){_SEP}0{_SEP}[01]{_SEP}[01]{_SEP}{_NUM}{_SEP}{_NUM}\s*"),
    "Z": re.compile(r"Z\s*"),
}


class Refused(Exception):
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
        raise Refused("logo_broken")
    if getattr(image, "n_frames", 1) != 1:
        raise Refused("logo_animated")
    image.load()
    image = ImageOps.exif_transpose(image)
    if image.mode.startswith("I"):          # 16-bit grey would otherwise clip to white
        image = image.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    return image.convert("RGBA")


def _tile_for(logo, colours):
    """White, unless fewer of the logo's visible pixels get lost on the dark tile."""
    from PIL import Image
    raw = logo.resize((256, 256), Image.NEAREST).tobytes()
    counts = {}
    for i in range(0, len(raw), 4):
        if raw[i + 3] >= 32:
            rgb = raw[i:i + 3]
            counts[rgb] = counts.get(rgb, 0) + 1
    lost = {colours.WHITE: 0, colours.CARBON_DEEP: 0}
    for rgb, count in counts.items():
        value = "#" + rgb.hex().upper()
        for tile in lost:
            if colours.ratio(tile, value) < FAINT:
                lost[tile] += count
    return colours.CARBON_DEEP if lost[colours.CARBON_DEEP] < lost[colours.WHITE] else colours.WHITE


def _picture_set(data, fmt, size, max_pixels):
    from PIL import Image, ImageDraw
    logo = _decode(data, fmt, size, max_pixels)
    alpha = logo.getchannel("A")
    box = alpha.getbbox()
    flat = alpha.getextrema() == (255, 255) and all(lo == hi for lo, hi in logo.convert("RGB").getextrema())
    if box is None or flat:
        raise Refused("logo_blank")
    logo = logo.crop(box)
    logo.thumbnail((1024, 1024), Image.LANCZOS)
    colours = load_icon_generator().L
    tile = _tile_for(logo, colours) if alpha.getextrema()[0] < 255 else colours.WHITE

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


def _tag(element):
    return element.tag[len(SVG_NS):] if element.tag.startswith(SVG_NS) else element.tag


def _path_is_exact(d):
    at, previous = len(d) - len(d.lstrip()), "Z"
    while at < len(d):
        command = d[at]
        step = PATH_STEPS.get(command)
        found = step.match(d, at) if step else None
        if not found or (previous == "Z" and command != "M"):      # after Z the generator loses the start point
            return False
        if command == "A" and not float(found[1]) == float(found[2]) > 0:       # it draws circular arcs only
            return False
        at, previous = found.end(), command
    return True


def _rect_is_exact(element):
    try:
        width, height = float(element.get("width")), float(element.get("height"))
        radius = float(element.get("rx", "0"))
        ry = float(element.get("ry", radius))
    except (TypeError, ValueError):
        return False
    return width > 0 and height > 0 and 0 <= radius <= min(width, height) / 2 and ry == radius


def _one_line(value):
    """XML's own reading of a line break or tab inside an attribute."""
    return None if value is None else value.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ")


def _overlap_cancels(layers):
    """The generator fills all shapes as one: two that overlap and turn opposite ways leave a hole a browser would not."""
    seen = []
    for number, (_, polys) in enumerate(layers):
        for poly in polys:
            area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]))
            xs, ys = [x for x, _ in poly], [y for _, y in poly]
            seen.append((area > 0, number, min(xs), min(ys), max(xs), max(ys)))
    one_way = [s for s in seen if s[0]]
    other_way = [s for s in seen if not s[0]]
    return any(n != m and x0 < a1 and a0 < x1 and y0 < b1 and b0 < y1
               for _, n, x0, y0, x1, y1 in one_way for _, m, a0, b0, a1, b1 in other_way)


def _refuse_wrong_drawing(layers, is_path, coverage):
    """Draw the shapes together, as the generator will, and each one alone, at 64 px. A pixel that a shape covers and
    the whole drawing does not is a hole a browser would not show (a shape that crosses its own line turns both ways,
    which `_overlap_cancels` cannot see). Only paths are drawn alone: a rect always turns the same way, so whatever
    cancels it is a path. A drawing that covers nothing would be an empty tile."""
    drawn = [([p for p in polys if len(p) >= 3], path) for (_, polys), path in zip(layers, is_path)]
    shapes = [polys for polys, _ in drawn if polys]
    points = [point for polys in shapes for poly in polys for point in poly]
    if not points:
        raise Refused("logo_blank")
    left, top = min(x for x, _ in points), min(y for _, y in points)
    scale = 64 / (max(max(x for x, _ in points) - left, max(y for _, y in points) - top) or 1)
    together = coverage([[(x - left, y - top) for x, y in poly] for polys in shapes for poly in polys], scale, 66, 66)
    for polys in [polys for polys, path in drawn if polys and path] if len(shapes) > 1 else []:
        xs, ys = [x for poly in polys for x, _ in poly], [y for poly in polys for _, y in poly]
        column, row = int((min(xs) - left) * scale), int((min(ys) - top) * scale)
        width, height = math.ceil((max(xs) - left) * scale) - column + 1, math.ceil((max(ys) - top) * scale) - row + 1
        alone = coverage([[(x - left - column / scale, y - top - row / scale) for x, y in poly] for poly in polys],
                         scale, width, height)
        for line in range(height):
            start = (row + line) * 66 + column
            if any(a - b > 2 for a, b in zip(alone[line * width:(line + 1) * width], together[start:start + width])):
                raise Refused("logo_svg_unsupported")
    if not any(together):
        raise Refused("logo_blank")


def check_svg(data):
    """The text of an SVG the generator draws as a browser would. It reads the text with its own patterns and skips what
    it does not know, so everything is judged from the XML tree and then matched against that reading. UNSAFE (scripts,
    DTDs, entities, links, url()) is the generator's own rule, applied before any XML parsing."""
    refuse = Refused("logo_svg_unsupported")
    try:
        svg = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise refuse from None
    tools = load_icon_generator()
    if "\x00" in svg or tools.UNSAFE.search(svg):
        raise refuse
    try:
        root = ET.fromstring(svg)
        view = [float(v) for v in re.split(r"[\s,]+", root.get("viewBox", "").strip())]
    except (ET.ParseError, ValueError):
        raise refuse from None
    elements = list(root.iter())
    if _tag(root) != "svg" or len(view) != 4 or not {_tag(e) for e in elements} <= SVG_TAGS:
        raise refuse
    for parent in elements:
        for child in parent:                # no inner svg, and no shape where a browser would not draw it
            if (_tag(child) == "svg" or _tag(parent) in SVG_SHAPES
                    or (_tag(child) in SVG_SHAPES and _tag(parent) not in ("svg", "g"))):
                raise refuse
    fills, shapes = set(), []
    for element in elements:
        for name, value in element.attrib.items():
            value = value.strip().lower()
            if name.rsplit("}", 1)[-1] in SVG_BANNED_ATTRS or "url(" in value or "\\" in value:
                raise refuse
            if name == "stroke" and value != "none":
                raise refuse
            if name == "fill":
                if not OPAQUE_FILL.fullmatch(value):
                    raise refuse
                fills.add(value)
        if _tag(element) in SVG_SHAPES:
            exact = _rect_is_exact(element) if _tag(element) == "rect" else _path_is_exact(element.get("d", ""))
            if not exact:
                raise refuse
            shapes.append(element)
    if len(fills) > 1:                      # the icon has one colour: a second one would merge into the first
        raise refuse
    read = list(GENERATOR_SHAPE.finditer(svg))
    if len(read) != len(shapes):            # not self-closing, or a shape inside a comment
        raise refuse
    for element, match in zip(shapes, read):        # single quotes, spaces round "=" and the like read differently
        attrs = dict(GENERATOR_ATTR.findall(match[2]))
        keys = ("fill", "d") if _tag(element) == "path" else ("fill", "x", "y", "width", "height", "rx")
        if match[1] != _tag(element) or any(_one_line(attrs.get(k)) != element.get(k) for k in keys):
            raise refuse
    if tools._mark_polys(svg) is None:      # the generator's size and point budgets
        raise refuse
    layers = tools._parse_budgeted(svg)[1]
    left, top, width, height = view
    slack_x, slack_y = width * 0.01, height * 0.01
    for _, polys in layers:                 # a browser clips to the viewBox, the generator does not
        for poly in polys:
            if any(not (left - slack_x <= x <= left + width + slack_x and top - slack_y <= y <= top + height + slack_y)
                   for x, y in poly):
                raise refuse
    if _overlap_cancels(layers):
        raise refuse
    _refuse_wrong_drawing(layers, [_tag(element) == "path" for element in shapes], tools.B.coverage)
    return svg


def _svg_set(data, name, primary):
    files, report = load_icon_generator().build_tenant_icons(name, primary, mark_svg=check_svg(data),
                                                             glyph=lambda letter: [[(0, 0), (1, 0), (1, 1)]])
    if report["source"] != "mark":          # the generator fell back: never show a letter in place of the logo
        raise Refused("logo_svg_unsupported")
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
    except Refused as refused:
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
